"""Content-free, append-only reception diagnostics. Never serialize SDK objects."""
import contextlib
import datetime
import json
import os
import stat
from pathlib import Path
import re
import time
import uuid
from agentscope.middleware import MiddlewareBase


ANALYSIS_CODES = {'evidence_not_in_source', 'value_not_in_evidence', 'control_evidence_not_in_current',
                  'invalid_optional_field', 'invalid_field', 'duplicate_field', 'invalid_evidence_source',
                  'evidence_not_customer', 'generic_response_multiple_fields', 'generic_response_wrong_target',
                  'schema_validation_error', 'missing_field', 'extra_field', 'turn_evidence_not_in_current'}


class AnalysisValidationError(ValueError):
    def __init__(self, code, field, update_index=None):
        self.validation_code = code
        self.failure_field = field
        self.update_index = update_index
        super().__init__(code)


class Trace:
    def __init__(self, path=None):
        self.path = path
        self.started = time.monotonic()
        self.current_stage = 'process'
        self.binding = None
        self.action = None
        self.invocation_id = uuid.uuid4().hex
        self.sequence = 0

    def bind(self, payload):
        binding = payload.get('binding') or {}
        self.binding = {key: binding[key] for key in ('scope', 'conversation_id', 'request_id')
                        if isinstance(binding.get(key), str) and 0 < len(binding[key]) <= 256}
        self.action = payload.get('action') if payload.get('action') in ('prepare', 'reply', 'reply_prepared') else None

    def sop_event(self, event, sop_id):
        if getattr(event, 'name', None) not in ('SOP_STEP_STARTED', 'SOP_STEP_ENDED'):
            return
        value = getattr(event, 'value', None)
        if not isinstance(value, dict):
            return
        self.emit('sop_step_started' if event.name == 'SOP_STEP_STARTED' else 'sop_step_ended', 'sop_step',
                  step=value.get('step'), state=value.get('phase', 'running'), sop_id=sop_id,
                  sdk_event_id=getattr(event, 'id', None), occurred_at=getattr(event, 'created_at', None))

    def emit(self, event, stage=None, **fields):
        if not self.path:
            return
        row = dict(version='reception-diagnostics-v1', source='python',
                   at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                   event=event, stage=stage or self.current_stage,
                   elapsed_ms=round((time.monotonic() - self.started) * 1000))
        if self.binding and self.action:
            self.sequence += 1
            row.update(binding=self.binding, action=self.action, invocation_id=self.invocation_id, sequence=self.sequence)
        numeric = {'duration_ms', 'call_seq', 'iteration', 'input_chars', 'saved_chars',
                   'update_index', 'message_count', 'input_tokens', 'output_tokens', 'cache_input_tokens',
                   'cache_creation_input_tokens', 'http_status', 'validation_error_count'}
        boolean = {'structured_output_present'}
        enums = {'finished_reason': {'completed', 'interrupted', 'exceed_max_iters', 'error'},
                 'error_category': {'authentication', 'permission', 'rate_limit', 'invalid_request',
                                    'upstream', 'connection', 'internal', 'setup', 'unknown'},
                 'tool_state': {'success', 'error', 'interrupted', 'denied', 'running'},
                 'tool_kind': {'structured_output', 'other'},
                 'model': {'deepseek-flash', 'deepseek-v4-pro'},
                 'state': {'running', 'awaiting', 'completed', 'failed', 'skipped', 'cancelled'},
                 'validation_code': {'question_disallowed', 'multiple_questions', 'invalid_target',
                                     'missing_field', 'extra_field', 'type_mismatch', 'other_schema_error'} | ANALYSIS_CODES}
        for key, value in fields.items():
            if key in numeric and type(value) is int:
                row[key] = value
            elif key in boolean and type(value) is bool:
                row[key] = value
            elif key in enums and isinstance(value, str) and value in enums[key]:
                row[key] = value
            elif key in ('step', 'sop_id', 'sdk_event_id') and isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value):
                row[key] = value
            elif key == 'failure_field' and isinstance(value, str) and re.fullmatch(r'[A-Za-z_][A-Za-z_0-9.]{0,127}', value):
                row[key] = value
            elif key == 'occurred_at' and isinstance(value, str):
                try:
                    row['at'] = datetime.datetime.fromisoformat(value).astimezone(datetime.timezone.utc).isoformat()
                except ValueError:
                    pass
            elif key == 'error_type' and isinstance(value, str) and re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]{0,79}', value):
                row[key] = value
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, (json.dumps(row, ensure_ascii=True) + '\n').encode())
            finally:
                os.close(fd)
        except OSError:
            # A diagnostic failure must not change business execution or echo paths.
            pass

    def analysis_snapshot(self, raw, context, saved, payload):
        """Private sidecar, never projected into shared event logs or sent to a model."""
        if not self.path:
            return
        path = Path(str(self.path) + '.analysis.jsonl')
        try:
            row = dict(version='reception-analysis-evidence-v1',
                       at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                       binding=self.binding, action=self.action, invocation_id=self.invocation_id,
                       sop_id=payload.get('sop_id', 'first_consultation'),
                       sop_version=payload.get('sop_version', '1'), raw_analysis=raw,
                       context={key: context.get(key) for key in ('new_customer_message', 'prior_messages')},
                       saved={'projection': saved.get('projection')} if saved is not None else None)
            data = (json.dumps(row, ensure_ascii=False) + '\n').encode()
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise OSError('Invalid evidence file')
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, 'ab', closefd=False) as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(fd)
            finally:
                os.close(fd)
            self.emit('analysis_snapshot_saved', 'analysis_validation')
        except (OSError, TypeError, ValueError):
            self.emit('analysis_snapshot_failed', 'analysis_validation')

    @contextlib.contextmanager
    def stage(self, name, **fields):
        previous = self.current_stage
        self.current_stage = name
        started = time.monotonic()
        self.emit('stage_started', name, **fields)
        try:
            yield
        except BaseException as exc:
            details = {'error_type': type(exc).__name__}
            if isinstance(exc, AnalysisValidationError):
                details.update(validation_code=exc.validation_code, failure_field=exc.failure_field,
                               update_index=exc.update_index)
            status = getattr(exc, 'status_code', None)
            if type(status) is int:
                details['http_status'] = status
            if callable(getattr(exc, 'error_count', None)):
                details['validation_error_count'] = exc.error_count()
            self.emit('stage_failed', name, duration_ms=round((time.monotonic()-started)*1000), **details)
            raise
        else:
            self.emit('stage_completed', name, duration_ms=round((time.monotonic()-started)*1000))
        finally:
            self.current_stage = previous


class DiagnosticMiddleware(MiddlewareBase):
    def __init__(self, trace, stage):
        self.trace, self.stage = trace, stage
        self.call_seq = 0
        self.tools = {}
        self.tool_errors = {}

    async def on_model_call(self, agent, input_kwargs, next_handler):
        self.call_seq += 1
        started = time.monotonic()
        fields = dict(call_seq=self.call_seq, iteration=getattr(agent.state, 'cur_iter', 0),
                      message_count=len(input_kwargs.get('messages', [])))
        self.trace.emit('model_call_started', self.stage, **fields)
        try:
            result = await next_handler()
        except BaseException as exc:
            self.trace.emit('model_call_failed', self.stage, **fields,
                            duration_ms=round((time.monotonic()-started)*1000),
                            error_type=type(exc).__name__, http_status=getattr(exc, 'status_code', None))
            raise
        self.trace.emit('model_call_completed', self.stage, **fields,
                        duration_ms=round((time.monotonic()-started)*1000))
        return result

    async def on_reply(self, agent, input_kwargs, next_handler):
        async for event in next_handler():
            kind = getattr(event, 'type', None)
            if kind == 'MODEL_CALL_END':
                self.trace.emit('model_usage', self.stage, call_seq=self.call_seq,
                                **{k: getattr(event, k, None) for k in ('input_tokens', 'output_tokens',
                                   'cache_input_tokens', 'cache_creation_input_tokens', 'finished_reason')})
            elif kind == 'TOOL_CALL_START':
                self.tools[event.tool_call_id] = 'structured_output' if event.tool_call_name == 'GenerateStructuredOutput' else 'other'
            elif kind == 'TOOL_RESULT_TEXT_DELTA' and self.tools.get(event.tool_call_id) == 'structured_output':
                # Map SDK diagnostics to fixed codes in memory; never retain its text.
                text = event.delta
                rules = [('asked_target=null forbids', 'question_disallowed'),
                         ('at most one question', 'multiple_questions'),
                         ('Input should be', 'invalid_target'),
                         ('Field required', 'missing_field'),
                         ('Extra inputs are not permitted', 'extra_field'),
                         ('valid string', 'type_mismatch'),
                         ('validation failed', 'other_schema_error')]
                for needle, code in rules:
                    if needle in text:
                        self.tool_errors[event.tool_call_id] = code
                        break
            elif kind == 'TOOL_RESULT_END':
                self.trace.emit('tool_completed', self.stage, call_seq=self.call_seq,
                                iteration=getattr(agent.state, 'cur_iter', 0),
                                tool_kind=self.tools.pop(event.tool_call_id, 'other'), tool_state=event.state,
                                validation_code=self.tool_errors.pop(event.tool_call_id, None))
            elif kind == 'REPLY_END':
                self.trace.emit('agent_completed', self.stage, call_seq=self.call_seq,
                                finished_reason=event.finished_reason,
                                error_category=getattr(getattr(event, 'error', None), 'type', None))
            # Forward every original event, including termination/control events.
            yield event

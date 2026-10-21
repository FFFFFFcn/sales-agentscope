"""Offline diagnostics contracts: actual SDK events, no model/business calls."""
import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from agentscope.event import (ModelCallEndEvent, ReplyEndEvent, TextBlockDeltaEvent,
                             ToolCallStartEvent, ToolCallDeltaEvent, ToolResultEndEvent,
                             ToolResultTextDeltaEvent)
from agentscope.message import ToolResultState
from agentscope.types import ErrorInfo
from reception_diagnostics import Trace, DiagnosticMiddleware


class ReceptionDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'trace.jsonl'
        self.trace = Trace(self.path)
        self.agent = SimpleNamespace(state=SimpleNamespace(cur_iter=2))
        self.secret = 'sk-fixture-private-key-123'
        self.body = '客户私人病情正文不可输出'

    def rows(self):
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def assert_private(self):
        raw = self.path.read_text()
        self.assertNotIn(self.secret, raw)
        self.assertNotIn(self.body, raw)
        self.assertNotIn('secret_exception_message', raw)

    def test_emit_allowlist_rejects_content_and_unsafe_values(self):
        self.trace.emit('test', 'analysis', prompt=self.body, api_key=self.secret,
                        error_message='secret_exception_message', error_type=self.secret,
                        model=self.secret, tool_kind=self.body, call_seq='1',
                        input_chars=19, structured_output_present=True)
        row = self.rows()[0]
        self.assertEqual(row['input_chars'], 19)
        self.assertTrue(row['structured_output_present'])
        for key in ('prompt', 'api_key', 'error_message', 'error_type', 'model', 'tool_kind', 'call_seq'):
            self.assertNotIn(key, row)
        self.assert_private()

    def test_bound_events_keep_request_and_action_but_no_extra_payload(self):
        self.trace.bind({'action': 'prepare', 'binding': {'scope': 's', 'conversation_id': 'c', 'request_id': 'r', 'password': self.secret}, 'prompt': self.body})
        with self.trace.stage('analysis'):
            pass
        rows = self.rows()
        self.assertEqual(rows[0]['binding'], {'scope': 's', 'conversation_id': 'c', 'request_id': 'r'})
        self.assertEqual([r['sequence'] for r in rows], [1, 2])
        self.assertEqual(rows[0]['invocation_id'], rows[1]['invocation_id'])
        self.assertEqual(rows[0]['action'], 'prepare')
        self.assert_private()

    def test_native_sop_events_keep_timestamp_and_awaiting_phase(self):
        from intake_sop import advance
        payload = {'action': 'advance', 'binding': {'scope': 's', 'conversation_id': 'c', 'request_id': 'r', 'through_seq': 1},
                   'has_customer_message': True, 'analysis': {'updates': [], 'control': 'continue', 'optional_question': None}}
        self.trace.bind({**payload, 'action': 'prepare'})
        result = asyncio.run(advance(payload, trace=self.trace))
        rows = self.rows()
        self.assertTrue(any(r.get('step') == 'welcome_receipt' for r in rows))
        ended = [r for r in rows if r['event'] == 'sop_step_ended' and r['step'] == 'six_field_intake']
        self.assertEqual(len(ended), 1)
        self.assertEqual(ended[0]['state'], 'awaiting')
        self.assertEqual(result['projection']['question_target'], 'location')
        self.assertIn('+00:00', ended[0]['at'])
        self.assertTrue(ended[0]['sdk_event_id'])
        self.assert_private()

    def test_stage_records_mock_clock_and_restores_parent(self):
        with patch('reception_diagnostics.time.monotonic', return_value=10.0):
            trace = Trace(self.path)
        with patch('reception_diagnostics.time.monotonic', side_effect=[11.0, 11.0, 11.125, 11.125]):
            with trace.stage('analysis', input_chars=12):
                self.assertEqual(trace.current_stage, 'analysis')
        self.assertEqual(trace.current_stage, 'process')
        rows = self.rows()
        self.assertEqual([r['event'] for r in rows], ['stage_started', 'stage_completed'])
        self.assertEqual(rows[-1]['duration_ms'], 125)
        self.assertEqual(rows[-1]['elapsed_ms'], 1125)

    def test_stage_failure_preserves_exception_without_message(self):
        error = ValueError(self.secret + self.body + 'secret_exception_message')
        with self.assertRaises(ValueError) as caught:
            with self.trace.stage('reply'):
                raise error
        self.assertIs(caught.exception, error)
        self.assertEqual(self.rows()[-1]['error_type'], 'ValueError')
        self.assertEqual(self.trace.current_stage, 'process')
        self.assert_private()

    def test_model_calls_keep_identity_count_and_mock_timing(self):
        middleware = DiagnosticMiddleware(self.trace, 'analysis')
        result = SimpleNamespace(content=self.body, credential=self.secret)
        async def next_handler():
            return result
        async def run():
            for _ in range(2):
                actual = await middleware.on_model_call(self.agent,
                    {'messages': [self.body], 'tools': [self.secret]}, next_handler)
                self.assertIs(actual, result)
        # Replace the module binding, so asyncio retains its own real clock.
        clock = SimpleNamespace(monotonic=Mock(side_effect=[1, 1, 1.25, 1.25, 2, 2, 2.5, 2.5]))
        with patch('reception_diagnostics.time', clock):
            asyncio.run(run())
        rows = self.rows()
        self.assertEqual([r['call_seq'] for r in rows], [1, 1, 2, 2])
        self.assertEqual([r['duration_ms'] for r in rows if 'duration_ms' in r], [250, 500])
        self.assertEqual([r['message_count'] for r in rows], [1] * 4)
        self.assert_private()

    def test_model_failure_preserves_original_error_and_status(self):
        middleware = DiagnosticMiddleware(self.trace, 'reply')
        error = RuntimeError(self.secret + self.body + 'secret_exception_message')
        error.status_code = 429
        async def failing():
            raise error
        with self.assertRaises(RuntimeError) as caught:
            asyncio.run(middleware.on_model_call(self.agent, {'messages': [self.body]}, failing))
        self.assertIs(caught.exception, error)
        row = self.rows()[-1]
        self.assertEqual(row['event'], 'model_call_failed')
        self.assertEqual(row['error_type'], 'RuntimeError')
        self.assertEqual(row['http_status'], 429)
        self.assert_private()

    def test_real_sdk_events_are_forwarded_and_schema_failure_visible(self):
        middleware = DiagnosticMiddleware(self.trace, 'reply')
        middleware.call_seq = 2
        events = [
            TextBlockDeltaEvent(reply_id='r', block_id='b', delta=self.body),
            ToolCallStartEvent(reply_id='r', tool_call_id='t', tool_call_name='GenerateStructuredOutput'),
            ToolCallDeltaEvent(reply_id='r', tool_call_id='t', delta=self.secret),
            ToolResultEndEvent(reply_id='r', tool_call_id='t', state=ToolResultState.ERROR,
                               metadata={'private': self.body}),
            ModelCallEndEvent(reply_id='r', input_tokens=123, output_tokens=17),
            ReplyEndEvent(session_id='s', reply_id='r', finished_reason='error',
                          error=ErrorInfo(type='connection', message='secret_exception_message')),
        ]
        async def next_handler():
            for event in events:
                yield event
        async def run():
            return [e async for e in middleware.on_reply(self.agent, {}, next_handler)]
        actual = asyncio.run(run())
        self.assertEqual(len(actual), len(events))
        for a, b in zip(actual, events):
            self.assertIs(a, b)
        rows = self.rows()
        tool = next(r for r in rows if r['event'] == 'tool_completed')
        self.assertEqual(tool['tool_kind'], 'structured_output')
        self.assertEqual(tool['tool_state'], 'error')
        self.assertEqual(tool['call_seq'], 2)
        usage = next(r for r in rows if r['event'] == 'model_usage')
        self.assertEqual((usage['input_tokens'], usage['output_tokens']), (123, 17))
        final = next(r for r in rows if r['event'] == 'agent_completed')
        self.assertEqual(final['error_category'], 'connection')
        self.assert_private()

    def test_diagnostic_file_error_does_not_break_execution(self):
        trace = Trace(Path(self.temp.name) / 'missing' / 'trace.jsonl')
        trace.emit('test', input_chars=4)
        with trace.stage('analysis'):
            pass

    def test_known_schema_error_gets_fixed_code_without_private_text(self):
        middleware = DiagnosticMiddleware(self.trace, 'reply')
        events = [
            ToolCallStartEvent(reply_id='r', tool_call_id='t', tool_call_name='GenerateStructuredOutput'),
            ToolResultTextDeltaEvent(reply_id='r', tool_call_id='t',
                delta=self.secret + self.body + 'secret_exception_message '
                      'ValidationError: asked_target=null forbids follow-up questions in text'),
            ToolResultEndEvent(reply_id='r', tool_call_id='t', state=ToolResultState.ERROR),
        ]
        async def next_handler():
            for event in events:
                yield event
        async def run():
            return [e async for e in middleware.on_reply(self.agent, {}, next_handler)]
        actual = asyncio.run(run())
        for a, b in zip(actual, events):
            self.assertIs(a, b)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['validation_code'], 'question_disallowed')
        self.assertEqual(rows[0]['tool_state'], 'error')
        self.assertEqual(middleware.tool_errors, {})
        self.assertEqual(middleware.tools, {})
        self.assert_private()

    def test_unknown_or_non_schema_tool_text_has_no_classification(self):
        middleware = DiagnosticMiddleware(self.trace, 'reply')
        events = []
        for tool_id, tool_name, text in [
            ('unknown', 'GenerateStructuredOutput', self.secret + self.body + 'secret_exception_message'),
            ('other', 'OtherTool', self.secret + ' asked_target=null forbids ' + self.body),
        ]:
            events.extend([
                ToolCallStartEvent(reply_id='r', tool_call_id=tool_id, tool_call_name=tool_name),
                ToolResultTextDeltaEvent(reply_id='r', tool_call_id=tool_id, delta=text),
                ToolResultEndEvent(reply_id='r', tool_call_id=tool_id, state=ToolResultState.ERROR),
            ])
        async def next_handler():
            for event in events:
                yield event
        async def run():
            return [e async for e in middleware.on_reply(self.agent, {}, next_handler)]
        actual = asyncio.run(run())
        self.assertEqual(len(actual), len(events))
        for a, b in zip(actual, events):
            self.assertIs(a, b)
        rows = self.rows()
        self.assertEqual(len(rows), 2)
        self.assertEqual([row['tool_kind'] for row in rows], ['structured_output', 'other'])
        for row in rows:
            self.assertNotIn('validation_code', row)
        self.assert_private()


if __name__ == '__main__':
    unittest.main()

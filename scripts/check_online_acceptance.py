#!/usr/bin/env python3
"""Explicit live acceptance using new demo customers only; never retries failed writes.

Credentials: restricted JSON file {"username": ..., "password": ...}.
Modes: options (GET only), run (creates new isolated customers and sends messages).
No model calls occur until the operator explicitly runs the `run` mode.
"""
import argparse
import base64
import concurrent.futures
import datetime
import json
import os
from pathlib import Path
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


FIELDS = ('location', 'duration', 'symptoms', 'diagnosis', 'medication', 'product_history')
OPTIONAL = ('aggravation', 'morning_stiffness', 'old_injury', 'mobility')


class AcceptanceFailure(RuntimeError):
    pass


def require(value, code):
    if not value:
        raise AcceptanceFailure(code)


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class Probe:
    def __init__(self, args):
        self.args = args
        secret = args.auth_file.resolve()
        require(secret.is_file() and not secret.is_symlink(), 'auth_file_not_regular')
        require(secret.stat().st_mode & 0o077 == 0, 'auth_file_requires_mode_0600')
        auth = json.loads(secret.read_text())
        self.authorization = 'Basic ' + base64.b64encode((auth['username'] + ':' + auth['password']).encode()).decode()
        self.redactions = [auth['username'], auth['password'], self.authorization]
        self.base = args.base.rstrip('/')
        require(urllib.parse.urlsplit(self.base).scheme == 'https', 'https_required')
        require(not urllib.parse.urlsplit(self.base).username and not urllib.parse.urlsplit(self.base).query, 'base_must_not_include_credentials')
        self.stop = threading.Event()
        self.results = []
        self.lock = threading.Lock()
        self.output = args.output.resolve()
        self.output.mkdir(parents=True, exist_ok=False, mode=0o700)

    def clean(self, value):
        if isinstance(value, dict):
            return {k: '[REDACTED]' if any(x in k.lower() for x in ('password', 'authorization', 'token', 'secret', 'api_key'))
                    else self.clean(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.clean(x) for x in value]
        if isinstance(value, str):
            for secret in sorted(self.redactions, key=len, reverse=True):
                if secret:
                    value = value.replace(secret, '[REDACTED]')
        return value

    def save(self, path, value):
        path = self.output / path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = path.with_name(path.name + '.tmp')
        temporary.write_text(json.dumps(self.clean(value), ensure_ascii=False, indent=2) + '\n')
        temporary.chmod(0o600)
        temporary.replace(path)

    def call(self, method, path, body=None, record=None):
        if method != 'GET':
            require(record is not None, 'write_requires_preflight_record')
            require(not (self.output / record).exists(), 'request_already_attempted_do_not_replay')
            self.save(record, dict(attempted_at=utc(), method=method, path=path, body=body))
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        req = urllib.request.Request(self.base + '/api' + path, data=data, method=method,
                                     headers={'Authorization': self.authorization, 'Origin': self.base,
                                              'Content-Type': 'application/json'})
        # Writes are attempted once. A disconnected status GET may reconcile the same original request; TLS stays verified.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                     urllib.request.HTTPSHandler(context=ssl.create_default_context()))
        try:
            with opener.open(req, timeout=self.args.http_timeout) as response:
                result = json.load(response)
        except urllib.error.HTTPError as error:
            try:
                response = json.loads(error.read())
            except (ValueError, UnicodeDecodeError):
                response = {'note': 'non_json_error_body_not_recorded'}
            if record:
                self.save(record + '.response.json', {'http_status': error.code, 'body': response})
            raise AcceptanceFailure('http_' + str(error.code) + '_original_request_preserved') from None
        except OSError as error:
            self.save('read-or-transport-errors/' + uuid.uuid4().hex + '.json', dict(at=utc(), method=method, path=path, type=type(error).__name__, errno=getattr(error, 'errno', None), write_replayed=False))
            raise AcceptanceFailure('transport_failure_no_write_retry_original_request_preserved') from None
        except ValueError as error:
            self.save('json-errors/' + uuid.uuid4().hex + '.json', dict(at=utc(), method=method, path=path, type=type(error).__name__, position=getattr(error, 'pos', None), write_replayed=False))
            raise AcceptanceFailure('json_failure_no_retry_original_request_preserved') from None
        if record:
            self.save(record + '.response.json', result)
        return result

    def receipt(self, value, conversation, status):
        require(value.get('conversation_id') == conversation and value.get('message_id')
                and type(value.get('seq')) is int and value['seq'] > 0
                and value.get('status') == status and value.get('source_kind') == 'business_api', 'invalid_formal_receipt')

    def history_receipt(self, rows, receipt, text, role):
        matches = [x for x in rows.get('items', []) if str(x.get('message_id')) == str(receipt['message_id'])]
        require(len(matches) == 1 and matches[0].get('seq') == receipt['seq']
                and matches[0].get('content') == text and matches[0].get('role') == role, 'formal_id_seq_body_role_mismatch')
        return matches[0]

    def turn(self, case, cid, conversation, text, index, prior, intake=True):
        require(not self.stop.is_set(), 'batch_stopped_due_to_first_failure')
        folder = f'{case}/turn-{index:02}'
        request = f'{self.args.batch}-{case}-{index:02}'
        body = dict(conversation_id=conversation, client_message_id=request, text=text)
        started = time.monotonic()
        receipt = self.call('POST', f'/business/customers/{cid}/customer-messages', body, folder + '/request.json')
        self.receipt(receipt, conversation, 'received')
        deadline = time.monotonic() + self.args.turn_timeout
        polls = []
        read_gaps = []
        while True:
            try:
                status = self.call('GET', f'/business/customers/{cid}/analysis/status')
            except AcceptanceFailure as failure:
                if not str(failure).startswith('transport_failure') or len(read_gaps) >= 2:
                    raise
                read_gaps.append(dict(at=utc(), failure=str(failure), action='read_only_original_request_reconciliation', write_replayed=False))
                self.save(folder + '/read-disconnections.json', read_gaps)
                require(time.monotonic() < deadline, 'turn_timeout_after_read_disconnect_no_write_replay')
                time.sleep(self.args.poll_seconds)
                continue
            reply = status.get('reply') or {}
            polls.append(dict(at=utc(), request_id=reply.get('request_id'), phase=reply.get('phase'),
                              full_analysis=(status.get('full_analysis') or {}).get('persistence_status')))
            self.save(folder + '/latest-status.json', status)
            self.save(folder + '/polls.json', polls)
            require(reply.get('request_id') == request, 'status_request_binding_changed')
            require(not status.get('reply_error') and reply.get('phase') not in ('review', 'cancelled', 'superseded')
                    and not reply.get('reason_code'), 'turn_failed_or_requires_review')
            if reply.get('phase') == 'visible' and reply.get('business_synced') is True:
                require((status.get('full_analysis') or {}).get('persistence_status') == 'saved', 'visible_without_saved_full_analysis')
                require((status.get('reception_sop') or {}).get('delivery_status') == 'confirmed', 'sop_delivery_not_confirmed')
                break
            require(time.monotonic() < deadline, 'turn_timeout_no_retry')
            # Read-only polling is not a retry of the write or a recovery action.
            time.sleep(self.args.poll_seconds)
        messages = self.call('GET', f'/business/customers/{cid}/messages?limit=50')
        panel = self.call('GET', f'/business/customers/{cid}/panel')
        events = self.call('GET', f'/business/customers/{cid}/events?request_id={urllib.parse.quote(request)}&limit=500')
        for name, data in [('messages', messages), ('panel', panel), ('events', events)]:
            self.save(folder + '/' + name + '.json', data)
        require(str(status.get('customer_id')) == cid and status.get('conversation_id') == conversation, 'status_scope_changed')
        binding = panel.get('customer_analysis_binding') or {}
        require(binding.get('status') == 'current' and binding.get('request_id') == request
                and str(binding.get('customer_id')) == cid and binding.get('conversation_id') == conversation
                and binding.get('through_message_seq') == receipt['seq'], 'independent_analysis_binding_not_current')
        full = status['full_analysis']['receipt']
        require(full.get('request_id') == request and full.get('profile_id') == panel.get('profile', {}).get('profile_id')
                and full.get('profile_version') == panel.get('profile', {}).get('version_no')
                and full.get('analysis_revision') == binding.get('analysis_revision'), 'independent_analysis_version_mismatch')
        self.history_receipt(messages, receipt, text, 'customer')
        sent = reply.get('sync_receipt') or {}
        self.receipt(sent, conversation, 'visible')
        formal = next((x for x in messages.get('items', []) if str(x.get('message_id')) == str(sent['message_id'])), {})
        require(bool(formal.get('content')), 'formal_reply_body_missing')
        self.history_receipt(messages, sent, formal['content'], 'ai')
        require(panel.get('dynamics', {}).get('recommended_script') == formal['content'], 'saved_analysis_reply_text_mismatch')
        require(sent['seq'] == receipt['seq'] + 1, 'unexpected_interleaved_message')
        require(not any(x.get('request_id') == request for x in messages.get('local_visible', [])), 'local_preview_not_replaced')
        sop = status.get('reception_sop') or {}
        projection = sop.get('projection') or {}
        before = (prior or {}).get('asked') or []
        after = projection.get('asked') or []
        newly_asked = [x for x in after if x not in before]
        if intake:
            require(len(newly_asked) <= 1 and after == before + newly_asked, 'multiple_or_reordered_intake_question_targets')
            require(projection.get('optional_asked_count', 0) <= 1, 'optional_question_budget_exceeded')
        # Structural question-target assertion; phrasing still requires browser/manual review.
        target = newly_asked[0] if newly_asked else None
        if self.args.check_idempotency:
            same = self.call('POST', f'/business/customers/{cid}/customer-messages', body, folder + '/same-request-check.json')
            require(all(same.get(k) == receipt.get(k) for k in ('message_id', 'conversation_id', 'seq')), 'duplicate_request_changed_receipt')
            after_messages = self.call('GET', f'/business/customers/{cid}/messages?limit=50')
            after_status = self.call('GET', f'/business/customers/{cid}/analysis/status')
            self.save(folder + '/idempotency-messages.json', after_messages)
            self.save(folder + '/idempotency-status.json', after_status)
            require(after_messages.get('last_message_seq') == messages.get('last_message_seq')
                    and [x.get('message_id') for x in after_messages.get('items', [])] == [x.get('message_id') for x in messages.get('items', [])]
                    and after_status.get('reply', {}).get('request_id') == request
                    and after_status.get('full_analysis', {}).get('receipt') == status['full_analysis']['receipt'], 'duplicate_request_changed_history_or_analysis')
        result = dict(request_id=request, received=receipt, sent=sent, customer_text=text,
                      reply_text=formal['content'], analysis_binding=binding, projection=projection,
                      next_question=target, read_disconnections=read_gaps, elapsed_seconds=round(time.monotonic()-started, 3), passed=True)
        self.save(folder + '/assessment.json', result)
        print(json.dumps(dict(case=case, turn=index, request_id=request, passed=True, next_question=target), ensure_ascii=False), flush=True)
        return result

    def case(self, index, material, options):
        case = f'customer-{index:02}'
        result = dict(case=case, started_at=utc(), passed=False, turns=[])
        started = time.monotonic()
        try:
            require(not self.stop.is_set(), 'batch_stopped_due_to_first_failure')
            body = dict(material.get('create_extra') or {})
            body.update(request_id=f'{self.args.batch}-{case}-create', username=f'{self.args.batch}-{case}',
                        nickname=f'{self.args.batch}-{case}', scenario=material.get('scenario', 'new'),
                        user_source=material['source'], repurchase_target_id=material['target_id'], product_id=material['product_id'])
            created = self.call('POST', '/business/demo-customers', body, case + '/create-request.json')
            require(created.get('created') is True and created.get('customer_id') and created.get('conversation_id'), 'customer_not_newly_created')
            cid, conversation = str(created['customer_id']), created['conversation_id']
            require(not cid.startswith('harness-'), 'synthetic_customer_not_business_acceptance')
            result.update(customer_id=cid, conversation_id=conversation, create_request_id=body['request_id'])
            self.save(case + '/summary.json', result)
            welcome_body = dict(conversation_id=conversation, client_message_id='welcome-' + body['request_id'], text=material['welcome_text'])
            welcome = self.call('POST', f'/business/customers/{cid}/welcome', welcome_body, case + '/welcome-request.json')
            self.receipt(welcome, conversation, 'visible')
            welcome_history = self.call('GET', f'/business/customers/{cid}/messages?limit=50')
            self.save(case + '/welcome-messages.json', welcome_history)
            self.history_receipt(welcome_history, welcome, welcome_body['text'], 'ai')
            result['welcome_receipt'] = welcome
            text, prior = material['opening'], {}
            for turn_index in range(1, self.args.max_turns + 1):
                row = self.turn(case, cid, conversation, text, turn_index, prior,
                                intake=not self.args.functional_one_turn)
                result['turns'].append(row)
                self.save(case + '/summary.json', result)
                prior = row['projection']
                if self.args.functional_one_turn:
                    break
                if prior.get('outcome') == 'complete':
                    require(all(prior.get('slots', {}).get(f, {}).get('status') == 'answered' for f in FIELDS), 'intake_false_complete')
                    break
                require(prior.get('outcome') not in ('incomplete', 'referral', 'unknown_diagnosis', 'preventive_care'), 'unexpected_intake_terminal_outcome')
                target = row['next_question']
                require(target in material['answers'] and target in FIELDS + OPTIONAL, 'missing_material_for_actual_question')
                text = material['answers'][target]
            else:
                raise AcceptanceFailure('max_turns_reached')
            for followup in ([] if self.args.functional_one_turn else material.get('after_intake', [])):
                row = self.turn(case, cid, conversation, followup['text'], len(result['turns'])+1, prior, intake=False)
                result['turns'].append(row)
                prior = row['projection']
                for expected in followup.get('reply_contains', []):
                    require(expected in row['reply_text'], 'followup_reply_missing_expected_source_fact')
            result['passed'] = True
        except Exception as error:
            self.stop.set()
            result['first_failure'] = dict(type=type(error).__name__, code=str(error) if isinstance(error, AcceptanceFailure) else 'unexpected_error_details_not_echoed', at=utc())
        result['elapsed_seconds'] = round(time.monotonic()-started, 3)
        self.save(case + '/summary.json', result)
        with self.lock:
            self.results.append(result)
            self.save('progress.json', dict(updated_at=utc(), cases=self.results))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['options', 'run'])
    parser.add_argument('--base', default='https://ai-dev.xcjk.com:8090')
    parser.add_argument('--auth-file', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='Must not exist; never resumes or overwrites an earlier run')
    parser.add_argument('--material', type=Path)
    parser.add_argument('--customers', type=int, choices=[1, 3, 5], default=1)
    parser.add_argument('--batch', default='online-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
    parser.add_argument('--turn-timeout', type=int, default=480)
    parser.add_argument('--http-timeout', type=int, default=90)
    parser.add_argument('--poll-seconds', type=float, default=3)
    parser.add_argument('--max-turns', type=int, default=12)
    parser.add_argument('--check-idempotency', action='store_true', help='Re-submit exact successful request only, then independently compare history and analysis')
    parser.add_argument('--functional-one-turn', action='store_true',
                        help='Check one complete receive/analyze/save/send transaction per customer; do not assess conversation content or intake completion')
    args = parser.parse_args()
    require(re.fullmatch(r'[A-Za-z0-9_-]{1,72}', args.batch), 'invalid_batch_identifier')
    require(0.5 <= args.poll_seconds <= 30, 'poll_seconds_out_of_range')
    probe = Probe(args)
    try:
        options = probe.call('GET', '/customer-create-options')
        probe.save('live-create-options.json', options)
        health = probe.call('GET', '/health')
        probe.save('health.json', health)
        if args.mode == 'options':
            print(json.dumps(dict(mode='options', output=str(probe.output), scope='GET_only_no_customer_or_model_writes')))
            return 0
        require(args.material and args.material.is_file(), 'material_file_required')
        material = json.loads(args.material.read_text())
        require(material.get('source') in [x['value'] for x in options.get('sources', [])], 'source_not_in_current_options')
        target = next((x for x in options.get('targets', []) if x.get('repurchase_target_id') == material.get('target_id')), None)
        require(target is not None, 'target_not_in_current_options')
        require(material.get('product_id') in [x['product_id'] for x in target.get('products', [])], 'product_not_in_current_target')
        require(all(isinstance(material.get(k), str) and material[k].strip() for k in ('welcome_text', 'opening')), 'welcome_and_opening_required')
        if not args.functional_one_turn:
            require(all(isinstance(material.get('answers', {}).get(k), str) and material['answers'][k].strip() for k in FIELDS + OPTIONAL), 'single_fact_answers_required')
        probe.save('material.json', material)
        started = time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.customers) as pool:
            results = list(pool.map(lambda i: probe.case(i, material, options), range(1, args.customers+1)))
        report = dict(started_batch=args.batch, completed_at=utc(), requested_customers=args.customers,
                      passed=all(x['passed'] for x in results), success_count=sum(x['passed'] for x in results),
                      elapsed_seconds=round(time.monotonic()-started, 3), cases=results,
                      scope=('one-turn functional transaction: create/welcome/receive/analyze/save/send/readback/idempotency; no content-quality or complete-intake assessment'
                             if args.functional_one_turn else 'real HTTPS edge, new demo customers, real model and business writes'),
                      functional_one_turn=args.functional_one_turn,
                      not_covered=['browser streaming bubble/refresh/network/tab takeover', 'restart/interrupted-task recovery',
                                   'server resource/memory/queue sampling', 'existing 443 and MinIO preservation checks',
                                   'manual review of single-meaning question phrasing'])
        probe.save('result.json', report)
        print(json.dumps(dict(passed=report['passed'], success_count=report['success_count'], output=str(probe.output))))
        return 0 if report['passed'] else 1
    except Exception as error:
        probe.save('first-failure.json', dict(at=utc(), type=type(error).__name__, code=str(error) if isinstance(error, AcceptanceFailure) else 'unexpected_error_details_not_echoed', automatic_retry=False))
        print(json.dumps(dict(passed=False, output=str(probe.output), note='first_failure_preserved_no_automatic_retry')))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

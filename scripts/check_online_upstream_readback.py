#!/usr/bin/env python3
"""Independent upstream readback: one in-memory login, then GET only, no retries.

Reads successful acceptance results and their original latest-status/messages files.
Never contacts the new runtime and never saves credentials or bearer tokens.
"""
import argparse
import datetime
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import time
import urllib.parse

ROOT = Path(__file__).resolve().parents[1]
ANALYSIS_FIELDS = ('current_round_score', 'customer_states', 'concern', 'intent',
                  'ai_action_suggestion', 'recommended_script', 'emotion_score',
                  'purchase_intent_score', 'predicted_repurchase_rate', 'calibration_metadata')
DYNAMIC_FIELDS = ANALYSIS_FIELDS[:-1]
TIME_PRECISION_EVIDENCE = ROOT/'outputs/online-deployment-20261016/upstream-time-precision-evidence-01.json'


class ReadbackFailure(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise ReadbackFailure(message)


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def same(left, right):
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(same(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
    return left == right


def time_instant(value):
    require(isinstance(value, str), '分析时间不是 ISO 8601 字符串')
    try:
        result = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise ReadbackFailure('分析时间不是有效 ISO 8601 时间') from None
    require(result.tzinfo is not None and result.microsecond % 1000 == 0, '分析时间必须包含时区并规范到毫秒精度')
    return result.astimezone(datetime.timezone.utc)


def analysis_time_comparison(receipt_time, persisted_time):
    # Verified source: receipt truncates microseconds; MySQL DATETIME(3) rounds.
    # A common underlying instant can therefore differ only by 0 or +1 ms.
    delta = time_instant(persisted_time) - time_instant(receipt_time)
    micros = delta.days*86400000000 + delta.seconds*1000000 + delta.microseconds
    return dict(original_receipt_analyzed_at=receipt_time, persisted_profile_analyzed_at=persisted_time,
                persisted_minus_receipt_microseconds=micros, persisted_minus_receipt_milliseconds=micros/1000,
                supported_precision_difference=micros in (0, 1000),
                policy='receipt milliseconds truncation versus MySQL DATETIME(3) rounding; only 0 or +1 ms',
                source_evidence=str(TIME_PRECISION_EVIDENCE))


def load_cases(paths):
    selected = []
    seen = set()
    for path in paths:
        path = path.resolve()
        value = json.loads(path.read_text())
        rows = value.get('cases') if 'cases' in value else [value]
        require(isinstance(rows, list), '验收结果 cases 格式无效')
        for case in rows:
            if case.get('passed') is not True:
                continue
            cid = case.get('customer_id')
            require(isinstance(cid, str) and cid.isdecimal() and int(cid) > 0, '验收 customer_id 不是正整数文本')
            require(cid not in seen, '输入结果重复包含同一个客户，请按最终成功批次选择')
            require(re.fullmatch(r'customer-\d{2}', case.get('case', '')), '验收 case 目录名称无效')
            turns = case.get('turns')
            require(isinstance(turns, list) and turns and all(x.get('passed') is True for x in turns), '成功客户缺少逐轮成功证据')
            case_dir = path.parent / case['case'] if 'cases' in value else path.parent
            folder = case_dir / f'turn-{len(turns):02}'
            status_file = next((p for p in (folder/'latest-status.json', folder/'status.json') if p.is_file()), None)
            require(status_file is not None and (folder/'messages.json').is_file(), '缺少尾轮原 status 或 messages 文件')
            status = json.loads(status_file.read_text())
            messages = json.loads((folder/'messages.json').read_text())
            selected.append(dict(result_file=str(path), status_file=str(status_file), case=case, turn=turns[-1],
                                 status=status, messages=messages))
            seen.add(cid)
    require(bool(selected), '没有可独立回读的成功客户')
    return selected


class Upstream:
    def __init__(self, auth_file, report):
        require(auth_file.is_file() and not auth_file.is_symlink() and auth_file.stat().st_mode & 0o077 == 0,
                '业务认证文件必须为权限 0600 或更严格的普通文件')
        self.config = json.loads(auth_file.read_text())
        require(all(isinstance(self.config.get(k), str) and self.config[k] for k in
                    ('account_name', 'password', 'expected_user_id', 'expected_enterprise_id')), '业务认证配置缺少必要字段')
        self.base = urllib.parse.urlsplit(self.config.get('base_url', 'https://ai-dev.xcjk.com'))
        require(self.base.scheme == 'https' and self.base.hostname and not self.base.username and not self.base.password
                and not self.base.query and not self.base.fragment and self.base.port in (None, 443),
                '独立上游必须是 HTTPS 443 地址，禁止通过新 runtime 代理')
        self.prefix = self.base.path.rstrip('/')
        self.report, self.bearer = report, None
        self.login_attempted = False
        self.context = ssl.create_default_context()

    def call(self, method, endpoint, body=None):
        if method != 'GET':
            require(method == 'POST' and endpoint == '/auth/login' and not self.login_attempted,
                    '只允许一次登录 POST，其余请求必须为 GET')
            self.login_attempted = True
        headers = {'Accept': 'application/json'}
        if self.bearer:
            headers['Authorization'] = 'Bearer ' + self.bearer
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
        connection = http.client.HTTPSConnection(self.base.hostname, self.base.port or 443,
                                                context=self.context, timeout=30)
        observation = dict(at=utc(), method=method, path=endpoint)
        self.report['requests'].append(observation)
        try:
            connection.request(method, self.prefix+endpoint, body=data, headers=headers)
            response = connection.getresponse()
            observation['http_status'] = response.status
            require(response.status == 200, f'{method} {endpoint} 返回 HTTP {response.status}；未重试')
            content = response.read(8 * 1024 * 1024 + 1)
            require(len(content) <= 8 * 1024 * 1024, '上游响应超过 8 MiB 检查上限')
            envelope = json.loads(content)
            require(isinstance(envelope, dict) and envelope.get('code') == 200 and 'data' in envelope,
                    f'{method} {endpoint} 不符合 code=200,data 成功信封契约')
            return envelope['data']
        finally:
            connection.close()

    def login(self):
        login = self.call('POST', '/auth/login', {k:self.config[k] for k in ('account_name', 'password')})
        employee = login.get('employee') or {}
        require(employee.get('user_id') == self.config['expected_user_id']
                and employee.get('enterprise_id') == self.config['expected_enterprise_id'], '登录员工或企业与指定身份不一致')
        require(login.get('token_type', 'bearer').lower() == 'bearer' and login.get('access_token')
                and type(login.get('expires_in')) is int and login['expires_in'] > 0, '登录返回缺少有效 bearer 契约')
        self.bearer = login['access_token']
        self.report['verified_identity'] = {k:employee[k] for k in ('user_id', 'enterprise_id')}
        # The login response and token are intentionally never returned or persisted.


def verify(client, source, report):
    case, turn, status = source['case'], source['turn'], source['status']
    cid, conversation, request = case['customer_id'], case['conversation_id'], turn['request_id']
    row = dict(customer_id=cid, conversation_id=conversation, original_request_id=request, passed=False,
               source_result=source['result_file'], source_status=source['status_file'])
    report['cases'].append(row)
    full = status.get('full_analysis') or {}
    record = (full.get('preview') or {}).get('receipt') or {}
    payload = record.get('payload') or {}
    expected = payload.get('analysis') or {}
    receipt = full.get('receipt') or {}
    received, sent = turn['received'], turn['sent']
    require(full.get('persistence_status') == record.get('persistence_status') == 'saved', '尾轮原分析没有 saved 凭证')
    require(record.get('request_id') == receipt.get('request_id') == payload.get('request_id') == request
            and same(record.get('upstream_receipt'), receipt), '尾轮原 request_id 或保存凭证绑定不一致')
    pid = receipt.get('profile_id')
    require(isinstance(pid, str) and pid.isdecimal() and int(pid) > 0, '尾轮缺少实际 profile_id')
    require(record.get('customer_id') == cid and record.get('conversation_id') == conversation
            and record.get('through_message_seq') == received['seq']
            and sent['seq'] == received['seq']+1, '尾轮客户、会话或 through_seq 绑定不一致')
    require(all(field in expected for field in ANALYSIS_FIELDS), '原完整 analysis 缺少十个必填保存字段')
    row['profile_id'] = pid
    profile = client.call('GET', '/customer-profile/'+pid)
    dynamics = client.call('GET', '/customer/'+cid+'/realtime-dynamics')
    messages = client.call('GET', '/conversation/messages/'+conversation+'?limit=100')
    require(profile.get('customer_id') == cid and profile.get('profile_id') == pid
            and profile.get('enterprise_id') == client.config['expected_enterprise_id']
            and profile.get('ended_at') is None, '上游画像归属或当前轮次状态不一致')
    require(profile.get('version_no') == receipt['profile_version'], '上游画像版本不匹配原保存凭证')
    row['analysis_time'] = analysis_time_comparison(receipt.get('analyzed_at'), profile.get('analyzed_at'))
    require(row['analysis_time']['supported_precision_difference'], '上游画像分析时间超出已证实的 0 或 +1ms 精度表示差')
    row['analysis_time']['direct_dynamic_analyzed_at'] = dynamics.get('analyzed_at')
    require(time_instant(dynamics.get('analyzed_at')) == time_instant(profile.get('analyzed_at')),
            '直接上游动态与画像的持久分析时间不一致')
    snapshot = profile.get('analysis_snapshot')
    require(isinstance(snapshot, dict), '上游画像没有 analysis_snapshot')
    row['analysis_fields'] = {}
    for field in ANALYSIS_FIELDS:
        row['analysis_fields'][field] = dict(profile_field_present=field in snapshot,
                                            profile_value_matches=field in snapshot and same(snapshot[field], expected[field]),
                                            expected_sha256=digest(expected[field]), actual_sha256=digest(snapshot.get(field)))
        require(row['analysis_fields'][field]['profile_value_matches'], f'直接上游画像 analysis_snapshot.{field} 与原提交不一致')
    for field in DYNAMIC_FIELDS:
        row['analysis_fields'][field]['dynamic_field_present'] = field in dynamics
        row['analysis_fields'][field]['dynamic_value_matches'] = field in dynamics and same(dynamics[field], expected[field])
        require(row['analysis_fields'][field]['dynamic_value_matches'], f'直接上游动态 {field} 与原提交不一致')
    row['analysis_fields']['calibration_metadata']['dynamic_field_exposed_by_schema'] = False
    sync = dynamics.get('sync_context') or {}
    require(dynamics.get('profile_id') == sync.get('profile_id') == pid
            and sync.get('conversation_id') == conversation
            and sync.get('profile_version') == receipt['profile_version']
            and sync.get('analysis_revision') == receipt['analysis_revision'], '直接上游动态画像、会话或分析版本与原凭证不一致')
    require(dynamics.get('analysis_status') in ('READY', 'STALE'), '直接上游动态没有已保存分析状态')
    require(profile.get('analyzed_through_message_key') == record['through_message_key'], '上游画像覆盖消息键不匹配原客户请求')
    require(profile.get('analysis_input_version') == payload['context']['profile_version'], '上游画像采用的分析输入版本不匹配')
    for field in ('initial_stage', 'current_stage'):
        require(profile.get(field) == dynamics.get(field) == payload['stage_assessment'][field], f'直接上游 {field} 与原阶段评估不一致')
    require(isinstance(messages.get('items'), list) and type(messages.get('has_more')) is bool, '直接历史分页 schema 无效')
    items = messages['items']
    seqs = [item.get('seq') for item in items]
    require(all(type(seq) is int and seq>0 for seq in seqs) and seqs == sorted(set(seqs), reverse=True), '直接历史不是唯一序号倒序')
    require(all(item.get('conversation_id') == conversation for item in items), '直接历史混入其他会话')
    for expected_receipt, sender, text, label in ((received, 1, turn['customer_text'], 'customer'),
                                                 (sent, 3, turn['reply_text'], 'reply')):
        matching = [item for item in items if item.get('message_id') == expected_receipt['message_id']]
        require(len(matching) == 1 and matching[0].get('seq') == expected_receipt['seq']
                and matching[0].get('sender_type') == sender and matching[0].get('message_type') == 1
                and matching[0].get('content', {}).get('text') == text
                and matching[0].get('customer_profile_id') == pid, f'直接正式 {label} 消息 id/seq/正文/画像不一致')
        row[label+'_message'] = dict(message_id=expected_receipt['message_id'], seq=expected_receipt['seq'],
                                     sender_type=sender, text_sha256=hashlib.sha256(text.encode()).hexdigest(), body_matches=True)
    require(items and items[0].get('message_id') == sent['message_id'], '验收后出现更晚的上游消息，原尾轮不再是当前绑定')
    formal = next((item for item in source['messages'].get('items', []) if item.get('message_id') == sent['message_id']), {})
    require(bool(formal.get('message_key')) and sync.get('through_message_key') == formal['message_key'],
            '直接上游动态未覆盖已正式发送的 AI 回复消息键')
    row.update(passed=True, analysis_status=dynamics['analysis_status'], profile_version=profile['version_no'],
               analysis_revision=sync['analysis_revision'], through_message_seq=received['seq'],
               through_message_key=record['through_message_key'], saved_analysis_snapshot_sha256=digest(snapshot),
               request_id_binding=dict(original_receipt_matches=True, direct_get_exposes_request_id=False,
                   direct_binding_fields=['profile_id', 'profile_version', 'analysis_revision', 'analyzed_at',
                                          'analyzed_through_message_key', 'ten_analysis_fields', 'formal_message_id_seq_body']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--acceptance-result', type=Path, nargs='+', required=True)
    parser.add_argument('--business-auth', type=Path, default=ROOT/'.secrets/business-auth.json')
    parser.add_argument('--output', type=Path, required=True, help='New JSON file, never overwrites earlier evidence')
    args = parser.parse_args()
    report = dict(started_at=utc(), passed=False, scope='direct verified HTTPS business upstream; one login POST then GET only',
                  requests=[], cases=[], not_verified=[
                    '业务 GET schema 不返回原 request_id；该 ID 从原提交稳定凭证核对，独立 GET 用画像/版本/分析时间/覆盖键/十字段/正式消息进行绑定',
                    '实时动态 schema 不返回 calibration_metadata；该第十字段从独立画像 analysis_snapshot 比较',
                    '本脚本不验证模型重新调用次数、浏览器行为或服务器容量'])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        parser.error('--output 已存在；首失败证据不会覆盖')
    started = time.monotonic()
    try:
        cases = load_cases(args.acceptance_result)
        schema_path = ROOT/'outputs/online-deployment-20261016/business-openapi.json'
        schema_bytes = schema_path.read_bytes()
        schema = json.loads(schema_bytes)
        require(all(endpoint in schema.get('paths', {}) for endpoint in
                    ('/auth/login', '/customer-profile/{profile_id}', '/customer/{customer_id}/realtime-dynamics',
                     '/conversation/messages/{conversation_id}')), '已记录 OpenAPI 缺少必要直接上游路径')
        require(set(ANALYSIS_FIELDS) == set(schema['components']['schemas']['RealtimeSyncAnalysis']['required']), 'OpenAPI 十字段契约已变化')
        report['openapi_reference'] = dict(path=str(schema_path), sha256=hashlib.sha256(schema_bytes).hexdigest())
        report['timestamp_precision_reference'] = dict(path=str(TIME_PRECISION_EVIDENCE),
            sha256=hashlib.sha256(TIME_PRECISION_EVIDENCE.read_bytes()).hexdigest(),
            accepted_persisted_minus_receipt_microseconds=[0, 1000])
        client = Upstream(args.business_auth, report)
        client.login()
        report['selected_successful_customers'] = len(cases)
        for source in cases:
            report['current_customer_id'] = source['case']['customer_id']
            verify(client, source, report)
        report.pop('current_customer_id', None)
        report['passed'] = all(case['passed'] for case in report['cases']) and len(report['cases']) == len(cases)
    except Exception as error:
        report['first_failure'] = dict(at=utc(), customer_id=report.get('current_customer_id'), type=type(error).__name__,
                                        message=str(error) if isinstance(error, ReadbackFailure)
                                        else '认证、TLS、网络、文件或响应读取失败；未重试，未提交业务写入', automatic_retry=False)
    finally:
        report['finished_at'] = utc()
        report['elapsed_seconds'] = round(time.monotonic()-started, 3)
        with os.fdopen(descriptor, 'w') as output:
            json.dump(report, output, ensure_ascii=False, indent=2)
            output.write('\n')
    print(json.dumps(dict(passed=report['passed'], successful_customers=sum(case['passed'] for case in report['cases']),
                          output=str(args.output), first_failure=report.get('first_failure')), ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

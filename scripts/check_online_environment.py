#!/usr/bin/env python3
"""Read-only HTTPS production entry checks. No model calls, business API writes or retries.

Only GET /, a real /assets/ file, /api/health, /api/reception/sops,
/api/activity/events, and externally denied maintenance paths are requested.
The authentication file is restricted JSON: {"username": ..., "password": ...}.
"""
import argparse
import base64
import datetime
import errno
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import time
import urllib.parse


class CheckFailure(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise CheckFailure(message)


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class EnvironmentProbe:
    def __init__(self, args, report):
        self.args, self.report = args, report
        base = urllib.parse.urlsplit(args.base)
        require(base.scheme == 'https' and base.hostname and not base.username and not base.password
                and base.path in ('', '/') and not base.query and not base.fragment,
                '--base 必须为无路径、无凭据的 HTTPS Origin')
        require(base.port == 8090, '--base 必须使用生产入口端口 8090')
        self.host, self.port = base.hostname, base.port
        self.origin = 'https://' + base.netloc
        self.origin443 = 'https://' + base.hostname
        secret = args.auth_file
        require(secret.is_file() and not secret.is_symlink(), '认证文件必须为非符号链接的普通文件')
        require(secret.stat().st_mode & 0o077 == 0, '认证文件权限必须为 0600 或更严格')
        auth = json.loads(secret.read_text())
        require(isinstance(auth, dict) and isinstance(auth.get('username'), str) and auth['username']
                and isinstance(auth.get('password'), str) and auth['password'], '认证文件缺少 username 或 password')
        self.authorization = 'Basic ' + base64.b64encode((auth['username'] + ':' + auth['password']).encode()).decode()
        self.context = ssl.create_default_context()

    def connection(self, timeout=15):
        # http.client does not use proxy environment variables and does not follow redirects.
        return http.client.HTTPSConnection(self.host, self.port, context=self.context, timeout=timeout)

    def headers(self, authenticated=True, origin=None):
        headers = {'Accept': '*/*', 'User-Agent': 'sales-environment-acceptance/1'}
        if authenticated:
            headers['Authorization'] = self.authorization
        if origin is not None:
            headers['Origin'] = origin
        return headers

    def request(self, path, *, authenticated=True, origin=None, expected=200):
        connection = self.connection()
        started = time.monotonic()
        try:
            connection.request('GET', path, headers=self.headers(authenticated, origin))
            response = connection.getresponse()
            # The verified TLS handshake has already completed at this point.
            if 'tls' not in self.report:
                peer = connection.sock
                self.report['tls'] = dict(verified=True, server_name=self.host,
                                          protocol=peer.version() if peer else None,
                                          cipher=peer.cipher()[0] if peer else None)
            require(response.status == expected,
                    f'GET {path} 状态码应为 {expected}，实际为 {response.status}')
            body = response.read(2 * 1024 * 1024 + 1)
            require(len(body) <= 2 * 1024 * 1024, f'GET {path} 响应超过 2 MiB 检查上限')
            self.report['requests'].append(dict(method='GET', path=path, authenticated=authenticated,
                                               origin=origin, status=response.status,
                                               bytes=len(body), elapsed_seconds=round(time.monotonic()-started, 3)))
            return body, dict(response.getheaders())
        finally:
            connection.close()

    def sse(self):
        connection = self.connection(timeout=40)
        started = time.monotonic()
        measurements = self.report['sse'] = {'frames': [], 'started_at': utc()}
        try:
            connection.request('GET', '/api/activity/events', headers=self.headers(True, self.origin))
            response = connection.getresponse()
            require(response.status == 200, f'SSE 状态码应为 200，实际为 {response.status}')
            require(response.getheader('Content-Type', '').startswith('text/event-stream'), 'SSE Content-Type 不是 text/event-stream')
            require(response.getheader('X-Accel-Buffering', '').lower() == 'no', 'SSE 未返回 X-Accel-Buffering: no')
            require(not response.getheader('Content-Encoding'), 'SSE 不应启用内容压缩')
            measurements['headers_elapsed_seconds'] = round(time.monotonic()-started, 3)

            def frame():
                data = bytearray()
                while True:
                    line = response.readline(8193)
                    require(bool(line), 'SSE 在完整帧结束前关闭')
                    require(len(line) <= 8192, 'SSE 单行超过 8 KiB 检查上限')
                    data.extend(line)
                    require(len(data) <= 65536, 'SSE 单帧超过 64 KiB 检查上限')
                    if line in (b'\n', b'\r\n'):
                        return bytes(data)

            first = frame()
            first_at = time.monotonic()
            require(first.strip() == b': connected', 'SSE 首帧应为 : connected')
            require(first_at-started < 5, f'SSE 首帧耗时 {first_at-started:.3f} 秒，应小于 5 秒')
            measurements['first_frame_seconds'] = round(first_at-started, 3)
            measurements['frames'].append(dict(kind='connected', at=utc(), elapsed_seconds=round(first_at-started, 3), bytes=len(first)))
            last_at, heartbeat_count = first_at, 0
            deadline = started + 75
            while heartbeat_count < 2:
                require(time.monotonic() < deadline, '75 秒内未观察到两次真实 SSE 心跳；请在无业务写入期间单独检查')
                value = frame()
                now = time.monotonic()
                gap = now-last_at
                kind = 'keepalive' if value.strip() == b': keepalive' else 'activity'
                measurements['frames'].append(dict(kind=kind, at=utc(), elapsed_seconds=round(now-started, 3),
                                                    since_previous_frame_seconds=round(gap, 3), bytes=len(value)))
                # Do not record unrelated live-customer activity payloads.
                if kind == 'keepalive':
                    require(27 <= gap <= 35,
                            f'SSE 心跳距前帧 {gap:.3f} 秒，应为 27 至 35 秒；可能存在代理缓冲或调度延迟')
                    heartbeat_count += 1
                last_at = now
            measurements.update(passed=True, keepalive_count=heartbeat_count,
                                elapsed_seconds=round(time.monotonic()-started, 3))
        finally:
            connection.close()

    def private_port(self, target):
        host, separator, port = target.rpartition(':')
        require(bool(separator) and port.isdigit(), '--check-private-port 格式必须为 IP:PORT')
        host = host.strip('[]')
        ipaddress.ip_address(host)
        port = int(port)
        require(port == 8098, '私网端口检查只允许探测目标 8098')
        started = time.monotonic()
        try:
            connection = socket.create_connection((host, port), timeout=3)
        except OSError as error:
            unreachable = isinstance(error, (socket.timeout, ConnectionRefusedError)) or error.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH)
            require(unreachable, '8098 TCP 探测发生无法判定为不可达的网络错误')
            self.report['private_port'] = dict(target=target, externally_unreachable=True,
                                               result='timeout' if isinstance(error, socket.timeout) else 'refused_or_unreachable',
                                               elapsed_seconds=round(time.monotonic()-started, 3), timeout_seconds=3)
        else:
            connection.close()
            self.report['private_port'] = dict(target=target, externally_unreachable=False,
                                               elapsed_seconds=round(time.monotonic()-started, 3))
            raise CheckFailure('8098 TCP 连接成功，运行端口可从本地外网路径访问')

    def run(self):
        self.report['current_check'] = '未认证页面、API、SSE 拦截'
        for path in ('/', '/api/health', '/api/activity/events'):
            _, headers = self.request(path, authenticated=False, expected=401)
            require(any(k.lower() == 'www-authenticate' and v.startswith('Basic ') for k, v in headers.items()),
                    f'GET {path} 缺少 Basic WWW-Authenticate 头')
        self.report['checks']['unauthenticated_page_api_sse'] = True

        self.report['current_check'] = '真实静态资源认证'
        html, _ = self.request('/')
        assets = re.findall(r'(?:src|href)=[\"\']((?:\./|/)assets/[^\"\']+)[\"\']', html.decode('utf-8'))
        require(bool(assets), '认证首页未找到真实 /assets/ 资源')
        asset = urllib.parse.urlsplit(urllib.parse.urljoin(self.origin + '/', assets[0])).path
        require(not urllib.parse.urlsplit(asset).netloc and '\n' not in asset and '\r' not in asset, '静态资源路径无效')
        self.request(asset)
        self.request(asset, authenticated=False, expected=401)
        self.report['checks']['real_static_asset_authentication'] = True
        self.report['static_asset'] = asset

        self.report['current_check'] = '发布身份与精确 Origin'
        raw, _ = self.request('/api/health', origin=self.origin)
        health = json.loads(raw)
        self.report['health'] = health
        require(health.get('status') == 'ok', 'health.status 不是 ok')
        release = health.get('release') or {}
        require(release.get('release_id') == self.args.expected_release_id, 'health.release.release_id 与指定发布号不一致')
        require(release.get('source_sha256') == self.args.expected_source_sha256, 'health.release.source_sha256 与指定源码摘要不一致')
        self.request('/api/health', origin=self.origin443, expected=403)
        self.request('/api/health', origin=self.origin443 + ':443', expected=403)
        self.report['checks']['release_identity_and_exact_origin'] = True

        self.report['current_check'] = '维护接口外网拒绝'
        for path in ('/api/maintenance', '/api/maintenance/status'):
            self.request(path, origin=self.origin, expected=403)
        self.report['checks']['external_maintenance_denied'] = True

        self.report['current_check'] = 'SOP 注册与版本读取'
        raw, _ = self.request('/api/reception/sops', origin=self.origin)
        registry = json.loads(raw)
        self.report['sop_registry'] = registry
        require(isinstance(registry.get('registry'), list) and bool(registry['registry']), 'SOP registry 为空或格式错误')
        require(all(row.get('sop_id') and row.get('sop_version') for row in registry['registry']), 'SOP 注册项缺少 sop_id 或 sop_version')
        require(bool(registry.get('preparation_version')), 'SOP 注册缺少 preparation_version')
        self.report['checks']['sop_registration_versions'] = True

        self.report['current_check'] = 'SSE 立即首帧与 30 秒增量心跳'
        self.sse()
        self.report['checks']['sse_real_incremental_heartbeats'] = True
        if self.args.check_private_port:
            self.report['current_check'] = '8098 外网不可达'
            self.private_port(self.args.check_private_port)
            self.report['checks']['runtime_port_externally_unreachable'] = True
        else:
            self.report['not_verified'].append('8098 外网 TCP 不可达：未指定 --check-private-port')
        self.report.pop('current_check', None)
        self.report['passed'] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='https://ai-dev.xcjk.com:8090')
    parser.add_argument('--auth-file', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path, help='New JSON file; existing file is never overwritten')
    parser.add_argument('--expected-release-id', required=True)
    parser.add_argument('--expected-source-sha256', required=True)
    parser.add_argument('--check-private-port', metavar='IP:8098')
    args = parser.parse_args()
    report = dict(started_at=utc(), passed=False, checks={}, requests=[],
                  scope='single-threaded verified HTTPS GET and optional TCP connection only; no model or business writes',
                  not_verified=['完整客户消息与分析保存链', '浏览器气泡、刷新、断网及跨标签接管',
                                '容器私网映射、镜像与进程实际身份', '服务重启与中断任务恢复',
                                '原 443 业务、MinIO、Redis、RDS 保留状态', '并发资源峰值及容量'])
    # Reserve a new output before doing anything on the network. This file is written once.
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        parser.error('--output 已存在；首失败证据不会覆盖，请使用新文件名')
    started = time.monotonic()
    try:
        require(re.fullmatch(r'[a-fA-F0-9]{64}', args.expected_source_sha256), 'expected-source-sha256 必须为 64 位十六进制摘要')
        parsed = urllib.parse.urlsplit(args.base)
        report['base'] = 'https://' + (parsed.hostname or 'INVALID') + ':8090'
        EnvironmentProbe(args, report).run()
    except Exception as error:
        # Do not echo exception strings from libraries or input files, which may contain credentials.
        report['first_failure'] = dict(at=utc(), check=report.get('current_check', '初始化'),
                                        type=type(error).__name__,
                                        message=str(error) if isinstance(error, CheckFailure)
                                        else 'TLS 校验失败' if isinstance(error, ssl.SSLCertVerificationError)
                                        else '读取、网络或响应解析失败；未自动重试',
                                        automatic_retry=False)
        report['not_verified'].append('首失败之后的检查未执行；checks 中仅列已通过项目')
    finally:
        report['finished_at'] = utc()
        report['elapsed_seconds'] = round(time.monotonic()-started, 3)
        with os.fdopen(descriptor, 'w') as output:
            json.dump(report, output, ensure_ascii=False, indent=2)
            output.write('\n')
    print(json.dumps(dict(passed=report['passed'], output=str(args.output),
                          first_failure=report.get('first_failure')), ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

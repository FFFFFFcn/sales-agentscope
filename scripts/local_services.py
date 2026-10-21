#!/usr/bin/env python3
"""Manage this project's Java API, Python reception runtime and Vite frontend."""
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / '.tools/local-services.json'


def ready(url):
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status == 200
    except Exception:
        return False


def occupied(port):
    with socket.socket() as client:
        return client.connect_ex(('127.0.0.1', port)) == 0


def owned(pid):
    result = subprocess.run(['lsof', '-a', '-p', str(pid), '-d', 'cwd', '-Fn'], capture_output=True, text=True)
    return ('n' + str(ROOT) + '\n') in result.stdout or ('n' + str(ROOT / 'frontend') + '\n') in result.stdout


def stop(record):
    for service in record.values():
        pid = service['pid']
        if owned(pid):
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    deadline = time.monotonic() + 8
    while any(owned(service['pid']) for service in record.values()) and time.monotonic() < deadline:
        time.sleep(0.2)
    if any(owned(service['pid']) for service in record.values()):
        raise RuntimeError('当前项目的进程尚未退出，请查看本地服务日志。')


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else 'start'
    record = json.loads(STATE.read_text()) if STATE.exists() else {}
    if command == 'stop':
        stop(record)
        STATE.unlink(missing_ok=True)
        print('已停止当前 Harness 项目的本地服务。')
        return
    if command == 'status':
        for name, port in [('backend', 8098), ('frontend', 5178)]:
            service = record.get(name)
            print(name + ': ' + ('运行中' if service and owned(service['pid']) and occupied(port) else '未运行'))
        return
    if command != 'start':
        raise SystemExit('用法：local_services.py start|stop|status')
    if ready('http://127.0.0.1:8098/api/health') and ready('http://127.0.0.1:5178/') and all(name in record and owned(record[name]['pid']) for name in ('backend', 'frontend')):
        print('服务已运行：http://127.0.0.1:5178/')
        return
    if occupied(8098) or occupied(5178):
        raise SystemExit('端口 8098 或 5178 已被占用；请核对服务归属后处理。')
    if not (ROOT / '.secrets/deepseek-api-key').is_file() and not os.environ.get('DEEPSEEK_API_KEY'):
        raise SystemExit('请先配置 DEEPSEEK_API_KEY 或 .secrets/deepseek-api-key。')
    vite = ROOT / 'frontend/node_modules/vite/bin/vite.js'
    if not vite.is_file():
        raise SystemExit('请先执行 npm ci --prefix frontend。')
    python = ROOT / '.tools/sop-venv/bin/python'
    if not python.is_file():
        raise SystemExit('请先执行 python3 -m venv .tools/sop-venv，再执行 .tools/sop-venv/bin/pip install -r scripts/requirements-sop.txt。')
    probe = subprocess.run([str(python), str(ROOT / 'scripts/reception_agent.py')],
                           input='{"action":"inspect"}', capture_output=True, text=True, timeout=30)
    if probe.returncode != 0:
        raise SystemExit('Python 接待运行环境检查失败，请核对 scripts/requirements-sop.txt。')
    specs = {
        'backend': ([str(ROOT / 'run.sh'), '-Dapp.mainClass=local.sales.HarnessServer'], ROOT, 'http://127.0.0.1:8098/api/health'),
        'frontend': ([shutil.which('node') or 'node', str(vite), '--host', '0.0.0.0', '--port', '5178', '--strictPort'], ROOT / 'frontend', 'http://127.0.0.1:5178/'),
    }
    started = {}
    try:
        for name, (args, cwd, url) in specs.items():
            log = ROOT / '.tools' / (name + '.log')
            with log.open('ab') as output:
                process = subprocess.Popen(args, cwd=cwd, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
            started[name] = {'pid': process.pid, 'log': str(log), 'url': url}
            deadline = time.monotonic() + 45
            while not ready(url):
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(name + ' 启动失败，请查看 ' + str(log))
                time.sleep(0.3)
        STATE.write_text(json.dumps(started, indent=2) + '\n')
    except Exception:
        stop(started)
        raise
    print('聊天页面：http://127.0.0.1:5178/')
    print('Harness 接口：http://127.0.0.1:8098/api/health')


if __name__ == '__main__':
    main()

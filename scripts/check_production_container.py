#!/usr/bin/env python3
"""Run isolated production-image checks. Never connects the probe network to business services."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import tempfile
import time
import traceback
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]

class CommandFailure(RuntimeError):
    def __init__(self, executable, result):
        super().__init__('Command failed: ' + executable + ' (exit ' + str(result.returncode) + ')')
        self.stdout = result.stdout
        self.stderr = result.stderr

def run(argv, *, env=None, stdin=None, timeout=90, check=True):
    result = subprocess.run(argv, input=stdin, text=True, capture_output=True, env=env, timeout=timeout)
    if check and result.returncode:
        # Commands can carry synthetic credentials; do not echo their arguments or environment.
        raise CommandFailure(argv[0], result)
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-image', required=True)
    parser.add_argument('--web-image', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('--output must be a new file')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = {'scope': 'isolated Docker images; synthetic state and credentials; no model or business calls',
              'checks': {}, 'not_covered': ['business/model availability and full conversation acceptance',
                                           'cross-tab browser takeover and browser network recovery',
                                           'production certificate and real server resource state',
                                           '1/3/5 customer load capacity']}
    name = 'sales-probe-' + secrets.token_hex(6)
    probe_name = name + '-lease'
    temporary = Path(tempfile.mkdtemp(prefix=name + '-')).resolve()
    temporary.chmod(0o755)
    state = temporary / 'state'
    state.mkdir(mode=0o777)
    state.chmod(0o777)
    env = os.environ.copy()
    # Explicitly replace every interpolation variable; never use real state, TLS or secret paths.
    token = secrets.token_hex(24)
    files = {'business_auth': json.dumps({'base_url': 'https://unreachable.invalid', 'account_name': 'synthetic',
               'password': 'synthetic', 'expected_user_id': 'synthetic', 'expected_enterprise_id': 'synthetic'}),
             'deepseek_api_key': 'synthetic-no-network-key', 'maintenance_token': token}
    for filename, content in files.items():
        path = temporary / filename
        path.write_text(content + '\n')
        path.chmod(0o644)  # Synthetic only; runtime UID must read Compose file-backed secrets.
    compose = None
    started = False
    context = ssl._create_unverified_context()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
    # Scrub inherited sensitive environment values as a defense against tool diagnostics.
    redactions = [token, files['deepseek_api_key'], 'synthetic']
    redactions.extend(value for key,value in env.items() if value and
                      any(word in key.upper() for word in ('TOKEN','PASSWORD','SECRET','API_KEY','CREDENTIAL')))
    def redact(value):
        text = str(value)
        for secret in sorted(set(redactions),key=len,reverse=True):
            text = text.replace(secret,'[REDACTED]')
        return text
    try:
        run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1', '-subj', '/CN=ai-dev.xcjk.com',
             '-addext', 'subjectAltName=DNS:ai-dev.xcjk.com', '-keyout', str(temporary/'key.pem'),
             '-out', str(temporary/'cert.pem')])
        env.update({'SALES_RUNTIME_IMAGE': args.runtime_image, 'SALES_WEB_IMAGE': args.web_image,
                    'SALES_STATE_DIR': str(state), 'SALES_BUSINESS_AUTH_FILE': str(temporary/'business_auth'),
                    'SALES_DEEPSEEK_KEY_FILE': str(temporary/'deepseek_api_key'),
                    'SALES_MAINTENANCE_TOKEN_FILE': str(temporary/'maintenance_token'),
                    'SALES_TLS_CERT': str(temporary/'cert.pem'),
                    'SALES_TLS_KEY': str(temporary/'key.pem')})
        rendered = run(['docker', 'compose', '-f', str(ROOT/'deploy/compose.yaml'), 'config', '--format', 'json'], env=env).stdout
        config = json.loads(rendered)
        runtime, web = config['services']['runtime'], config['services']['web']
        nginx_mounts = [volume for volume in web.get('volumes', [])
                        if volume.get('target') == '/etc/nginx/conf.d/default.conf']
        assert len(nginx_mounts) == 1, 'Expected one formal Nginx configuration mount'
        nginx_mount = nginx_mounts[0]
        nginx_source = (ROOT/'deploy/nginx.conf').resolve()
        assert nginx_mount['type'] == 'bind' and nginx_mount.get('read_only') is True
        assert Path(nginx_mount['source']).resolve() == nginx_source, 'Unexpected Nginx configuration source'
        nginx_probe = temporary/'nginx.conf'
        shutil.copyfile(nginx_source, nginx_probe)
        nginx_mount['source'] = str(nginx_probe)
        report['nginx_config_sha256'] = hashlib.sha256(nginx_probe.read_bytes()).hexdigest()
        assert set(config['services']) == {'runtime', 'web'}
        assert not runtime.get('ports')
        ports = web['ports']
        assert len(ports)==1 and int(ports[0]['target'])==443 and int(ports[0]['published'])==8090
        for service in (runtime,web):
            assert service['platform']=='linux/amd64' and service.get('init') is True
            assert service.get('restart')=='unless-stopped'
        assert runtime['user']=='10001:10001' and runtime['working_dir']=='/app'
        assert len(runtime.get('tmpfs',[]))==1 and runtime['tmpfs'][0].startswith('/tmp:'), 'Invalid tmpfs options'
        assert runtime.get('deploy',{}).get('replicas')==1
        assert runtime.get('mem_limit') in (3221225472, '3221225472', '3g')
        assert web.get('mem_limit') in (268435456, '268435456', '256m')
        assert runtime.get('stop_grace_period') in ('5m30s','330s')
        assert runtime['environment']['SALES_ALLOWED_ORIGINS']=='https://ai-dev.xcjk.com:8090'
        assert runtime['environment']['SALES_ENV']=='production'
        assert runtime['environment']['SALES_EDGE_AUTH_REQUIRED']=='true'
        assert config['networks'] and all(not network.get('internal') for network in config['networks'].values())
        assert all(network.get('driver')=='bridge' for network in config['networks'].values())
        for service in (runtime,web):
            assert not service.get('privileged') and not service.get('pid') and not service.get('ipc')
            for volume in service.get('volumes',[]):
                assert volume['type']=='bind' and Path(volume['source']).resolve().is_relative_to(temporary)
        assert all(Path(secret['file']).resolve().is_relative_to(temporary) for secret in config['secrets'].values())
        report['checks']['formal_compose_contract'] = True
        report['formal_config_sha256'] = hashlib.sha256(rendered.encode()).hexdigest()
        report['config_digest_note'] = 'Rendered config uses temporary synthetic state, TLS and secret paths; the formal Nginx file is copied into the isolated probe before mounting. This digest identifies this run only.'
        for label,image in [('runtime',args.runtime_image),('web',args.web_image)]:
            inspected=json.loads(run(['docker','image','inspect',image]).stdout)[0]
            assert inspected['Architecture']=='amd64' and inspected['Os']=='linux'
            report[label+'_image']={'reference':image,'id':inspected['Id'], 'repo_digests':inspected.get('RepoDigests',[]),
                                  'architecture':inspected['Architecture'],'os':inspected['Os']}
        config['name']=name
        for network_key, network in config['networks'].items():
            network['name']=name+'_'+network_key
            network['internal']=True
            network.pop('external',None)
        # Docker Desktop does not publish host ports for an internal-only endpoint.
        # Only Nginx gets this second bridge; runtime remains unable to reach external APIs.
        config['networks']['probe_edge']={'name':name+'_edge','driver':'bridge'}
        web['networks']['probe_edge']=None
        report['probe_network']='Runtime internal-only; web additionally attached to an isolated-project edge bridge for localhost TLS checks.'
        for service in config['services'].values():
            assert not service.get('network_mode') and not service.get('container_name')
            service['restart']='no'
        web['ports']=[{'target':443,'published':'0','host_ip':'127.0.0.1','protocol':'tcp'}]
        # TLS key is read by the root Nginx master only.
        (temporary/'key.pem').chmod(0o600)
        config_path=temporary/'compose.json'
        config_path.write_text(json.dumps(config))
        compose=['docker','compose','-p',name,'-f',str(config_path)]
        started=True
        run(compose+['up','-d','--pull','never','--wait','--wait-timeout','180'],env=env,timeout=210)
        address=run(compose+['port','web','443'],env=env).stdout.strip()
        assert address.startswith('127.0.0.1:')
        port=int(address.rsplit(':',1)[1])
        url='https://127.0.0.1:'+str(port)
        def request(path, *, origin=None):
            headers={}
            if origin: headers['Origin']=origin
            req=urllib.request.Request(url+path,headers=headers)
            try:
                with opener.open(req,timeout=15) as response:
                    return response.status,response.read()
            except urllib.error.HTTPError as error:
                return error.code,error.read()
        for path in ('/','/api/health'):
            assert request(path)[0]==200, 'Direct entry unavailable: '+path
        doctor_path='/doctors/cao-yi-introduction.jpeg'
        image_status,image_body=request(doctor_path)
        assert image_status==200 and hashlib.sha256(image_body).digest()==hashlib.sha256(
            (ROOT/'frontend/public'/doctor_path.lstrip('/')).read_bytes()).digest(), 'Doctor introduction asset differs from source'
        report['checks']['direct_entry_and_doctor_asset']=True
        status, body=request('/api/health')
        assert status==200
        health=json.loads(body)
        metadata=json.loads(run(compose+['exec','-T','runtime','python','-c',
                                     "import pathlib; print(pathlib.Path('/app/release.json').read_text())"],env=env).stdout)
        assert health['release']['release_id']==metadata['release_id']
        assert health['release']['source_sha256']==metadata['source_sha256']
        report['release']={k:metadata[k] for k in ('release_id','source_sha256')}
        report['versions']={k:health.get(k) for k in ('version','python_agentscope_version','reception_version','reception_preparation_version')}
        for label,command in [('java',['java','-version']),('python',['python','--version'])]:
            result=run(compose+['exec','-T','runtime']+command,env=env)
            report['versions'][label]=(result.stdout+result.stderr).strip()
        installed=run(compose+['exec','-T','runtime','python','-c',
            "import importlib.metadata; print(importlib.metadata.version('agentscope'))"],env=env).stdout.strip()
        assert installed=='2.0.9'
        report['versions']['installed_python_agentscope']=installed
        report['checks']['health_release_identity']=True
        assert request('/api/health',origin='https://ai-dev.xcjk.com:8090')[0]==200
        assert request('/api/health',origin='https://ai-dev.xcjk.com')[0]==403
        assert request('/api/activity/events',origin='https://ai-dev.xcjk.com')[0]==403
        assert request('/api/maintenance')[0]==403
        assert request('/api/maintenance/status')[0]==403
        report['checks']['origin_and_external_maintenance']=True
        connection=http.client.HTTPSConnection('127.0.0.1',port,context=context,timeout=40)
        try:
            connection.request('GET','/api/activity/events',headers={'Origin':'https://ai-dev.xcjk.com:8090'})
            response=connection.getresponse()
            assert response.status==200
            def frame():
                lines=[]
                while True:
                    line=response.readline()
                    if not line: raise AssertionError('SSE closed before complete frame')
                    lines.append(line.decode())
                    if line in (b'\n',b'\r\n'): return ''.join(lines)
            first_start=time.monotonic()
            first=frame()
            first_elapsed=time.monotonic()-first_start
            next_start=time.monotonic()
            following=frame()
            next_elapsed=time.monotonic()-next_start
            assert first.strip()==': connected' and following.strip()==': keepalive' and first_elapsed<5 and 27<=next_elapsed<=35
            report['checks']['sse_incremental_heartbeat']=True
            report['sse_seconds']={'first_frame':round(first_elapsed,3),'next_frame':round(next_elapsed,3)}
        finally:
            connection.close()
        def maintenance(enabled=None):
            payload='None' if enabled is None else repr({'enabled':enabled})
            code=("import json,os,pathlib,urllib.request; "
                  "t=pathlib.Path(os.environ['SALES_MAINTENANCE_TOKEN_FILE']).read_text().strip(); "
                  'p='+payload+'; '
                  "r=urllib.request.Request('http://127.0.0.1:8098/api/maintenance',data=None if p is None else json.dumps(p).encode(),"
                  "headers={'Authorization':'Bearer '+t,'Content-Type':'application/json'}); "
                  "print(urllib.request.urlopen(r,timeout=10).read().decode())")
            return json.loads(run(compose+['exec','-T','runtime','python','-c',code],env=env).stdout)
        state_result=maintenance(True)
        assert state_result['enabled'] and state_result['drained']
        assert request('/api/reception/sops')[0]==503
        def persistent_digest():
            code=("import pathlib,hashlib,json; p=pathlib.Path('/app/.agentscope'); "
                  "print(json.dumps({x.relative_to(p).as_posix():hashlib.sha256(x.read_bytes()).hexdigest() for x in p.rglob('*') if x.is_file()},sort_keys=True))")
            return json.loads(run(compose+['exec','-T','runtime','python','-c',code],env=env).stdout)
        before=persistent_digest()
        lease=run(compose+['run','--rm','--pull','never','--no-deps','-T','--name',probe_name,'runtime'],env=env,timeout=35,check=False)
        assert lease.returncode!=0 and 'owns this state directory' in (lease.stdout+lease.stderr).lower(), 'Second instance did not fail on lease'
        assert persistent_digest()==before, 'Second instance changed persistent state'
        report['checks']['single_instance_state_unchanged']=True
        run(compose+['restart','runtime'],env=env,timeout=90)
        deadline=time.monotonic()+90
        while True:
            try:
                if request('/api/health')[0]==200: break
            except (OSError,urllib.error.URLError): pass
            if time.monotonic()>deadline: raise RuntimeError('Restart health timeout')
            time.sleep(1)
        state_result=maintenance()
        assert state_result['enabled'] and state_result['drained']
        assert request('/api/reception/sops')[0]==503
        maintenance(False)
        assert request('/api/health')[0]==200 and request('/api/reception/sops')[0]==200
        report['checks']['maintenance_drain_restart_restore']=True
        report['success']=True
    except Exception as error:
        report['success']=False
        # Never persist command stderr, environment, credential values or private files.
        report['failure']={'type':type(error).__name__,'message':redact(error)[:300]}
        report['failure']['locations']=[{'file':Path(frame.filename).name,'line':frame.lineno,'function':frame.name}
                                        for frame in traceback.extract_tb(error.__traceback__)[-4:]]
        if isinstance(error, CommandFailure):
            report['failure']['command_stdout'] = redact(error.stdout)[-12000:]
            report['failure']['command_stderr'] = redact(error.stderr)[-12000:]
        elif isinstance(error, subprocess.TimeoutExpired):
            report['failure']['command_stdout'] = redact(error.stdout or '')[-12000:]
            report['failure']['command_stderr'] = redact(error.stderr or '')[-12000:]
        if compose is not None and started:
            try:
                diagnostics=run(compose+['logs','--no-color','--tail','80'],env=env,timeout=20,check=False)
                report['container_diagnostics'] = {
                    'stdout':redact(diagnostics.stdout)[-24000:],
                    'stderr':redact(diagnostics.stderr)[-12000:],
                    'exit_code':diagnostics.returncode}
            except (OSError,subprocess.TimeoutExpired) as diagnostic_error:
                report['container_diagnostics'] = {'collection_error':redact(diagnostic_error)[:300]}
    finally:
        cleanup_errors=[]
        def cleanup_command(argv, timeout=90):
            try:
                return run(argv,env=env,check=False,timeout=timeout).returncode==0
            except (OSError,subprocess.TimeoutExpired):
                return False
        if compose is not None and started:
            cleanup_command(['docker','rm','-f',probe_name])
            if not cleanup_command(compose+['stop','-t','20']):
                cleanup_errors.append('isolated service stop failed')
            # Files may belong to UID 10001 on Linux. Remove only synthetic state children, before unmount.
            cleanup_code="import pathlib,shutil; p=pathlib.Path('/app/.agentscope'); [(shutil.rmtree(x) if x.is_dir() and not x.is_symlink() else x.unlink()) for x in p.iterdir()]"
            if any(state.iterdir()) and not cleanup_command(compose+['run','--rm','--pull','never','--no-deps','-T','--user','0:0','--entrypoint','python','runtime','-c',cleanup_code]):
                cleanup_errors.append('synthetic state cleanup failed')
            if not cleanup_command(compose+['down','--remove-orphans','--volumes']):
                cleanup_errors.append('isolated Compose down failed')
        try: shutil.rmtree(temporary)
        except OSError: cleanup_errors.append('temporary directory cleanup failed: '+str(temporary))
        report['cleanup_errors']=cleanup_errors
        if cleanup_errors: report['success']=False
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps({'success':report.get('success',False),'report':str(args.output.resolve()),'checks':report['checks']},ensure_ascii=False))
    return 0 if report.get('success') else 1

if __name__=='__main__':
    raise SystemExit(main())

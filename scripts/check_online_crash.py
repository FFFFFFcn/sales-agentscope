#!/usr/bin/env python3
"""Authorized isolated interruption check. Never replays the original request."""
import argparse,json,time,uuid,subprocess,shlex
from pathlib import Path
from types import SimpleNamespace
from check_online_acceptance import Probe,require,utc

def main():
 p=argparse.ArgumentParser();p.add_argument('--auth-file',type=Path,required=True);p.add_argument('--material',type=Path,required=True);p.add_argument('--control-path',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 a.base='https://ai-dev.xcjk.com:8090';a.http_timeout=90
 probe=Probe(a);ctl=a.control_path.read_text().strip();report={'started_at':utc(),'passed':False,'automatic_retry':False}
 def ssh(args,source=None):
  r=subprocess.run(['ssh','-F','/dev/null','-S',ctl,'-o','BatchMode=yes','root@120.77.26.142',shlex.join(args)],input=source,text=True,capture_output=True,timeout=120)
  require(r.returncode==0,'remote_command_failed_'+args[0]);return r.stdout
 def maintenance(enabled):
  source="import json,urllib.request;from pathlib import Path;t=Path('/run/secrets/maintenance_token').read_text().strip();r=urllib.request.Request('http://127.0.0.1:8098/api/maintenance',data=json.dumps({'enabled':%s}).encode(),headers={'Authorization':'Bearer '+t,'Content-Type':'application/json'},method='POST');print(urllib.request.urlopen(r,timeout=10).read().decode())" % enabled
  return json.loads(ssh(['docker','exec','-i','sales-agentscope-runtime-1','python','-'],source))
 try:
  m=json.loads(a.material.read_text());batch='online-crash-'+time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]
  body={'request_id':batch+'-create','username':batch,'nickname':batch,'scenario':'new','user_source':m['source'],'repurchase_target_id':m['target_id'],'product_id':m['product_id']}
  c=probe.call('POST','/business/demo-customers',body,'create-request.json');require(c.get('created') is True,'new_customer_required');cid=str(c['customer_id']);conv=c['conversation_id'];report.update(customer_id=cid,conversation_id=conv)
  welcome={'conversation_id':conv,'client_message_id':batch+'-welcome','text':m['welcome_text']};w=probe.call('POST',f'/business/customers/{cid}/welcome',welcome,'welcome-request.json');probe.receipt(w,conv,'visible')
  before=json.loads(ssh(['docker','inspect','sales-agentscope-runtime-1']))[0];report['restart_count_before']=before['RestartCount']
  request=batch+'-original';message={'conversation_id':conv,'client_message_id':request,'text':m['opening']};r=probe.call('POST',f'/business/customers/{cid}/customer-messages',message,'message-request.json');probe.receipt(r,conv,'received');report.update(request_id=request,customer_receipt=r)
  deadline=time.monotonic()+180
  while True:
   status=probe.call('GET',f'/business/customers/{cid}/analysis/status');probe.save('before-kill-status.json',status);reply=status.get('reply')or{}
   require(reply.get('request_id')==request,'original_request_binding_changed')
   require(reply.get('phase') not in ['review','visible','cancelled','superseded'],'no_running_request_to_interrupt')
   if reply.get('phase')=='processing':break
   require(time.monotonic()<deadline,'processing_wait_expired');time.sleep(1)
  report['maintenance_before_kill']=maintenance('True');probe.save('progress.json',report)
  current=json.loads(ssh(['docker','inspect','sales-agentscope-runtime-1']))[0]
  require(current['State']['Pid']==before['State']['Pid'] and current['State']['Running'], 'runtime_identity_changed_before_crash')
  report['crash_method']='host_SIGKILL_of_verified_runtime_init_pid'
  ssh(['kill','-KILL',str(current['State']['Pid'])]);report['kill_at']=utc();probe.save('progress.json',report)
  deadline=time.monotonic()+180
  while True:
   r2=subprocess.run(['ssh','-F','/dev/null','-S',ctl,'-o','BatchMode=yes','root@120.77.26.142',"docker exec sales-agentscope-runtime-1 python -c \"import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8098/api/health',timeout=3).read().decode())\""],text=True,capture_output=True,timeout=20)
   if r2.returncode==0:report['health_after_restart']=json.loads(r2.stdout);break
   require(time.monotonic()<deadline,'automatic_restart_not_healthy');time.sleep(2)
  after=json.loads(ssh(['docker','inspect','sales-agentscope-runtime-1']))[0];report['restart_count_after']=after['RestartCount'];require(after['RestartCount']>before['RestartCount'],'restart_policy_not_exercised')
  report['maintenance_after_restart']=maintenance('True');require(report['maintenance_after_restart']['enabled'] and report['maintenance_after_restart']['drained'],'restart_not_drained_in_maintenance')
  report['maintenance_reopened']=maintenance('False')
  s1=probe.call('GET',f'/business/customers/{cid}/analysis/status');h1=probe.call('GET',f'/business/customers/{cid}/messages?limit=50');e1=probe.call('GET',f'/business/customers/{cid}/events?request_id={request}&limit=500')
  probe.save('after-restart-status.json',s1);probe.save('after-restart-messages.json',h1);probe.save('after-restart-events.json',e1)
  reply=s1.get('reply')or{};require(reply.get('request_id')==request and reply.get('phase')=='review' and reply.get('reason_code')=='server_interrupted','interrupted_request_not_preserved_for_review')
  probe.history_receipt(h1,r,m['opening'],'customer');require(len([x for x in h1.get('items',[]) if x.get('role')=='ai'])==1,'interrupted_request_auto_sent_reply')
  time.sleep(20)
  s2=probe.call('GET',f'/business/customers/{cid}/analysis/status');h2=probe.call('GET',f'/business/customers/{cid}/messages?limit=50');e2=probe.call('GET',f'/business/customers/{cid}/events?request_id={request}&limit=500')
  probe.save('settled-status.json',s2);probe.save('settled-messages.json',h2);probe.save('settled-events.json',e2)
  require(s2.get('reply',{}).get('phase')=='review' and s2.get('reply',{}).get('request_id')==request and h1==h2 and e1==e2,'unexpected_replay_or_message_after_restart')
  report.update(passed=True,interrupted_original_preserved=True,no_automatic_replay_or_duplicate=True)
 except Exception as error:
  report['first_failure']={'at':utc(),'type':type(error).__name__,'code':str(error)}
 finally:
  report['completed_at']=utc();probe.save('result.json',report);print(json.dumps({'passed':report['passed'],'output':str(probe.output)}))
 return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())

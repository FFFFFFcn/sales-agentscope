#!/usr/bin/env node
/** Read-only diagnostic: new Chrome context, observe real EventSource and Web Locks across reload. */
import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import fs from 'node:fs/promises';
import path from 'node:path';
import {parseArgs} from 'node:util';
const {values:a}=parseArgs({options:{'customer-id':{type:'string'},output:{type:'string'},
  'auth-file':{type:'string',default:'.secrets/online-edge-auth.json'},
  base:{type:'string',default:'https://ai-dev.xcjk.com:8090'}}});
const check=(x,m)=>{if(!x)throw new Error(m);};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const report={started_at:new Date().toISOString(),checkpoints:[],requests:[],source_events:[],blocked_writes:[]};
let browser,context,out;
try{
  check(a.output&&/^\d+$/.test(a['customer-id']||''),'output/customer-id required');
  const base=new URL(a.base);check(base.protocol==='https:'&&base.port==='8090'&&!base.username&&!base.password,'HTTPS 8090 required');
  const stat=await fs.lstat(a['auth-file']);check(stat.isFile()&&(stat.mode&0o077)===0,'auth permissions');
  const auth=JSON.parse(await fs.readFile(a['auth-file'],'utf8'));
  const dest=path.resolve(a.output);await fs.mkdir(dest,{mode:0o700});out=dest;
  browser=await chromium.launch({headless:true,channel:'chrome'});
  context=await browser.newContext({httpCredentials:{...auth,origin:base.origin},ignoreHTTPSErrors:false,serviceWorkers:'block'});
  await context.route('**/*',route=>{
    const r=route.request(),u=new URL(r.url());
    if(!['GET','HEAD'].includes(r.method())){report.blocked_writes.push({method:r.method(),path:u.pathname});return route.abort('blockedbyclient');}
    if(u.origin!==base.origin&&!['data:','blob:'].includes(u.protocol))return route.abort('blockedbyclient');
    return route.continue();
  });
  await context.exposeBinding('__sseDiagnosticEvent',({page},value)=>{report.source_events.push({...value,tab:page===page1?'one':'two'});});
  await context.addInitScript(()=>{
    const Native=window.EventSource,instances=[],documentId=crypto.randomUUID();
    const emit=x=>window.__sseDiagnosticEvent({...x,document_id:documentId,at:new Date().toISOString()}).catch(()=>{});
    window.EventSource=new Proxy(Native,{construct(Target,args){
      const source=Reflect.construct(Target,args),id=instances.length+1;
      instances.push({id,source,url:String(args[0])});emit({event:'constructed',source_id:id});
      source.addEventListener('open',()=>emit({event:'open',source_id:id,ready_state:source.readyState}));
      source.addEventListener('error',()=>emit({event:'error',source_id:id,ready_state:source.readyState}));
      const close=source.close;source.close=function(){emit({event:'close_called',source_id:id});return close.call(source);};
      return source;
    }});
    window.__readSseDiagnostic=()=>({document_id:documentId,instances:instances.map(x=>({id:x.id,url:x.url,ready_state:x.source.readyState}))});
  });
  const page1=await context.newPage();const pageRequests=new Map();
  async function watch(page,tab){
    const cdp=await context.newCDPSession(page);await cdp.send('Network.enable');await cdp.send('Page.enable');
    const rows=new Map();pageRequests.set(page,{cdp,rows});
    cdp.on('Network.requestWillBeSent',e=>{
      if(new URL(e.request.url).pathname!=='/api/activity/events')return;
      const row={tab,request_id:e.requestId,loader_id:e.loaderId,frame_id:e.frameId,started_at:new Date().toISOString(),events:[],active_counter:true};
      rows.set(e.requestId,row);report.requests.push(row);
    });
    cdp.on('Network.responseReceived',e=>{const r=rows.get(e.requestId);if(r)Object.assign(r,{status:e.response.status,response_at:new Date().toISOString()});});
    cdp.on('Network.dataReceived',e=>{const r=rows.get(e.requestId);if(r)r.events.push({event:'data',at:new Date().toISOString(),bytes:e.dataLength});});
    for(const event of ['Network.loadingFailed','Network.loadingFinished'])cdp.on(event,e=>{const r=rows.get(e.requestId);if(r){r.active_counter=false;r.events.push({event,at:new Date().toISOString(),error:e.errorText});}});
    page.on('close',()=>{for(const r of rows.values())r.closed_with_tab=true;});
  }
  async function checkpoint(page,name){
    const result=await page.evaluate(async()=>({url:location.href,sources:window.__readSseDiagnostic(),locks:await navigator.locks.query()}));
    const {cdp}=pageRequests.get(page);const tree=await cdp.send('Page.getFrameTree');
    result.name=name;result.at=new Date().toISOString();result.current_loader_id=tree.frameTree.frame.loaderId;
    result.raw_active_counter=report.requests.filter(r=>r.active_counter&&!r.closed_with_tab).map(r=>r.request_id);
    result.active_current_document=report.requests.filter(r=>r.active_counter&&!r.closed_with_tab&&r.loader_id===result.current_loader_id).map(r=>r.request_id);
    report.checkpoints.push(result);process.stdout.write(JSON.stringify({name,current_document_sources:result.sources.instances,
      held:result.locks.held.map(x=>x.name),pending:result.locks.pending.map(x=>x.name),raw_active:result.raw_active_counter,
      current_document_active:result.active_current_document})+'\n');
  }
  await watch(page1,'one');
  await page1.goto(base.origin+'/',{waitUntil:'domcontentloaded'});await sleep(2500);await checkpoint(page1,'home');
  const target=base.origin+'/#/chat?customer_id='+a['customer-id'];
  await page1.goto(target,{waitUntil:'domcontentloaded'});await sleep(2500);await checkpoint(page1,'chat_before_reload');
  await page1.reload({waitUntil:'domcontentloaded'});await sleep(2500);await checkpoint(page1,'after_reload_2_5s');
  await sleep(21000);await checkpoint(page1,'after_reload_23_5s');
  const page2=await context.newPage();await watch(page2,'two');
  await page2.goto(target,{waitUntil:'domcontentloaded'});await sleep(2500);
  await checkpoint(page1,'dual_tab_owner');await checkpoint(page2,'dual_tab_follower');
  await page1.close();await sleep(2500);await checkpoint(page2,'after_owner_closed');
  await sleep(31000);await checkpoint(page2,'takeover_heartbeat');
  report.readonly=report.blocked_writes.length===0;
  report.completed=true;
}catch(error){report.completed=false;report.first_failure={type:error.name,message:'read-only diagnostic failed; no writes or retries'};}
finally{
  if(context)await context.close().catch(()=>{});if(browser)await browser.close().catch(()=>{});
  report.finished_at=new Date().toISOString();if(out)await fs.writeFile(path.join(out,'result.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx',mode:0o600});
  process.stdout.write(JSON.stringify({completed:report.completed,output:out||null,blocked_writes:report.blocked_writes.length})+'\n');
}

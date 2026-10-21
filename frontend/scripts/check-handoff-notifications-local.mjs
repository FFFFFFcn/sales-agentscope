import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import path from 'node:path';

const origin=process.argv[2]||'http://127.0.0.1:5187';
assert.equal(new URL(origin).hostname,'127.0.0.1','This check only supports a loopback preview.');
const output=path.resolve('../outputs/handoff-notification-fix-20261018');
await mkdir(output,{recursive:true});
const identity={enterprise_id:'2',user_id:'4',connection_id:'isolated-browser-notification-check'};
const customers=Array.from({length:51},(_,index)=>({customer_id:String(index+1),display_name:`本地测试客户${index+1}`,
 reception_mode:'human',current_stage:'LV1',created_at:'2026-10-01T00:00:00Z'}));
const versions=new Map(customers.map(row=>[row.customer_id,2]));
function snapshot(id){
 const customer={...customers[Number(id)-1]};
 return {identity,customer,
  messages:{source_kind:'business_api',customer_id:id,conversation_id:`c${id}`,reception_mode:'human',
   control_version:versions.get(id),last_message_seq:1,items:[{message_id:`m${id}`,seq:1,role:'customer',content:`本地验证会话正文${id}`,message_type:1}],
   local_visible:[],has_more:false,next_before_seq:null},
  analysis:{customer_id:id,profile_id:`p${id}`,conversation_id:`c${id}`,analysis_revision:1,analyzed_through_seq:1,pending:null},
  panel:{source_kind:'business_api',sources:{},customer,profile:null,target:null,orders:[],product_usage:[],
   customer_usage_max:{used_days:null,product_id:null},dynamics:null,analysis_context:null}};
}
const event=(id='51',version=2)=>({kind:'human_handoff_confirmed',event_id:`isolated-${id}-${version}`,
 customer_id:id,conversation_id:`c${id}`,control_version:version,...identity,
 previous_reception_mode:'ai',reception_mode:'human',occurred_at:new Date().toISOString()});
const results=[],errors=[],writes=[],externalRequests=[];
const browser=await chromium.launch({headless:true,...(existsSync(chromium.executablePath())
 ?{executablePath:chromium.executablePath()}:{channel:'chrome'})});
async function context({mode='granted',realPermission=false,locks=true}={}){
 const value=await browser.newContext({viewport:{width:1440,height:1000}});
 await value.route('**/*',async route=>{
  const request=route.request(),url=new URL(request.url());
  if(url.origin!==origin){externalRequests.push(request.url());await route.abort();return;}
  if(!url.pathname.startsWith('/api/')){await route.continue();return;}
  if(request.method()!=='GET'){writes.push({url:request.url(),method:request.method()});await route.abort();return;}
  const apiPath=url.pathname.slice(4);let body={};
  if(apiPath==='/organization')body={source:'api',enterprise:{enterprise_id:'2',name:'本地验证企业'},employee:{...identity,name:'本地验证销售'},reason:null};
  else if(apiPath==='/business/identity')body=identity;
  else if(apiPath==='/business/customers'){
   const page=Number(url.searchParams.get('page')||1),size=Number(url.searchParams.get('page_size')||50);
   body={identity,customers:customers.slice((page-1)*size,page*size),total:customers.length};
  }else{
   const match=apiPath.match(/^\/business\/customers\/(\d+)\/(.+)$/);
   if(match){
    const [,id,operation]=match,full=snapshot(id);
    if(operation==='snapshot'||operation==='reception-state')body=full;
    else if(operation==='messages')body=full.messages;
    else if(operation==='directory-entry')body={identity,customer:full.customer};
    else if(operation==='analysis-preview')body={identity,preview:null,cache_status:'miss'};
    else if(operation==='analysis/status')body=full.analysis;
    else if(['panel','workbench-read'].includes(operation))body=full.panel;
   }
  }
  await route.fulfill({json:body});
 });
 await value.addInitScript(({mode,realPermission,locks})=>{
  window.__permissionRequests=0;window.__nativeNotifications=[];window.__activitySources=[];
  let isVisible=true;
  Object.defineProperty(document,'visibilityState',{get:()=>isVisible?'visible':'hidden'});
  Object.defineProperty(document,'hidden',{get:()=>!isVisible});
  window.__setVisible=visible=>{isVisible=visible;document.dispatchEvent(new Event('visibilitychange'));};
  if(!locks)Object.defineProperty(navigator,'locks',{value:undefined});
  class ActivitySource extends EventTarget{
   readyState=1;closed=false;
   constructor(){super();window.__activitySources.push(this);queueMicrotask(()=>this.dispatchEvent(new Event('open')));}
   close(){this.closed=true;this.readyState=2;}
  }
  window.EventSource=ActivitySource;
  window.__emitHandoff=data=>{
   for(const source of window.__activitySources)if(!source.closed)source.dispatchEvent(new MessageEvent('activity',{data:JSON.stringify(data)}));
  };
  if(realPermission){
   const request=Notification.requestPermission.bind(Notification);
   Object.defineProperty(Notification,'requestPermission',{value:(...args)=>{window.__permissionRequests++;return request(...args);}});
  }else{
   let permission=mode==='granted'?'default':mode;
   class NativeNotification extends EventTarget{
    static get permission(){return permission;}
    static async requestPermission(){window.__permissionRequests++;permission=mode;return permission;}
    constructor(title,options){super();this.title=title;this.options=options;this.closed=false;window.__nativeNotifications.push(this);}
    close(){this.closed=true;this.onclose?.();}
   }
   window.Notification=NativeNotification;
  }
 },{mode,realPermission,locks});
 return value;
}
async function page(context){
 const value=await context.newPage();value.on('pageerror',error=>errors.push(error.message));
 await value.goto(`${origin}/#/?customer_id=1`);await value.getByText('本地验证会话正文1',{exact:true}).waitFor();
 await value.waitForFunction(()=>window.__activitySources.some(source=>!source.closed)||navigator.locks);
 return value;
}
async function emit(pages,data){
 for(const view of pages)await view.evaluate(value=>window.__emitHandoff(value),data);
}
async function count(pages){return (await Promise.all(pages.map(view=>view.evaluate(()=>window.__nativeNotifications.length)))).reduce((a,b)=>a+b,0);}
async function poll(test,description){
 for(let attempt=0;attempt<100;attempt++){
  if(await test())return;
  await new Promise(resolve=>setTimeout(resolve,30));
 }
 throw new Error(description);
}
try{
 const nativeContext=await context(),nativePage=await page(nativeContext);
 assert.equal(await nativePage.evaluate(()=>window.__permissionRequests),1);
 assert.equal(await nativePage.getByRole('button',{name:'查看本地测试客户51的会话'}).count(),0);
 assert.equal(await count([nativePage]),0);
 await emit([nativePage],event());
 await poll(async()=>await count([nativePage])===1,'Off-page customer did not create the native notification.');
 await nativePage.evaluate(()=>window.__nativeNotifications[0].onclick(new Event('click',{cancelable:true})));
 await nativePage.getByText('本地验证会话正文51',{exact:true}).waitFor();
 assert.match(nativePage.url(),/customer_id=51/);
 await nativePage.getByRole('button',{name:'查看本地测试客户51的会话'}).waitFor();
 await emit([nativePage],event());
 await nativePage.evaluate(()=>window.__setVisible(false));versions.set('51',4);
 await emit([nativePage],event('51',4));await nativePage.evaluate(()=>window.__setVisible(true));
 await poll(async()=>await count([nativePage])===2,'A hidden workbench did not create the system notification.');
 versions.set('51',6);await emit([nativePage],event('51',6));
 await poll(async()=>await count([nativePage])===3,'A later new transition did not notify.');
 await nativePage.mouse.move(1425,995);
 await nativePage.screenshot({path:path.join(output,'workbench-after-notification-click.png'),animations:'disabled'});
 await nativePage.goto(`${origin}/#/chat?customer_id=51`);
 await nativePage.waitForFunction(()=>document.title.startsWith('客户对话'));
 await nativePage.getByText('本地验证会话正文51',{exact:true}).waitFor();
 assert.equal(await nativePage.evaluate(()=>window.__permissionRequests),1);
 assert.equal(await nativePage.evaluate(()=>window.__nativeNotifications.every(row=>row.closed)),true);
 await emit([nativePage],event('51',6));await nativePage.waitForTimeout(100);assert.equal(await count([nativePage]),3);
 results.push({check:'workbench auto permission, off-page customer native notification, click navigation, hidden system reminder with deferred in-page notice, every new version, customer route isolation',status:'passed',notification_api:'instrumented constructor; no OS banner claim'});
 await nativeContext.close();

 const deniedContext=await context({mode:'denied'}),deniedPage=await page(deniedContext);
 await deniedPage.getByRole('textbox',{name:'搜索微信名'}).fill('没有匹配客户');
 await emit([deniedPage],event('2',2));await deniedPage.getByRole('button',{name:'查看会话',exact:true}).waitFor();
 assert.equal(await count([deniedPage]),0);
 await deniedPage.waitForTimeout(400);
 const noticeBox=await deniedPage.getByRole('button',{name:'查看会话',exact:true}).boundingBox();
 assert.ok(noticeBox&&noticeBox.x>=0&&noticeBox.y>=0&&noticeBox.x+noticeBox.width<=1440&&noticeBox.y+noticeBox.height<=1000);
 await deniedPage.mouse.move(1425,995);
 await deniedPage.screenshot({path:path.join(output,'workbench-in-page-handoff-reminder.png'),animations:'disabled'});
 await deniedPage.getByRole('button',{name:'查看会话',exact:true}).click();
 await deniedPage.getByText('本地验证会话正文2',{exact:true}).waitFor();
 assert.equal(await deniedPage.getByRole('textbox',{name:'搜索微信名'}).inputValue(),'');
 results.push({check:'denied permission falls back to actionable reminder; click clears filters and opens customer',status:'passed'});
 await deniedContext.close();

 for(const locks of [true,false]){
  const sharedContext=await context({locks}),first=await page(sharedContext),second=await page(sharedContext);
  await first.waitForTimeout(150);await emit([first,second],event('3',2));
  await poll(async()=>await count([first,second])===1,'Cross-tab notification was missing or duplicated.');
  await first.waitForTimeout(100);assert.equal(await count([first,second]),1);
  await emit([first,second],event('3',2));await first.waitForTimeout(100);assert.equal(await count([first,second]),1);
  const third=await page(sharedContext);await emit([first,second,third],event('3',2));
  await third.waitForTimeout(100);assert.equal(await third.evaluate(()=>window.__nativeNotifications.length),0);
  const records=await third.evaluate(async()=>{
   const database=await new Promise(resolve=>{const request=indexedDB.open('sales-handoff-notifications-v1',1);request.onsuccess=()=>resolve(request.result);});
   const size=await new Promise(resolve=>{const request=database.transaction('events').objectStore('events').count();request.onsuccess=()=>resolve(request.result);});
   database.close();return size;
  });
  assert.equal(records,1);
  results.push({check:`cross-tab atomic deduplication and new-tab replay suppression; Web Locks ${locks?'enabled':'unavailable'}`,status:'passed',indexeddb_records:records});
  await sharedContext.close();
 }

 const realContext=await context({realPermission:true}),realPage=await page(realContext);
 await realPage.waitForTimeout(150);
 const permission=await realPage.evaluate(()=>({attempts:window.__permissionRequests,result:Notification.permission}));
 assert.equal(permission.attempts,1);
 results.push({check:'real Chromium requestPermission called on workbench open without a click',status:'passed',...permission,os_banner_verified:false});
 await realContext.close();
 assert.deepEqual(errors,[]);assert.deepEqual(writes,[]);assert.deepEqual(externalRequests,[]);
 const report={status:'passed',scope:'isolated local Vite page with fixture business responses; real Chromium; native notification instrumented except permission-policy check',results,page_errors:errors,business_writes:writes,external_requests:externalRequests,os_banner_verified:false};
 await writeFile(path.join(output,'browser-verification.json'),JSON.stringify(report,null,2)+'\n');
 console.log(JSON.stringify(report,null,2));
}catch(error){
 await writeFile(path.join(output,'browser-verification-failure.json'),JSON.stringify({error:String(error),results,page_errors:errors,business_writes:writes,external_requests:externalRequests},null,2)+'\n');
 throw error;
}finally{await browser.close();}

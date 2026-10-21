import {useEffect,useRef} from 'react';
import {App,Button} from 'antd';
import {api,APIError} from './api';
import {subscribeActivity} from './activity-events';
import type {BusinessIdentity} from './conversation-reads';
import {employeeScope} from './human-outbox';
import {claimHandoffNotification,requestHandoffNotificationPermission,
 type HumanHandoffEvent,type HandoffCustomer,type HandoffSnapshot} from './human-handoff-notifications';

export function useHumanHandoffNotifications({enabled,identity,onOpen,customerName}:{
 enabled:boolean;identity:BusinessIdentity|null;onOpen:(customer:HandoffCustomer)=>void;
 customerName?:(id:string)=>string|undefined;
}){
 const {notification,message}=App.useApp();
 const scope=identity?employeeScope(identity):'';
 const current=useRef({scope,identity,onOpen,customerName});current.current={scope,identity,onOpen,customerName};
 useEffect(()=>{if(enabled)void requestHandoffNotificationPermission();},[enabled]);
 useEffect(()=>{
  if(!enabled||!scope)return;
  let active=true;
  const received=new Set<string>(),queued=new Map<string,HumanHandoffEvent>();
  const nativeNotices=new Set<Notification>(),inPageKeys=new Set<string>();
  const waits=new Map<ReturnType<typeof setTimeout>,()=>void>();
  const sameScope=()=>active&&current.current.scope===scope;
  function trace(stage:string,event?:HumanHandoffEvent,detail:Record<string,unknown>={}){
   if(!sameScope())return;
   const record={stage,at:new Date().toISOString(),event_id:event?.event_id,customer_id:event?.customer_id,
    permission:typeof window.Notification==='function'?window.Notification.permission:'unsupported',
    visibility:document.visibilityState,...detail};
   document.body.setAttribute('data-handoff-notification',JSON.stringify(record));
   console.info('[handoff-notification]',record);
  }
  const wait=(milliseconds:number)=>new Promise<void>(resolve=>{
   const timer=setTimeout(()=>{waits.delete(timer);resolve();},milliseconds);waits.set(timer,resolve);
  });
  async function readCurrent(event:HumanHandoffEvent){
   for(let attempt=0;attempt<3&&sameScope();attempt++){
    try{
     const value=await api<HandoffSnapshot>(`/business/customers/${encodeURIComponent(event.customer_id)}/reception-state`);
     const page=value.messages;
     if(!sameScope()||!value.identity||employeeScope(value.identity)!==scope||
      value.customer?.customer_id!==event.customer_id||page?.source_kind!=='business_api'||
      page.customer_id!==event.customer_id||page.conversation_id!==event.conversation_id||
      !['ai','human'].includes(page.reception_mode)||!Number.isSafeInteger(page.control_version)||page.control_version<event.control_version)return null;
     return value.customer;
    }catch(error){
     if(!sameScope())return null;
     const retryable=!(error instanceof APIError)||[408,409,429,500,502,503,504].includes(error.status);
     trace(retryable&&attempt<2?'read_retry':'read_failed',event,{attempt:attempt+1,status:error instanceof APIError?error.status:null});
     if(!retryable||attempt===2)throw error;
     await wait(attempt===0?500:1500);
    }
   }
   return null;
  }
  async function open(event:HumanHandoffEvent){
   try{window.focus();}catch{}
   try{
    const fresh=await readCurrent(event);
    if(!sameScope())return;
    if(!fresh){message.warning('客户会话已变化，请刷新后查看');return;}
    const key=`human-handoff:${scope}:${event.event_id}`;
    notification.destroy(key);inPageKeys.delete(key);
    current.current.onOpen(fresh);trace('conversation_opened',event);
   }catch{if(sameScope())message.warning('暂时无法读取客户会话，请刷新后查看');}
  }
  function showInPage(event:HumanHandoffEvent){
   if(!sameScope())return;
   if(document.visibilityState!=='visible'){queued.set(event.event_id,event);trace('in_page_queued',event);return;}
   queued.delete(event.event_id);
   const key=`human-handoff:${scope}:${event.event_id}`;
   if(inPageKeys.has(key))return;
   const name=current.current.customerName?.(event.customer_id)||`客户 ${event.customer_id}`;
   inPageKeys.add(key);
   notification.warning({key,title:'有客户需要人工接待',description:`${name}已转人工`,duration:0,
    actions:<Button type="primary" size="small" onClick={()=>{void open(event);}}>查看会话</Button>,
    onClose:()=>inPageKeys.delete(key)});
   trace('in_page_shown',event);
  }
  async function showNative(event:HumanHandoffEvent){
   const permission=await requestHandoffNotificationPermission();
   if(!sameScope())return;
   if(!window.isSecureContext||typeof window.Notification!=='function'||permission!=='granted'){
    trace('native_unavailable',event);return;
   }
   const claimed=await claimHandoffNotification(scope,event.event_id);
   if(!sameScope())return;
   if(!claimed){trace('native_deduplicated',event);return;}
   const name=current.current.customerName?.(event.customer_id)||`客户 ${event.customer_id}`;
   try{
    const native=new window.Notification('有客户需要人工接待',{
     body:`${name}已转人工，点击查看`,tag:`human-handoff:${event.event_id}`,
     data:{customerId:event.customer_id,conversationId:event.conversation_id},
    });
    nativeNotices.add(native);trace('native_created',event);
    native.onclick=click=>{click.preventDefault();if(sameScope()){native.close();void open(event);}};
    native.onshow=()=>{if(sameScope())trace('native_shown',event);};
    native.onclose=()=>nativeNotices.delete(native);
    native.onerror=()=>{native.close();if(sameScope())trace('native_error',event);};
   }catch{trace('native_error',event);}
  }
  const visibilityChanged=()=>{
   if(!sameScope()||document.visibilityState!=='visible')return;
   for(const event of queued.values())showInPage(event);
  };
  document.addEventListener('visibilitychange',visibilityChanged);
  trace('ready');
  const stop=subscribeActivity(()=>{},undefined,{
   reconcileOnInitialConnection:false,reconcileOnVisibility:false,fallbackIntervalMs:false,
   onHumanHandoff:event=>{
    const employee=current.current.identity;
    if(!sameScope()||!employee||event.enterprise_id!==employee.enterprise_id||event.user_id!==employee.user_id||
     event.connection_id!==undefined&&event.connection_id!==employee.connection_id){trace('scope_mismatch');return;}
    if(received.has(event.event_id)){trace('duplicate_event',event);return;}
    received.add(event.event_id);trace('event_received',event);
    // The scoped server event already confirms the transition. Analysis reads must not gate its reminder.
    showInPage(event);
    void showNative(event).catch(()=>{if(sameScope())trace('native_error',event);});
   },
  });
  return()=>{
   active=false;stop();document.removeEventListener('visibilitychange',visibilityChanged);
   for(const [timer,resolve] of waits){clearTimeout(timer);resolve();}waits.clear();queued.clear();
   for(const native of nativeNotices)native.close();
   for(const key of inPageKeys)notification.destroy(key);
  };
 },[enabled,scope,notification,message]);
}

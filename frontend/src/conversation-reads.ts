import {employeeScope} from './human-outbox';
import {createChatReadScheduler} from './chat-read-scheduler';
import type {BusinessReplyProgress} from './business-reply-state';
import {isReplyExecution} from './business-reply-state';

export type BusinessIdentity={user_id:string;enterprise_id:string;connection_id?:string;name?:string;demo_customer_id?:string};
export type BusinessSnapshot<M,A,P=unknown>={identity:BusinessIdentity;messages:M;analysis:A;panel?:P;customer?:unknown};

export function conversationIsBusy(progress:(BusinessReplyProgress&{pending?:unknown;full_analysis?:{persistence_status?:string}})|null|undefined){
 if(progress?.result_reconciliation?.active||progress?.full_analysis?.persistence_status==='pending')return true;
 if(progress?.score_pending_reason)return false;
 if(!isReplyExecution(progress)&&progress?.target_chatflow?.status==='needs_review')return false;
 const emotion=progress?.emotion_classification?.task_status;
 return Boolean(progress?.pending||progress?.reply?.active||progress?.result_reconciliation?.active||
  progress?.score_status==='pending'||progress?.reply?.score_submission==='pending'||emotion==='pending'||emotion==='running');
}

/** One scope owns polling, event coalescing and explicit post-write reads. */
export function createConversationReads<T>(read:()=>Promise<T>,isBusy:()=>boolean){
 let disposed=false;
 let timer:ReturnType<typeof setTimeout>|undefined;
 let eventTimer:ReturnType<typeof setTimeout>|undefined;
 const clear=()=>{if(timer!==undefined)clearTimeout(timer);timer=undefined;};
 const schedule=()=>{
  if(disposed)return;
  clear();timer=setTimeout(()=>{void request().catch(()=>{});},document.hidden?60000:isBusy()?2500:30000);
 };
 const scheduler=createChatReadScheduler(read);
 function request(){
  clear();
  if(eventTimer!==undefined){clearTimeout(eventTimer);eventTimer=undefined;}
  return scheduler.request().finally(schedule);
 }
 const notify=()=>{
  if(disposed||eventTimer!==undefined)return;
  eventTimer=setTimeout(()=>{eventTimer=undefined;void request().catch(()=>{});},250);
 };
 const visible=()=>{clear();if(document.hidden)schedule();else void request().catch(()=>{});};
 document.addEventListener('visibilitychange',visible);
 return {request,notify,start:()=>{void request().catch(()=>{});},dispose:()=>{
  disposed=true;clear();if(eventTimer!==undefined)clearTimeout(eventTimer);
  document.removeEventListener('visibilitychange',visible);scheduler.dispose();
 }};
}

export function affectsDirectoryRow(kind?:string){return !kind||['message','reply','reception'].includes(kind);}
export function affectsConversation(kind?:string){return !['event_log','reply_draft'].includes(kind||'');}

/** Coalesce summary changes for loaded, unselected rows without reloading pages. */
export function createDirectoryEntryUpdates<T extends {customer_id:string}>(
 current:()=>{rows:T[];scope:string},read:(id:string)=>Promise<{identity:BusinessIdentity;customer:T}>,
 apply:(row:T)=>void,onError:(error:unknown)=>void,
){
 let active=true;
 const timers=new Map<string,ReturnType<typeof setTimeout>>();
 const readers=new Map<string,ReturnType<typeof createChatReadScheduler<void>>>();
 const notify=(id:string)=>{
  if(!active||timers.has(id)||!current().rows.some(row=>row.customer_id===id))return;
  timers.set(id,setTimeout(()=>{
   timers.delete(id);
   if(!active)return;
   let reader=readers.get(id);
   if(!reader){
    reader=createChatReadScheduler(async()=>{
     const before=current();
     const result=await read(id);
     if(!active||current().scope!==before.scope||!current().rows.some(row=>row.customer_id===id))return;
     const identity=result.identity;
     const scope=employeeScope(identity);
     if(result.customer.customer_id!==id||scope!==before.scope)throw new Error('读取客户归属不一致');
     apply(result.customer);
    });readers.set(id,reader);
   }
   void reader.request().catch(error=>{if(active)onError(error);});
  },500));
 };
 return {notify,dispose:()=>{active=false;for(const timer of timers.values())clearTimeout(timer);for(const reader of readers.values())reader.dispose();timers.clear();readers.clear();}};
}

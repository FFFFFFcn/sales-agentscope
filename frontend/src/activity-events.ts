/** Reconnects automatically and reconciles anything missed while disconnected or hidden. */
import {createActivityTransport} from './activity-transport';
import {humanHandoffEvent,type HumanHandoffEvent} from './human-handoff-notifications';
const transport=createActivityTransport();
export type ChatflowProgress={customer_id:string;event:string;request_id?:string;
 node_title?:string|null;status?:string|null;text?:string;full_text?:string;
 conversation_id?:string;control_version?:number;through_seq?:number;streaming_delivery?:boolean;
 reply_message_id?:string;business_sync_state?:'pending'|'failed'|'confirmed';stream_revision?:number;sentence_index?:number;delivery_key?:string;local_message_id?:string;state?:'streaming'|'complete'|'stopped'|'failed'};
export function subscribeActivity(onActivity:(customerId:string|null,kind?:string)=>void,
 onChatflow?:(progress:ChatflowProgress)=>void,options:{reconcileOnInitialConnection?:boolean;reconcileOnVisibility?:boolean;fallbackIntervalMs?:number|false;onHumanHandoff?:(event:HumanHandoffEvent)=>void}={}){
 let disconnected=false;
 let fallback:ReturnType<typeof setInterval>|undefined;
 const stopFallback=()=>{if(fallback)clearInterval(fallback);fallback=undefined;};
 const startFallback=()=>{
  if(!disconnected||document.hidden||options.fallbackIntervalMs===false){stopFallback();return;}
  if(!fallback)fallback=setInterval(()=>onActivity(null),options.fallbackIntervalMs||10000);
 };
 const onError=()=>{disconnected=true;startFallback();};
 const onOpen=()=>{const shouldReconcile=disconnected||options.reconcileOnInitialConnection!==false;disconnected=false;stopFallback();if(shouldReconcile)reconcile();};
 const onVisibility=()=>{startFallback();if(options.reconcileOnVisibility!==false)reconcile();};
 const reconcile=()=>{if(!document.hidden)onActivity(null);};
 const unsubscribe=transport.subscribe(notification=>{
  if(notification.type==='connection'){
   if(notification.connected)onOpen();else onError();
   return;
  }
  const value=notification.data;
  if(!value||typeof value!=='object')return;
  if(notification.type==='activity'){
   const handoff=humanHandoffEvent(value);
   if(handoff)options.onHumanHandoff?.(handoff);
   if('customer_id' in value){
    const id=typeof value.customer_id==='string'?value.customer_id:null;
    if('kind' in value&&typeof value.kind==='string')onActivity(id,value.kind);else onActivity(id);
   }
  }else if('customer_id' in value&&'event' in value&&typeof value.customer_id==='string'&&typeof value.event==='string'){
   onChatflow?.(value as ChatflowProgress);
  }
 });
 document.addEventListener('visibilitychange',onVisibility);
 return()=>{unsubscribe();stopFallback();document.removeEventListener('visibilitychange',onVisibility);};
}

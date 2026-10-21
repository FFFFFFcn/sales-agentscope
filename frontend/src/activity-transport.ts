/** One owner per origin; Web Locks releases ownership when an owner tab exits. */
export type ActivityNotification =
 | {type:'connection';connected:boolean}
 | {type:'activity'|'chatflow';data:unknown};
type Subscriber=(notification:ActivityNotification)=>void;
type WireMessage=(ActivityNotification|{type:'hello'})&{sender:string;target?:string};
const CHANNEL='sales-activity-v1';
const LOCK='sales-activity-sse-v1';

export function createActivityTransport(){
 const subscribers=new Set<Subscriber>();
 const sender=globalThis.crypto?.randomUUID?.()??`${Date.now()}-${Math.random().toString(36).slice(2)}`;
 let source:EventSource|undefined,channel:BroadcastChannel|undefined;
 let controller:AbortController|undefined,release:(()=>void)|undefined;
 let connected:boolean|undefined,started=false;
 let generation=0;
 const emit=(notification:ActivityNotification)=>{
  if(notification.type==='connection')connected=notification.connected;
  for(const subscriber of subscribers){
   try{subscriber(notification);}catch(error){console.error('事件订阅处理失败',error);}
  }
 };
 const post=(notification:ActivityNotification,target?:string)=>{
  channel?.postMessage({...notification,sender,...(target?{target}:{})});
 };
 const publish=(notification:ActivityNotification)=>{emit(notification);post(notification);};
 const openSource=()=>{
  const current=new EventSource('/api/activity/events');source=current;
  current.addEventListener('open',()=>{if(source===current)publish({type:'connection',connected:true});});
  current.addEventListener('error',()=>{if(source===current)publish({type:'connection',connected:false});});
  for(const type of ['activity','chatflow'] as const)current.addEventListener(type,event=>{
   if(source!==current)return;
   let data:unknown;
   try{data=JSON.parse((event as MessageEvent).data);}catch{return;}
   publish({type,data});
  });
 };
 const stop=()=>{
  started=false;generation++;
  source?.close();source=undefined;
  if(release)post({type:'connection',connected:false});
  controller?.abort();controller=undefined;
  release?.();release=undefined;
  channel?.close();channel=undefined;connected=undefined;
 };
 const start=()=>{
  if(started||!subscribers.size)return;
  started=true;const epoch=++generation;
  if(typeof BroadcastChannel==='undefined'||!navigator.locks?.request){openSource();return;}
  try{channel=new BroadcastChannel(CHANNEL);}catch{openSource();return;}
  channel.onmessage=event=>{
   const value=event.data as Partial<WireMessage>;
   if(!value||typeof value!=='object'||value.sender===sender||value.target&&value.target!==sender)return;
   if(value.type==='hello'){
    if(source&&connected!==undefined&&typeof value.sender==='string')post({type:'connection',connected},value.sender);
   }else if(value.type==='connection'&&typeof value.connected==='boolean'){
    emit({type:'connection',connected:value.connected});
   }else if(value.type==='activity'||value.type==='chatflow'){
    emit({type:value.type,data:value.data});
   }
  };
  channel.postMessage({type:'hello',sender});
  controller=new AbortController();
  void navigator.locks.request(LOCK,{signal:controller.signal},async()=>{
   if(!started||generation!==epoch)return;
   await new Promise<void>(resolve=>{
    release=resolve;
    openSource();
   });
  }).catch(error=>{
   if(!started||generation!==epoch||error?.name==='AbortError')return;
   // A browser denying cross-tab coordination still gets one connection per page.
   release=undefined;channel?.close();channel=undefined;
   source?.close();source=undefined;openSource();
  });
 };
 const suspend=()=>{stop();emit({type:'connection',connected:false});};
 const resume=()=>start();
 return {
  subscribe(subscriber:Subscriber){
   subscribers.add(subscriber);
   if(subscribers.size===1){
    window.addEventListener('pagehide',suspend);window.addEventListener('pageshow',resume);
    document.addEventListener('freeze',suspend);document.addEventListener('resume',resume);
    start();
   }else if(connected!==undefined)subscriber({type:'connection',connected});
   return()=>{
    subscribers.delete(subscriber);
    if(subscribers.size)return;
    stop();
    window.removeEventListener('pagehide',suspend);window.removeEventListener('pageshow',resume);
    document.removeEventListener('freeze',suspend);document.removeEventListener('resume',resume);
   };
  },
 };
}

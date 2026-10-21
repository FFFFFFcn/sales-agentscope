import type {BusinessIdentity} from './conversation-reads';

export type HumanHandoffEvent={
 kind:'human_handoff_confirmed';event_id:string;customer_id:string;conversation_id:string;
 enterprise_id:string;user_id:string;connection_id?:string;control_version:number;
 previous_reception_mode:'ai';reception_mode:'human';occurred_at:string;
};
export type HandoffCustomer={customer_id:string;display_name:string;reception_mode:'ai'|'human';
 created_at?:string|null;current_stage?:string|null;avatar_url?:string|null;unread_count?:number};
export type HandoffSnapshot={identity:BusinessIdentity;customer:HandoffCustomer;
 messages:{source_kind:string;customer_id:string;conversation_id:string;reception_mode:'ai'|'human';control_version:number}};

export function humanHandoffEvent(value:unknown):HumanHandoffEvent|null{
 if(!value||typeof value!=='object')return null;
 const row=value as Record<string,unknown>;
 if(row.kind!=='human_handoff_confirmed'||row.previous_reception_mode!=='ai'||row.reception_mode!=='human')return null;
 for(const field of ['event_id','customer_id','conversation_id','enterprise_id','user_id','occurred_at'])
  if(typeof row[field]!=='string'||!row[field].trim()||row[field].length>512)return null;
 if(row.connection_id!==undefined&&(typeof row.connection_id!=='string'||!row.connection_id))return null;
 if(!Number.isSafeInteger(row.control_version)||(row.control_version as number)<2||!Number.isFinite(Date.parse(row.occurred_at as string)))return null;
 return row as HumanHandoffEvent;
}

const permissionRequests=new WeakMap<typeof Notification,Promise<NotificationPermission|null>>();
/** Permission is requested once when this workbench opens; browser policy decides whether to prompt. */
export function requestHandoffNotificationPermission(){
 if(!window.isSecureContext||typeof window.Notification!=='function')return Promise.resolve(null);
 const native=window.Notification;
 if(native.permission!=='default')return Promise.resolve(native.permission);
 const previous=permissionRequests.get(native);if(previous)return previous;
 let request:Promise<NotificationPermission|null>;
 try{request=Promise.resolve(native.requestPermission()).catch(()=>null);}catch{request=Promise.resolve(null);}
 permissionRequests.set(native,request);return request;
}

const memory=new Set<string>();
const STORAGE='sales-handoff-notifications-v1';
let database:Promise<IDBDatabase|null>|undefined;
function openDatabase(){
 if(!database)database=new Promise<IDBDatabase|null>(resolve=>{
  if(typeof indexedDB==='undefined'){resolve(null);return;}
  try{
   const request=indexedDB.open(STORAGE,1);
   request.onupgradeneeded=()=>{
    const store=request.result.createObjectStore('events',{keyPath:'id'});
    store.createIndex('created_at','created_at');
   };
   request.onsuccess=()=>{request.result.onversionchange=()=>{request.result.close();database=undefined;};resolve(request.result);};
   request.onerror=()=>resolve(null);
   request.onblocked=()=>resolve(null);
  }catch{resolve(null);}
 });
 return database;
}
const storageKey=(scope:string)=>`${STORAGE}:${scope}`;
function remember(id:string){memory.add(id);if(memory.size>1024)memory.delete(memory.values().next().value!);}
export function handoffNotificationHandled(scope:string,eventId:string){
 return memory.has(JSON.stringify([scope,eventId]));
}
/** A unique IndexedDB add arbitrates across tabs, including browsers without Web Locks. */
export async function claimHandoffNotification(scope:string,eventId:string):Promise<boolean>{
 const id=JSON.stringify([scope,eventId]);
 if(memory.has(id))return false;
 try{
  const db=await openDatabase();
  if(db){
   const claimed=await new Promise<boolean>((resolve,reject)=>{
    const tx=db.transaction('events','readwrite'),store=tx.objectStore('events');
    let added=true;
    const add=store.add({id,created_at:Date.now()});
    add.onerror=event=>{
     if(add.error?.name==='ConstraintError'){added=false;event.preventDefault();event.stopPropagation();}
    };
    const expired=store.index('created_at').openCursor(IDBKeyRange.upperBound(Date.now()-30*86400000));
    expired.onsuccess=()=>{const cursor=expired.result;if(cursor){cursor.delete();cursor.continue();}};
    tx.oncomplete=()=>resolve(added);
    tx.onabort=()=>reject(tx.error);
    tx.onerror=()=>reject(tx.error);
   });
   remember(id);return claimed;
  }
 }catch{/* Restricted storage falls back to the existing browser coordination APIs. */}
 const claim=()=>{
  if(memory.has(id))return false;
  let previous:string[]=[];
  try{const value=JSON.parse(localStorage.getItem(storageKey(scope))||'[]');if(Array.isArray(value))previous=value.filter(row=>typeof row==='string');}catch{}
  if(previous.includes(eventId)){remember(id);return false;}
  remember(id);
  try{localStorage.setItem(storageKey(scope),JSON.stringify([...previous.slice(-255),eventId]));}catch{}
  return true;
 };
 if(navigator.locks?.request){try{return await navigator.locks.request(storageKey(scope),claim);}catch{}}
 return claim();
}

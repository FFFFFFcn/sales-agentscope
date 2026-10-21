export type UnreadCustomer={customer_id:string;unread_count?:number;last_message?:{preview:string|null;sent_at?:string|null}|null};
export function unreadFingerprint(row:UnreadCustomer){
 return JSON.stringify([row.last_message?.sent_at??null,row.last_message?.preview??null,row.unread_count??0]);
}
export function visibleUnreadCount(row:UnreadCustomer,read:Record<string,string>){
 return read[row.customer_id]===unreadFingerprint(row)?0:Math.max(0,row.unread_count||0);
}
export const unreadStorageKey=(scope:string)=>`customer-chat-read:${scope}`;
export function readUnreadMarkers(scope:string):Record<string,string>{
 try{
  const value=JSON.parse(localStorage.getItem(unreadStorageKey(scope))||'{}');
  return value&&typeof value==='object'&&!Array.isArray(value)?Object.fromEntries(
   Object.entries(value).filter((entry):entry is [string,string]=>typeof entry[1]==='string')):{};
 }catch{return {};}
}

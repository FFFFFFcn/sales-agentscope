/** Display-only history. Never use a cached value to authorize a write. */
const KEY='ai-sales-chat-cache-v1';
const TTL=24*60*60*1000;
const MAX_CUSTOMERS=99;
const MAX_BYTES=1024*1024;
type History={customer_id?:string;conversation_id:string;items:unknown[];local_visible:unknown[]};
type Entry={scope:string;customer:string;savedAt:number;value:History};
function entries():Entry[]{
 try{
  const rows:unknown=JSON.parse(localStorage.getItem(KEY)||'[]');
  return Array.isArray(rows)?rows.filter((row):row is Entry=>Boolean(row&&typeof row.scope==='string'&&typeof row.customer==='string'&&
   typeof row.savedAt==='number'&&row.savedAt<=Date.now()&&Date.now()-row.savedAt<TTL&&
   row.value&&typeof row.value.conversation_id==='string'&&Array.isArray(row.value.items)&&Array.isArray(row.value.local_visible)&&
   row.value.customer_id===row.customer&&[...row.value.items,...row.value.local_visible].every(message=>message&&typeof message.message_id==='string'&&
    ['customer','human','ai'].includes(message.role)&&(message.content===null||typeof message.content==='string')))):[];
 }catch{return [];}
}
export function readChatCache<T extends History>(scope:string,customer:string):T|null{
 if(!scope||!customer)return null;
 return (entries().find(row=>row.scope===scope&&row.customer===customer)?.value as T|undefined)??null;
}
export function saveChatCache<T extends History>(scope:string,customer:string,value:T){
 if(!scope||!customer||!value.conversation_id||value.customer_id&&value.customer_id!==customer)return;
 try{
  const items=value.items.slice(-200);
  const localLimit=200-items.length;
  const entry:Entry={scope,customer,savedAt:Date.now(),value:{...value,customer_id:customer,
   items,local_visible:localLimit?value.local_visible.slice(-localLimit):[]}};
  const rows=[entry,...entries().filter(row=>row.scope!==scope||row.customer!==customer)].slice(0,MAX_CUSTOMERS);
  while(rows.length&&new Blob([JSON.stringify(rows)]).size>MAX_BYTES)rows.pop();
  localStorage.setItem(KEY,JSON.stringify(rows));
 }catch{/* Storage restrictions must not interrupt online history. */}
}

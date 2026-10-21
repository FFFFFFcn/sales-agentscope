import {deliveredMessageBlock,type DeliveryPart} from './chatflow-preview';

type ExportMessage={message_id:string;seq:number|null;role:string;content:string|null;sent_at?:string|null;delivery_part?:DeliveryPart|null};
type ExportPage<T>={customer_id:string;conversation_id:string;items:T[];local_visible:T[];has_more:boolean;next_before_seq:number|null};

/** Fetch a fixed conversation snapshot, including history never mounted by the UI. */
export async function readExportMessages<T extends ExportMessage>(customerId:string,conversationId:string,read:(cursor?:number)=>Promise<ExportPage<T>>){
 let page=await read();
 const pages:ExportPage<T>[]=[];
 const cursors=new Set<number>();
 while(true){
  if(page.customer_id!==customerId||page.conversation_id!==conversationId)throw new Error('会话已变化，请刷新后重新导出。');
  pages.push(page);
  if(!page.has_more)break;
  const cursor=page.next_before_seq;
  if(typeof cursor!=='number'||cursors.has(cursor))throw new Error('聊天记录未读取完整，请重新导出。');
  cursors.add(cursor);page=await read(cursor);
 }
 const seen=new Set<string>();
 return pages.reverse().flatMap(page=>page.items).concat(pages.flatMap(page=>page.local_visible||[]))
  .filter(row=>!seen.has(row.message_id)&&Boolean(seen.add(row.message_id)))
  .sort((a,b)=>(a.seq??Number.MAX_SAFE_INTEGER)-(b.seq??Number.MAX_SAFE_INTEGER));
}

export function chatExportText(name:string,customerId:string,conversationId:string,messages:ExportMessage[]){
 const date=new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
 return [`${name} · 聊天记录`,`客户 ID：${customerId}`,`会话 ID：${conversationId}`,`消息数：${messages.length}`,'',...messages.map(row=>{
  const parsed=new Date(row.sent_at||'');
  const stamp=Number.isNaN(parsed.getTime())?'时间未知':date.format(parsed);
  return `[${stamp}] ${row.role==='customer'?'客户':row.role==='human'?'人工顾问':'AI顾问'}\n${deliveredMessageBlock(row.content,row.delivery_part).text||'[非文本消息]'}`;
 })].join('\r\n\r\n');
}

export function downloadChatText(name:string,text:string){
 const url=URL.createObjectURL(new Blob(['\uFEFF',text],{type:'text/plain;charset=utf-8'}));
 const link=document.createElement('a');link.href=url;
 link.download=`${name.replace(/[<>:"/\\|?*\x00-\x1f]/g,'_').slice(0,80)||'客户'}_聊天记录_${new Date().toISOString().replace(/[:.]/g,'-')}.txt`;
 document.body.appendChild(link);link.click();link.remove();
 window.setTimeout(()=>URL.revokeObjectURL(url),1000);
}

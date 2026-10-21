import type {Config,Customer,Detail,ImageAttachment} from './api';

/**
 * 客户对话页的读数规则：与工作台共用同一场会话，但只呈现客户看得到的内容。
 * 客户消息为出方（右），顾问（AI 回复与销售回复）为入方（左），系统事件不进客户视角。
 */
export type CustomerChatMessage={
 id:string;side:'out'|'in';content:string;created_at:string;images:ImageAttachment[];
};
/** 只有真正送达的回复客户才看得到；发送失败与已取消的回复留在工作台处理。 */
const DELIVERED_REPLY_STATUS=['sent','sent_pending_commit'];
/** 仍有客户消息轮次在收集、排队或运行时，客户视角显示输入占位。 */
const WAITING_STATUS=['collecting','batched','queued','running'];

export function customerViewMessages(detail?:Detail):CustomerChatMessage[] {
 const sentAt=new Map((detail?.jobs||[]).map(job=>[job.id,job.sent_at]));
 const rows:CustomerChatMessage[]=[];
 for(const message of detail?.messages||[]){
  if(message.role==='system') continue;
  if(message.role==='user'){
   rows.push({id:message.id,side:'out',content:message.content,created_at:message.created_at,images:message.images||[]});
   continue;
  }
  if(!DELIVERED_REPLY_STATUS.includes(message.status)) continue;
  // 排队轮次的回复按真正发出的时间显示，避免多条回复的时间戳早于先到的消息。
  rows.push({id:message.id,side:'in',content:message.content,created_at:message.sent_at||sentAt.get(message.job_id)||message.created_at,images:message.images||[]});
 }
 return rows.sort((a,b)=>{
  const left=Date.parse(a.created_at),right=Date.parse(b.created_at);
  return Number.isFinite(left)&&Number.isFinite(right)?left-right:0;
 });
}
/** 只统计客户消息轮次：转人工、支付等操作任务不会让客户一直看到「对方正在输入…」。 */
export function isWaitingForReply(detail?:Detail):boolean {
 const visible=customerViewMessages(detail);
 if(detail?.customer?.reception==='human'&&visible.at(-1)?.side==='out')return true;
 if(detail?.pending_message_ids?.length) return false;
 return (detail?.jobs||[]).some(job=>job.type==='message'&&WAITING_STATUS.includes(job.status));
}
/** 左栏预览按客户视角标注发送方；后端 last_message 只统计客户消息与回复。 */
export function conversationPreview(customer?:Customer):string {
 const last=customer?.last_message;
 const content=last?.content?.trim();
 if(!content) return '暂无消息';
 return `${last!.role==='user'?'我：':'顾问：'}${content}`;
}
/** 左栏标签沿用工作台新建客户时选的场景名。 */
export function scenarioName(config:Config|undefined,scenario?:string):string {
 return config?.scenarios.find(item=>item.id===scenario)?.name||'测试客户';
}
export function customerDisplayName(customer?:Customer):string {
 return customer?.username?.trim()||customer?.name?.trim()||customer?.id||'客户';
}

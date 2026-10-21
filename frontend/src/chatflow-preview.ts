import type {BusinessReplyLifecycle} from './business-reply-state';
export type DeliveryPart={part_id:string;type:'chat'|'content';text?:string;title?:string;body?:string;delay_before_ms?:number;
 streaming_delivery?:boolean;sentence_index?:number};
export type CandidateDeliveryStatus='unsent'|'partial'|'visible'|'synced';
export type ChatflowPreviewReport={
 customer_id:string;business_conversation_id:string;request_id:string;analysis_revision:number;through_seq:number;
 profile_id?:string;profile_version?:number;
 dynamics:Record<string,unknown>;customer_profile?:Record<string,unknown>;
 reply_payload?:unknown;delivery_plan?:DeliveryPart[];response_allowed?:boolean;business_writeback?:string;
};
export type PreviewScope={customerId:string;conversationId:string;latestCustomerSeq:number;expectedRequestId?:string|null;
 profileId?:string|null;profileVersion?:number|null;previous?:{requestId:string;revision:number;throughSeq:number}};

/** Sending is proved by this report's durable lifecycle or recorded delivery part IDs. */
export function candidateDeliveryStatus(report:ChatflowPreviewReport,reply?:BusinessReplyLifecycle|null,
 messages:{role:string;delivery_part?:DeliveryPart|null;sync_status?:string;source_kind?:string}[]=[]):CandidateDeliveryStatus{
 if(reply?.customer_id===report.customer_id&&reply.conversation_id===report.business_conversation_id&&
  reply.request_id===report.request_id&&reply.through_seq>=report.through_seq&&reply.local_visible)
  return reply.business_synced?'synced':'visible';
 const parts=candidateDeliveryParts(report);
 if(!parts.length)return 'unsent';
 const delivered=parts.map(part=>messages.find(message=>message.role==='ai'&&
  message.delivery_part?.part_id===part.part_id&&
  JSON.stringify(deliveredMessageBlock(null,message.delivery_part))===JSON.stringify(deliveredMessageBlock(null,part))));
 if(delivered.every(Boolean))return delivered.every(message=>message?.source_kind!=='demo_local_visible'||message.sync_status==='synced')?'synced':'visible';
 return delivered.some(Boolean)?'partial':'unsent';
}

/** Candidate reports have their own identity/revision; they never replace committed business state. */
export function verifiedPreviewReport(value:unknown,scope:PreviewScope):ChatflowPreviewReport|null{
 if(!value||typeof value!=='object'||Array.isArray(value))return null;
 const row=value as Partial<ChatflowPreviewReport>;
 if(row.customer_id!==scope.customerId||!scope.conversationId||row.business_conversation_id!==scope.conversationId)return null;
 if(typeof row.request_id!=='string'||!row.request_id.trim()||
  typeof row.analysis_revision!=='number'||!Number.isInteger(row.analysis_revision)||row.analysis_revision<1)return null;
 if(typeof row.through_seq!=='number'||!Number.isInteger(row.through_seq)||row.through_seq<scope.latestCustomerSeq)return null;
 if(scope.profileId&&row.profile_id!==scope.profileId)return null;
 if(scope.profileVersion!=null&&row.profile_version!==scope.profileVersion)return null;
 if(!row.dynamics||typeof row.dynamics!=='object'||Array.isArray(row.dynamics))return null;
 if(row.dynamics.analysis_status!=='PREVIEW'&&
  !(row.dynamics.analysis_status==='READY'&&row.business_writeback==='confirmed'))return null;
 if(scope.expectedRequestId&&row.request_id!==scope.expectedRequestId)return null;
 if(scope.previous&&(row.analysis_revision<scope.previous.revision||row.through_seq<scope.previous.throughSeq||
  row.through_seq===scope.previous.throughSeq&&row.request_id!==scope.previous.requestId))return null;
 return row as ChatflowPreviewReport;
}

export function candidateValue(value:unknown,empty='暂无依据'):string{
 if(value==null||value==='')return empty;
 if(typeof value==='string'||typeof value==='number'||typeof value==='boolean')return String(value);
 if(Array.isArray(value))return value.length?value.map(item=>candidateValue(item,empty)).join('、'):empty;
 if(typeof value==='object'){
  const row=value as Record<string,unknown>;
  const primary=row.description??row.name??row.state??row.label??row.stage??row.evidence;
  if(primary!=null)return candidateValue(primary,empty);
  return Object.entries(row).length?Object.entries(row).map(([key,item])=>`${key}：${candidateValue(item,empty)}`).join('；'):empty;
 }
 return empty;
}

/** Already sent messages are displayed as recorded, never split by paragraph boundaries. */
export function deliveredMessageBlock(content:string|null,part?:DeliveryPart|null){
 if(part?.type==='content')return {type:'content' as const,title:typeof part.title==='string'?part.title:'',
  text:typeof part.body==='string'?part.body:content||''};
 return {type:'chat' as const,title:'',text:part?.type==='chat'&&typeof part.text==='string'?part.text:content||''};
}

export function miniProgramCodes(text:string):string[]{
 return [...new Set(text.match(/#小程序:\/\/[^\s]+/gu)||[])];
}

/** A blocked response can still be inspected from its final payload in the candidate panel. */
export function candidateDeliveryParts(report:ChatflowPreviewReport):DeliveryPart[]{
 const plan=Array.isArray(report.delivery_plan)?report.delivery_plan:[];
 const seen=new Set<string>();
 const valid=plan.filter(part=>{
  if(!part||typeof part.part_id!=='string'||seen.has(part.part_id))return false;
  if(part.type==='chat'?typeof part.text!=='string':part.type==='content'?typeof part.body!=='string':true)return false;
  seen.add(part.part_id);return true;
 });
 if(valid.length)return valid.map(part=>({...part,delay_before_ms:typeof part.delay_before_ms==='number'&&Number.isFinite(part.delay_before_ms)?
  Math.min(1800,Math.max(0,part.delay_before_ms)):0}));
 const payload=report.reply_payload;
 if(!payload||typeof payload!=='object'||Array.isArray(payload))return [];
 const row=payload as Record<string,unknown>;
 const parts:DeliveryPart[]=[];
 if((row.type==='chat'||row.type==='mixed')&&Array.isArray(row.messages))
  for(const message of row.messages)if(typeof message==='string')parts.push({part_id:`${report.request_id}:${parts.length+1}`,type:'chat',text:message,delay_before_ms:0});
 if(row.type==='content'&&typeof row.content==='string')parts.push({part_id:`${report.request_id}:1`,type:'content',
  title:typeof row.title==='string'?row.title:'',body:row.content,delay_before_ms:0});
 if(row.type==='mixed'&&row.content&&typeof row.content==='object'){
  const block=row.content as Record<string,unknown>;
  if(typeof block.body==='string')parts.push({part_id:`${report.request_id}:${parts.length+1}`,type:'content',
   title:typeof block.title==='string'?block.title:'',body:block.body,delay_before_ms:0});
 }
 return parts;
}

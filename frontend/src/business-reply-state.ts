import type {EmotionClassification} from './emotion-display';
import type {SentenceStream} from './useSentenceStream';
export type BusinessProcessingIssue='analysis_failed'|'customer_media_unreadable'|
 'visible_message_sync_pending'|'visible_message_sync_conflict'|'visible_message_order_conflict'|
 'missing_initialization'|'migration_required';
export type BusinessScorePendingReason='missing_initialization'|'migration_required';
export type BusinessReplyLifecycle={
 customer_id:string;conversation_id:string;request_id:string|null;through_seq:number;
 reply_workflow_version?:string;input_revision?:number;covered_customer_message_ids?:string[];
 control_version:number;phase:'collecting'|'processing'|'generating'|'ready'|'queued'|'syncing'|'retry_wait'|'visible'|'suggested'|'superseded'|'failed'|'review'|'cancelled'|'idle'|'unknown';
 active:boolean;reason_code:string|null;retry_after_ms:number|null;local_visible:boolean;
 business_synced:boolean;local_persisted?:boolean;delivery_scope?:'local'|'business';score_submission:'not_applicable'|'pending'|'committed'|'review';
};
export type BusinessResultReconciliation={
 active:true;request_id:string;customer_id:string;conversation_id:string;through_seq:number;
 control_version:number;state:'waiting'|'checking'|'ready';reason_code:string;
};
export type GeneratedReply={text:string;customer_id:string;conversation_id:string;request_id:string;input_revision:number;
 control_version:number;through_seq:number;covered_customer_message_ids:string[]};
export type BusinessReplyProgress={execution_owner?:'upstream'|'harness';analysis_owner?:'upstream';reply_error?:string|null;emotion_classification?:EmotionClassification|null;processing_issue?:BusinessProcessingIssue|null;
 reply_workflow_version?:string;analysis_workflow_version?:string;input_revision?:number;generated_reply?:GeneratedReply|null;
 panel_suggested_through_seq?:number;customer_answered_through_seq?:number;
 sentence_stream?:SentenceStream|null;
 score_status?:'pending';score_pending_reason?:BusinessScorePendingReason;reply?:BusinessReplyLifecycle|null;
 result_reconciliation?:BusinessResultReconciliation|null;
 target_chatflow?:{request_id:string;status:string;recovery_available?:boolean}|null};
export type BusinessReplyScope={customerId:string;conversationId:string;latestCustomerSeq:number;controlVersion?:number;lastMessageSeq?:number};

export function isReplyExecution(progress:BusinessReplyProgress|null|undefined):boolean{
 return progress?.reply_workflow_version==='reply-execution-v1'||progress?.reply?.reply_workflow_version==='reply-execution-v1'||
  progress?.analysis_workflow_version==='full-sales-analysis-v7-reply-context';
}

/** Suggestions have their own request/input identity; an analysis save is not a reply receipt. */
export function currentGeneratedReply(progress:BusinessReplyProgress|null|undefined,scope:BusinessReplyScope|undefined):GeneratedReply|null{
 const value=progress?.generated_reply,reply=progress?.reply;
 if(!isReplyExecution(progress)||!scope||!value||!reply||typeof value.text!=='string'||!value.text.trim()||
  !Number.isInteger(value.input_revision)||value.input_revision<1||value.input_revision!==reply.input_revision||
  !value.request_id||value.request_id!==reply.request_id||
  value.customer_id!==scope.customerId||value.customer_id!==reply.customer_id||
  value.conversation_id!==scope.conversationId||value.conversation_id!==reply.conversation_id||
  value.control_version!==scope.controlVersion||value.control_version!==reply.control_version||
  !Number.isInteger(value.through_seq)||value.through_seq<scope.latestCustomerSeq||value.through_seq!==reply.through_seq||
  scope.lastMessageSeq!==undefined&&value.through_seq>scope.lastMessageSeq||
  ['superseded','cancelled'].includes(reply.phase))return null;
 return value;
}

/** A delayed read/event cannot replace the newest suggestion with an older input revision. */
export function replyRevisionRegressed(next:BusinessReplyProgress,previous:BusinessReplyProgress|null|undefined):boolean{
 if(!isReplyExecution(previous)||!isReplyExecution(next))return false;
 const before=previous?.reply,after=next.reply;
 if(!before||!after||before.customer_id!==after.customer_id||before.conversation_id!==after.conversation_id)return false;
 const oldRevision=before.input_revision??previous?.input_revision,newRevision=after.input_revision??next.input_revision;
 if(!Number.isInteger(oldRevision)||!Number.isInteger(newRevision))return false;
 if(newRevision! < oldRevision!)return true;
 return newRevision===oldRevision&&(before.request_id!==after.request_id||Boolean(previous?.generated_reply&&!next.generated_reply)||
  ['visible','suggested','failed','superseded'].includes(before.phase)&&['queued','processing','generating','ready','syncing'].includes(after.phase));
}

export function pendingScoreNotice(reason:BusinessScorePendingReason):string{
 return reason==='missing_initialization'?'销售分析待初始化，初始化确认后自动恢复':
  '销售分析基线待核对，核对后自动恢复';
}

const issueNotices:Record<BusinessProcessingIssue,string>={
 analysis_failed:'AI 回复处理失败，请稍后核对回复状态',
 customer_media_unreadable:'客户消息内容暂时无法读取，请核对消息内容',
 visible_message_sync_pending:'消息正在同步，请稍候',
 visible_message_sync_conflict:'消息同步异常，请联系顾问处理',
 visible_message_order_conflict:'会话消息需要核对，请联系顾问处理',
 missing_initialization:pendingScoreNotice('missing_initialization'),
 migration_required:pendingScoreNotice('migration_required'),
};

/** The BFF projects only an actively owned original recovery; no client timer. */
export function activeResultReconciliation(
 progress:BusinessReplyProgress|null|undefined,scope:BusinessReplyScope|undefined,
):BusinessResultReconciliation|null{
 const result=progress?.result_reconciliation;
 if(isReplyExecution(progress)||!result||!scope||result.active!==true||scope.latestCustomerSeq<1||
    !Number.isInteger(scope.controlVersion)||result.control_version!==scope.controlVersion||
    result.customer_id!==scope.customerId||result.conversation_id!==scope.conversationId||
    !result.request_id||result.request_id!==progress?.target_chatflow?.request_id||
    progress.target_chatflow.status!=='needs_review'||
    !['waiting','checking','ready'].includes(result.state)||
    !Number.isInteger(result.through_seq)||result.through_seq<scope.latestCustomerSeq||
    (scope.lastMessageSeq!==undefined&&result.through_seq>scope.lastMessageSeq))return null;
 const reply=progress.reply;
 if(reply&&(reply.customer_id!==scope.customerId||reply.conversation_id!==scope.conversationId||
    reply.control_version!==scope.controlVersion||
    (reply.request_id!==null&&reply.request_id!==result.request_id)))return null;
 return result;
}

/** Waiting comes only from the matching durable reply lifecycle. */
export function businessReplyState(
 latestRole:string|undefined,progress:BusinessReplyProgress|null|undefined,readError=false,
 scope?:BusinessReplyScope,
):{waiting:boolean;notice:string}{
 const stopped=(notice='')=>({waiting:false,notice});
 // Initialization after the welcome is not a reply to customer input.
 if(scope&&scope.latestCustomerSeq===0)return stopped();
 if(readError)return stopped(latestRole==='customer'?'回复状态暂时无法确认，请稍后刷新':'');
 if(progress?.execution_owner==='upstream')return stopped();
 if(!progress)return stopped();
 const reply=progress.reply;
 if(reply&&scope&&(reply.customer_id!==scope.customerId||reply.conversation_id!==scope.conversationId||
    (scope.controlVersion!==undefined&&reply.control_version!==scope.controlVersion)))return stopped(latestRole==='customer'?'本轮回复状态待确认':'');
 // A scoped read failure has no known coverage; do not disguise it as an old turn.
 if(reply?.phase==='unknown'&&reply.reason_code==='status_unavailable')return stopped('回复状态暂时无法确认，请稍后刷新');
 if(isReplyExecution(progress)){
  if(!reply||scope&&reply.through_seq<scope.latestCustomerSeq)return stopped();
  return {waiting:reply.active&&['queued','collecting','processing','generating','ready','syncing'].includes(reply.phase),notice:''};
 }
 if(activeResultReconciliation(progress,scope))return {waiting:true,notice:''};
 // A review blocks newer input as well; its older message coverage is not an active reply.
 if(progress.target_chatflow?.status==='needs_review')return stopped('工作流结果待核对，自动分析已暂停');
 if(reply&&scope&&reply.through_seq<scope.latestCustomerSeq)return stopped(latestRole==='customer'?'本轮回复状态待确认':'');
 if(reply?.phase==='visible'||reply?.local_visible){
  if(reply.delivery_scope!=='local'&&!reply.business_synced)return stopped('回复已显示，业务消息仍待同步');
  if(reply.score_submission==='review')return stopped('回复已显示，销售分析提交需要核对');
  if(reply.score_submission==='pending')return stopped('回复已显示，销售分析仍待提交');
  return stopped();
 }
 if(latestRole!=='customer'&&!reply)return stopped();
 const issue=progress.processing_issue;
 if(issue)return stopped(issueNotices[issue]||'回复处理暂时受阻，请稍后刷新');
 if(!reply)return stopped('本轮回复状态待确认');
 switch(reply.phase){
  case 'queued':
   return reply.active?{waiting:true,notice:''}:stopped('回复已排队，等待处理');
  case 'collecting':case 'processing':case 'generating':case 'ready':case 'syncing':
   return reply.active?{waiting:true,notice:''}:stopped('本轮回复状态待确认');
  case 'retry_wait':
   return stopped(reply.retry_after_ms!==null?'回复处理暂时失败，已安排自动重试':'回复处理暂时失败，请稍后核对');
  case 'review':return stopped(reply.reason_code==='model_error'?'回复生成失败':'历史回复状态待核对');
  case 'failed':case 'superseded':return stopped();
  case 'cancelled':return stopped('上一轮回复已过期，本轮回复状态待确认');
  case 'suggested':return stopped();
  case 'unknown':return stopped('回复状态暂时无法确认，请稍后刷新');
  case 'idle':return stopped('本轮尚无活跃回复任务');
  default:return stopped();
 }
}

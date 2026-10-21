export type WorkSummaryEvidence={quote:string;message_key?:string};
export type WorkDecision={id:string;label:string;status:'pending'|'running'|'completed'|'failed'|'not_recorded';
 conclusion:string|null;evidence:WorkSummaryEvidence[];rule:string|null;change:string|null};
export type WorkRuntimeStep={id:'received'|'analysis'|'summary'|'delivery';label:string;
 status:'pending'|'running'|'completed'|'failed'|'stopped'|'not_recorded'|'not_sent';at:string|null};
export type WorkSummary={binding:{customer_id:string;conversation_id:string;profile_id:string;request_id:string;
 through_message_key:string;through_message_seq:number;control_version:number;business_control_version:number;
 target_id?:string;analysis_revision?:number;input_revision?:number;reply_workflow_version?:string};
 phase:string;customer_message:string;intent:string|null;summary:string;decisions:WorkDecision[];
 reply_workflow_version?:string;input_revision?:number;covered_customer_message_ids?:string[];
 action_suggestion:string|null;persistence_status:string;delivery_status:string;
 runtime_steps?:WorkRuntimeStep[];
 reception?:{conclusion:string;details:string[];evidence:WorkSummaryEvidence[]}|null;
 reply_text?:string|null};
export type WorkSummaryScope={verified:boolean;customerId:string;conversationId?:string;profileId?:string|null;
 messageKey?:string|null;messageSeq?:number|null;controlVersion?:number;businessControlVersion?:number;
 targetId?:string|null;requestId?:string|null;analysisRevision?:number|null;inputRevision?:number;hasUnsequencedMessage?:boolean};

/** Display only the original request's results after a coherent, current conversation read. */
export function currentWorkSummary(value:WorkSummary|null|undefined,scope:WorkSummaryScope):WorkSummary|null{
 const b=value?.binding;
 if(!scope.verified||scope.hasUnsequencedMessage||!scope.customerId||!scope.profileId||!scope.conversationId||
  !scope.messageKey||!scope.requestId||!scope.targetId||!Number.isInteger(scope.messageSeq)||(scope.messageSeq??0)<1||
  !Number.isInteger(scope.controlVersion)||!Number.isInteger(scope.businessControlVersion)||!value||!b||
  b.customer_id!==scope.customerId||b.conversation_id!==scope.conversationId||b.profile_id!==scope.profileId||
  b.request_id!==scope.requestId||b.through_message_key!==scope.messageKey||b.through_message_seq!==scope.messageSeq||
  b.control_version!==scope.controlVersion||b.business_control_version!==scope.businessControlVersion||
  scope.inputRevision!==undefined&&(value.input_revision??b.input_revision)!==scope.inputRevision||
  (scope.targetId&&b.target_id!==scope.targetId)||!value.summary||!Array.isArray(value.decisions)||
  value.decisions.some(row=>!row||!row.id||!row.label||!Array.isArray(row.evidence)))return null;
 // The current request's confirmed save advances the frozen analysis revision once.
 if(scope.analysisRevision!=null&&b.analysis_revision!=null&&
  (scope.analysisRevision<b.analysis_revision||scope.analysisRevision>b.analysis_revision+(value.persistence_status==='saved'?1:0)))return null;
 return value;
}

export const decisionStatusLabels:Record<WorkDecision['status'],string>={pending:'待分析',running:'分析中',completed:'已完成',failed:'分析失败',not_recorded:'暂无记录'};
const runtimeStepLabels={received:'接收消息',analysis:'分析与接待',summary:'汇总结果',delivery:'回复同步'} as const;
export const runtimeStepStatusLabels:Record<WorkRuntimeStep['status'],string>={pending:'等待中',running:'进行中',completed:'已完成',failed:'失败',stopped:'已停止',not_recorded:'暂无记录',not_sent:'未发送'};
/** Missing event projections stay unknown; phase alone cannot prove a completed stage. */
export function workRuntimeSteps(summary:Pick<WorkSummary,'runtime_steps'>|null):WorkRuntimeStep[]{
 return (Object.entries(runtimeStepLabels) as [WorkRuntimeStep['id'],string][]).map(([id,label])=>{
  const matches=summary?.runtime_steps?.filter(step=>step.id===id)??[];
  const step=matches.length===1?matches[0]:undefined;
  const status=step&&Object.hasOwn(runtimeStepStatusLabels,step.status)?step.status:'not_recorded';
  return {id,label,status,at:step?.at&&Number.isFinite(Date.parse(step.at))?step.at:null};
 });
}
export function workSummaryPhase(value:WorkSummary):string{
 if(value.phase==='review')return '历史记录待核对';
 if(value.phase==='failed')return '执行失败';
 if(value.phase==='cancelled'||value.phase==='superseded')return '已停止';
 if(!value.decisions.length||value.decisions.every(row=>row.status==='not_recorded'))return '记录不完整';
 if(value.decisions.some(row=>row.status==='running'||row.status==='pending'))return '分析中';
 if(value.decisions.some(row=>row.status==='failed'))return '部分分析失败';
 return '分析已完成';
}
export function workSummarySaveStatus(value:string):string{
 return value==='saved'?'已保存':value==='failed'?'保存失败':['pending','saving'].includes(value)?'待保存':'暂无保存记录';
}
export function workSummaryDeliveryStatus(value:string):string{
 return value==='confirmed'?'已同步客户':value==='not_sent'?'未发送':value==='failed'?'发送失败':value==='pending'?'待确认':'暂无发送回执';
}

import type {BusinessIdentity} from './conversation-reads';
import {employeeScope} from './human-outbox';
export type AnalysisPreview={binding:{customer_id:string;profile_id:string;profile_version?:number;conversation_id:string;request_id:string;
 through_message_key:string;through_message_seq:number;target_id:string;target_snapshot_key?:string|null;target?:unknown;control_version:number;business_control_version:number;analysis_revision:number};
 analysis:{customer_states?:{state:string;evidence:string}[];concern?:{type:string;description:string;evidence:string}|null;
 intent?:string|null;ai_action_suggestion?:string|null;purchase_intent_score?:number|null;current_round_score?:number|null};
 stage_assessment?:{initial_stage?:string|null;current_stage?:string|null};
 persistence_status:string;ready_at:string;updated_at?:string;preview_revision?:number;receipt?:unknown;retry_available?:boolean};
export type PreviewEnvelope={identity:BusinessIdentity;preview:AnalysisPreview|null};
export type PreviewScope={scope:string;customerId:string;profileId?:string|null;profileVersion?:number|null;conversationId?:string;
 targetId?:string;targetKey?:string|null;target?:unknown;messageKey?:string;messageSeq?:number;controlVersion?:number;localControlVersion?:number;revision?:number|null};
function targetIdentity(value:unknown){
 if(!value||typeof value!=='object')return null;
 const t=value as Record<string,unknown>;
 if(!t.version_no||!Array.isArray(t.products)||!t.products.length||t.products.some(p=>!p||typeof p!=='object'))return null;
 return JSON.stringify([t.repurchase_target_id,t.name,t.version_no,t.core_product_id,t.cycle_product_id,
  t.products.map((p:Record<string,unknown>)=>[p.product_id,p.name,p.specification,p.sku??null,p.price??null,p.link??null])]);
}
/** No preview becomes a business fact. Match every mutable selection boundary before display. */
export function currentAnalysisPreview(value:PreviewEnvelope|null,scope:PreviewScope):AnalysisPreview|null{
 const p=value?.preview,b=p?.binding;
 if(!value?.identity||employeeScope(value.identity)!==scope.scope||!p||!b||!b.request_id||!p.ready_at||
 !scope.profileId||!scope.conversationId||!scope.targetId||!scope.messageKey||
 b.customer_id!==scope.customerId||b.profile_id!==scope.profileId||scope.profileVersion!=null&&(!Number.isInteger(b.profile_version)||scope.profileVersion>b.profile_version!)||b.conversation_id!==scope.conversationId||
 b.target_id!==scope.targetId||
 (scope.targetKey?b.target_snapshot_key!==scope.targetKey:!targetIdentity(scope.target)||targetIdentity(b.target)!==targetIdentity(scope.target))||b.through_message_key!==scope.messageKey||
 b.through_message_seq!==scope.messageSeq||b.business_control_version!==scope.controlVersion||scope.localControlVersion!=null&&b.control_version!==scope.localControlVersion||
 !['pending','saving','saved','failed'].includes(p.persistence_status)||
 (scope.revision??0)>b.analysis_revision+(p.persistence_status==='saved'?1:0))return null;
 return p;
}
export function previewSaveLabel(p:AnalysisPreview){
 return p.persistence_status==='saved'&&p.receipt?'分析已保存':p.persistence_status==='failed'?'分析已更新，保存失败':'分析已更新，待保存';
}

export function previewDynamics(p:AnalysisPreview):AnalysisPreview['analysis']{
 const result:Record<string,unknown>={customer_states:[],concern:null,intent:null,ai_action_suggestion:null,purchase_intent_score:null};
 for(const key of ['customer_states','concern','intent','ai_action_suggestion','purchase_intent_score'] as const)
  if(Object.prototype.hasOwnProperty.call(p.analysis,key))result[key]=p.analysis[key];
 return result;
}

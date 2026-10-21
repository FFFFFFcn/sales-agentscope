import {employeeScope} from './human-outbox';
import type {PreviewEnvelope} from './analysis-preview';
import type {WorkSummary,WorkRuntimeStep} from './work-summary';

export type RuntimeProgress={binding:{customer_id:string;conversation_id:string;profile_id:string;request_id:string;
 through_message_seq:number;through_message_key?:string;control_version:number;business_control_version:number;
 input_revision?:number;reply_workflow_version?:string};
 phase:string;revision:number;runtime_steps:WorkRuntimeStep[];working_summary:WorkSummary|null;
 input_revision?:number;reply_workflow_version?:string;reply_text?:string;covered_customer_message_ids?:string[]};
export type RuntimePreviewEnvelope=PreviewEnvelope&{runtime?:RuntimeProgress|null};
type Scope={scope:string;customerId:string;conversationId?:string;profileId?:string|null;
 controlVersion?:number;businessControlVersion?:number;messageSeq?:number|null;messageKey?:string|null;inputRevision?:number;requestId?:string|null;hasUnsequencedMessage?:boolean};

/** Lifecycle observations may lead a slower panel read; they never replace business facts. */
export function currentRuntimeProgress(value:RuntimePreviewEnvelope|null,scope:Scope):RuntimeProgress|null {
 const runtime=value?.runtime,b=runtime?.binding;
 if(scope.hasUnsequencedMessage||!value?.identity||employeeScope(value.identity)!==scope.scope||!runtime||!b||!b.request_id||!scope.profileId||!scope.conversationId||
  b.customer_id!==scope.customerId||b.conversation_id!==scope.conversationId||b.profile_id!==scope.profileId||
  b.control_version!==scope.controlVersion||b.business_control_version!==scope.businessControlVersion||
  scope.inputRevision!==undefined&&(!Number.isInteger(runtime.input_revision??b.input_revision)||(runtime.input_revision??b.input_revision)!<scope.inputRevision||
   (runtime.input_revision??b.input_revision)===scope.inputRevision&&scope.requestId&&b.request_id!==scope.requestId)||
  !Number.isInteger(b.through_message_seq)||b.through_message_seq<1||b.through_message_seq<(scope.messageSeq??0)||
  b.through_message_seq===scope.messageSeq&&b.through_message_key&&scope.messageKey&&b.through_message_key!==scope.messageKey||
  !Array.isArray(runtime.runtime_steps)||!Number.isFinite(runtime.revision))return null;
 return runtime;
}

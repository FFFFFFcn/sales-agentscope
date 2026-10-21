/** Display the bounded 0–100 purchase-intent score on a percentage scale. */
export function purchaseIntentDisplay(value:unknown):string{
 return typeof value==='number'&&Number.isFinite(value)&&value>=0&&value<=100?`${value}%`:'—';
}

export type CustomerAnalysisBinding={status?:string;request_id?:string;profile_id?:string;conversation_id?:string;
 through_message_key?:string;through_message_seq?:number;analysis_revision?:number};
type PurchaseSnapshot={profile_id?:string|null;analysis_status?:string;purchase_intent_score?:number|null;
 analysis_revision?:number|null;customer_analysis_binding?:CustomerAnalysisBinding|null;
 sync_context?:{profile_id?:string|null;conversation_id?:string|null;through_message_key?:string|null;analysis_revision?:number|null}|null};
type PurchaseProgress={customer_id?:string;profile_id?:string;conversation_id?:string;
 analysis_revision?:number|null;analyzed_through_seq?:number|null;through_message_key?:string|null;pending?:unknown};
type PurchaseScope={customerId:string;profileId?:string|null;conversationId:string;
 latestCustomerSeq:number|null;latestCustomerKey?:string|null;hasUnsequencedCustomerMessage:boolean};

/** A gateway-confirmed analysis remains current after its own confirmed AI reply. */
export function currentCustomerAnalysisBinding(snapshot:PurchaseSnapshot|null|undefined,
 progress:PurchaseProgress|null|undefined,scope:PurchaseScope,readsVerified:boolean,source:string|undefined):boolean{
 const binding=snapshot?.customer_analysis_binding;
 return Boolean(readsVerified&&source==='business_api'&&snapshot&&progress&&!progress.pending&&
  !scope.hasUnsequencedCustomerMessage&&scope.profileId&&scope.conversationId&&scope.latestCustomerKey&&
  Number.isInteger(scope.latestCustomerSeq)&&(scope.latestCustomerSeq??0)>0&&
  binding?.status==='current'&&binding.request_id&&snapshot.profile_id===scope.profileId&&
  snapshot.sync_context?.profile_id===scope.profileId&&snapshot.sync_context.conversation_id===scope.conversationId&&
  binding.profile_id===scope.profileId&&binding.conversation_id===scope.conversationId&&
  binding.through_message_key===scope.latestCustomerKey&&binding.through_message_seq===scope.latestCustomerSeq&&
  Number.isInteger(binding.analysis_revision)&&(binding.analysis_revision??0)>0&&
  binding.analysis_revision===snapshot.sync_context.analysis_revision&&binding.analysis_revision===progress.analysis_revision&&
  (snapshot.analysis_revision==null||binding.analysis_revision===snapshot.analysis_revision)&&
  progress.customer_id===scope.customerId&&progress.profile_id===scope.profileId&&progress.conversation_id===scope.conversationId&&
  progress.through_message_key===scope.latestCustomerKey&&progress.analyzed_through_seq===scope.latestCustomerSeq);
}

/** The business score is visible only after coherent reads cover the latest customer input. */
export function currentPurchaseIntentScore(snapshot:PurchaseSnapshot|null|undefined,
 progress:PurchaseProgress|null|undefined,scope:PurchaseScope,readsVerified:boolean,source:string|undefined):number|null{
 const projected=snapshot?.analysis_status==='STALE'&&currentCustomerAnalysisBinding(snapshot,progress,scope,readsVerified,source);
 if(!readsVerified||source!=='business_api'||!snapshot||snapshot.analysis_status!=='READY'&&!projected||!progress||progress.pending||
  scope.hasUnsequencedCustomerMessage||!scope.profileId||!scope.conversationId||!scope.latestCustomerKey||
  !Number.isInteger(scope.latestCustomerSeq)||scope.latestCustomerSeq===null||scope.latestCustomerSeq<1)return null;
 if(snapshot.profile_id!==scope.profileId||snapshot.sync_context?.profile_id!==scope.profileId||
  snapshot.sync_context?.conversation_id!==scope.conversationId||!projected&&snapshot.sync_context?.through_message_key!==scope.latestCustomerKey||progress.customer_id!==scope.customerId||
  progress.profile_id!==scope.profileId||progress.conversation_id!==scope.conversationId||
  progress.analyzed_through_seq!==scope.latestCustomerSeq||progress.through_message_key!==scope.latestCustomerKey)return null;
 const score=snapshot.purchase_intent_score;
 return typeof score==='number'&&Number.isFinite(score)&&score>=0&&score<=100?score:null;
}

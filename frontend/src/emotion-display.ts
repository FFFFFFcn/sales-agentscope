/** Host-owned binding; model evidence is intentionally absent from this UI projection. */
export type EmotionCode='joy'|'sadness'|'anger'|'fear'|'disgust'|'surprise'|'neutral';
export type EmotionReference={request_id:string;target_message_ids:string[];input_sha256:string;prompt_version:string;view_sha256:string};
export type EmotionClassification={
 source?:'harness_business_api';summary?:{text:string|null;evidence:string|null;updated_at?:string|null};
 target_message_ids?:string[];input_sha256?:string;prompt_version?:string;view_sha256?:string;
 schema_version:1;enterprise_id?:string;account_id?:string;customer_id:string;profile_id:string;
 conversation_id:string;request_id:string;through_message_key:string;through_message_seq:number;
 task_status:'pending'|'running'|'completed'|'failed'|'superseded';
 result?:{status:'classified'|'uncertain';primary_emotion:EmotionCode|null}|null;
 persistence_status:'pending'|'saved'|'conflict'|'failed';
};
export type EmotionScope={customerId:string;profileId:string|null|undefined;conversationId:string;
 reference?:EmotionReference|null;latestCustomerSeq:number|null;latestCustomerKey:string|null;hasUnsequencedCustomerMessage:boolean};
export const emotionLabels:Record<EmotionCode,string>={joy:'喜悦',sadness:'悲伤',anger:'愤怒',fear:'恐惧',disgust:'厌恶',surprise:'惊讶',neutral:'中性'};
const emotionTones={平静:'calm',开心:'joy',焦虑:'anxiety',愤怒:'anger',悲伤:'sadness',失望:'disappointment',疑惑:'confusion',喜悦:'joy'} as const;
export type EmotionTone=typeof emotionTones[keyof typeof emotionTones]|'neutral';
function emotionDisplay(label:string):{label:string;tone:EmotionTone}{
 const key=label.trim();
 return {label,tone:Object.hasOwn(emotionTones,key)?emotionTones[key as keyof typeof emotionTones]:'neutral'};
}
export function matchesEmotionScope(value:EmotionClassification|null|undefined,scope:EmotionScope):boolean{
 const reference=scope.reference;
 const bindingMatches=Boolean(value&&value.schema_version===1&&value.request_id&&scope.profileId&&scope.conversationId&&
  value.customer_id===scope.customerId&&value.profile_id===scope.profileId&&value.conversation_id===scope.conversationId&&
  !scope.hasUnsequencedCustomerMessage&&Number.isSafeInteger(scope.latestCustomerSeq)&&Number(scope.latestCustomerSeq)>0&&
  scope.latestCustomerKey&&value.through_message_key===scope.latestCustomerKey&&value.through_message_seq===scope.latestCustomerSeq);
 if(value?.source==='harness_business_api')return bindingMatches&&value.persistence_status==='saved'&&value.task_status==='completed';
 return Boolean(bindingMatches&&reference&&value&&reference.request_id===value.request_id&&
  reference.input_sha256===value.input_sha256&&reference.prompt_version===value.prompt_version&&reference.view_sha256===value.view_sha256&&
  reference.target_message_ids.length>0&&JSON.stringify(reference.target_message_ids)===JSON.stringify(value.target_message_ids));
}
export function resolveCurrentEmotion(value:EmotionClassification|null|undefined,scope:EmotionScope):{label:string;tone:EmotionTone}{
 if(value?.source==='harness_business_api')return emotionDisplay(matchesEmotionScope(value,scope)&&value.summary?.text?.trim()?value.summary.text:'—');
 const code=value?.result?.primary_emotion;
 return emotionDisplay(matchesEmotionScope(value,scope)&&value?.task_status==='completed'&&value.result?.status==='classified'&&
  code&&Object.hasOwn(emotionLabels,code)?emotionLabels[code]:'—');
}

import {stageIndexFromScore} from './view-model';
import type {AnalysisPreview} from './analysis-preview';

type ScoreSnapshot={profile_id:string;analysis_status:string;analysis_revision?:number|null;
 current_round_score?:number|null;current_stage?:string|null;score_commit_revision?:number|null;
 score_update_status?:'updated'|'pending'|'not_updated';business_score_binding?:{request_id?:string}|null;
 current_score_binding?:{request_id?:string}|null};
type ConfirmedScore={score:number;stageIndex:number;revision:number;historical?:boolean;
 preview?:{requestId:string;persistence:'pending'|'saved'|'failed';initialStage?:string|null}};

function record(value:unknown):Record<string,unknown>|null{
 return value&&typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:null;
}

/** A saved label needs the original request's receipt and the independent score/stage readback. */
function previewScoreSaved(preview:AnalysisPreview,score:number,stage:string):boolean{
 const receipt=record(preview.receipt),readback=record(receipt?.readback),context=record(readback?.sync_context),binding=preview.binding;
 return preview.persistence_status==='saved'&&receipt?.persistence_status==='saved'&&
  ['customer_id','profile_id','conversation_id','request_id','through_message_key','through_message_seq']
   .every(key=>receipt?.[key]===binding[key as keyof typeof binding])&&
  readback?.profile_id===binding.profile_id&&readback?.current_round_score===score&&readback?.current_stage===stage&&
  context?.profile_id===binding.profile_id&&context?.conversation_id===binding.conversation_id&&
  context?.through_message_key===binding.through_message_key&&context?.analysis_revision===binding.analysis_revision+1;
}

/** The caller first verifies all mutable identity boundaries with currentAnalysisPreview. */
export function previewTargetScore(preview:AnalysisPreview|null|undefined):ConfirmedScore|null{
 if(!preview||!preview.binding.request_id||!preview.ready_at||!['pending','saving','saved','failed'].includes(preview.persistence_status))return null;
 const score=preview.analysis.current_round_score,stage=preview.stage_assessment?.current_stage;
 const match=/^LV([1-5])$/i.exec(stage||'');
 if(typeof score!=='number'||!Number.isFinite(score)||score<0||score>100||!match)return null;
 const stageIndex=Number(match[1])-1,revision=preview.binding.analysis_revision;
 if(stageIndexFromScore(score)!==stageIndex||!Number.isInteger(revision)||revision<0)return null;
 const initialStage=preview.stage_assessment?.initial_stage;
 return {score,stageIndex,revision,preview:{requestId:preview.binding.request_id,
  persistence:previewScoreSaved(preview,score,`LV${stageIndex+1}`)?'saved':preview.persistence_status==='failed'?'failed':'pending',
  initialStage:initialStage&&/^LV[1-5]$/i.test(initialStage)?initialStage:null}};
}

/** Only a matching committed revision can supply the formal score/stage pair. */
export function confirmedTargetScore(snapshot:ScoreSnapshot|null|undefined,
 profileId:string|null|undefined,committedRevision:number|null|undefined,readsVerified:boolean):ConfirmedScore|null{
 if(!readsVerified||!snapshot||!['READY','STALE'].includes(snapshot.analysis_status))return null;
 const score=snapshot.current_round_score;
 const stage=/^LV([1-5])$/i.exec(snapshot.current_stage||'');
 if(typeof score!=='number'||!Number.isFinite(score)||score<0||score>100||!stage)return null;
 if(typeof committedRevision!=='number'||committedRevision<1||snapshot.analysis_revision!==committedRevision)return null;
 if(profileId&&snapshot.profile_id!==profileId)return null;
 const stageIndex=Number(stage[1])-1;
 if(stageIndexFromScore(score)!==stageIndex)return null;
 if(snapshot.score_update_status!==undefined){
  const saved=snapshot.score_commit_revision;
  if(typeof saved!=='number'||!Number.isInteger(saved)||saved<1||saved>committedRevision)return null;
  const updated=snapshot.score_update_status==='updated';
  if(updated&&(!snapshot.business_score_binding?.request_id||
   snapshot.business_score_binding.request_id!==snapshot.current_score_binding?.request_id))return null;
  return {score,stageIndex,revision:saved,historical:!updated};
 }
 return {score,stageIndex,revision:committedRevision};
}

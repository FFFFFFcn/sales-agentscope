import {describe,expect,it} from 'vitest';
import {businessReplyState,currentGeneratedReply,replyRevisionRegressed,type BusinessReplyProgress} from './business-reply-state';
const scope={customerId:'17',conversationId:'c17',controlVersion:2,latestCustomerSeq:3,lastMessageSeq:3};
function progress():BusinessReplyProgress{return {
 reply_workflow_version:'reply-execution-v1',reply:{customer_id:'17',conversation_id:'c17',request_id:'r3',input_revision:3,
  through_seq:3,control_version:2,phase:'suggested',active:false,local_visible:false,business_synced:false,score_submission:'review',reason_code:null,retry_after_ms:null},
 generated_reply:{customer_id:'17',conversation_id:'c17',request_id:'r3',input_revision:3,through_seq:3,control_version:2,
  text:'这是本轮完整建议',covered_customer_message_ids:['m3']},
 target_chatflow:{request_id:'old',status:'needs_review'},processing_issue:'analysis_failed',
};}
describe('独立建议与输入版本',()=>{
 it('正常生成建议可读取，历史review和分析保存问题不否决正文',()=>{
  const value=progress();expect(currentGeneratedReply(value,scope)?.text).toBe('这是本轮完整建议');
  for(const phase of ['processing','generating','ready','syncing'] as const){
   value.reply={...value.reply!,phase,active:true};
   expect(businessReplyState('customer',value,false,scope)).toEqual({waiting:true,notice:''});
  }
 });
 it('没生成或实际故障不造回复，也不要求客户重发或审核',()=>{
  const value=progress();value.generated_reply=null;
  for(const phase of ['failed','superseded','suggested','visible'] as const){
   value.reply={...value.reply!,phase,active:false,reason_code:'model_error'};
   expect(currentGeneratedReply(value,scope)).toBeNull();
   expect(businessReplyState('customer',value,false,scope)).toEqual({waiting:false,notice:''});
  }
 });
 it.each([{customer_id:'18'},{conversation_id:'c18'},{request_id:'old'},{input_revision:2},{control_version:1},{through_seq:2}])('拒绝越界或旧版本建议 %o',change=>{
  const value=progress();Object.assign(value.generated_reply!,change);
  expect(currentGeneratedReply(value,scope)).toBeNull();
 });
 it('客户追加输入后旧建议不显示，重复读取不回退，乱序结果不覆盖新输入版本',()=>{
  const old=progress(),next=progress();next.reply!.input_revision=4;next.reply!.request_id='r4';
  next.generated_reply={...next.generated_reply!,input_revision:4,request_id:'r4'};
  expect(currentGeneratedReply(old,{...scope,latestCustomerSeq:5,lastMessageSeq:5})).toBeNull();
  expect(replyRevisionRegressed(old,next)).toBe(true);
  expect(replyRevisionRegressed(next,next)).toBe(false);
  expect(replyRevisionRegressed({...next,generated_reply:null},next)).toBe(true);
  expect(replyRevisionRegressed({...next,reply:{...next.reply!,request_id:'other'}},next)).toBe(true);
 });
});

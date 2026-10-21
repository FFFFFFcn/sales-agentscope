import {describe,it,expect} from 'vitest';
import {currentWorkSummary,workSummaryDeliveryStatus,workRuntimeSteps,type WorkSummary,type WorkSummaryScope} from './work-summary';

const scope:WorkSummaryScope={verified:true,customerId:'414',conversationId:'412',profileId:'483',messageKey:'m6',messageSeq:6,
 controlVersion:2,businessControlVersion:2,targetId:'t1',requestId:'r6',analysisRevision:4};
const summary:WorkSummary={binding:{customer_id:'414',conversation_id:'412',profile_id:'483',request_id:'r6',through_message_key:'m6',
 through_message_seq:6,control_version:2,business_control_version:2,target_id:'t1',analysis_revision:3},phase:'visible',customer_message:'这个药多少钱？',
 intent:'询价',summary:'客户询价，属于一般咨询。',decisions:[],action_suggestion:null,persistence_status:'saved',delivery_status:'confirmed'};

describe('当前客户工作摘要',()=>{
 it('正式回复推进消息水位且本轮保存升版后，仍可查看原客户消息的依据',()=>{
  expect(currentWorkSummary(summary,scope)).toBe(summary);
 });
 it.each([
  {customerId:'415'},{conversationId:'413'},{profileId:'484'},{messageKey:'m8',messageSeq:8},
  {controlVersion:3},{businessControlVersion:3},{targetId:'t2'},{requestId:'r8'},
  {analysisRevision:5},{analysisRevision:2},{verified:false},{hasUnsequencedMessage:true},
  {messageKey:null},{messageSeq:0},{profileId:null},{requestId:null},{targetId:null},
 ])('身份、轮次或读取状态变化时不显示旧结论 %j',change=>{
  expect(currentWorkSummary(summary,{...scope,...change})).toBeNull();
 });
 it('保存失败后保留同轮已生成的依据，不宣称已保存或已同步',()=>{
  const failed={...summary,phase:'review',persistence_status:'failed',delivery_status:'pending'};
  expect(currentWorkSummary(failed,{...scope,analysisRevision:3})).toBe(failed);
  expect(workSummaryDeliveryStatus(failed.delivery_status)).toBe('待确认');
  expect(workSummaryDeliveryStatus('not_sent')).toBe('未发送');
 });
 it('未保存的旧版本不能借用保存后的版本容差',()=>{
  expect(currentWorkSummary({...summary,persistence_status:'pending'},scope)).toBeNull();
 });
});

it('缺失、重复或未知阶段状态保持暂无记录，不从已发送状态补造阶段',()=>{
 expect(workRuntimeSteps(summary).map(step=>step.status)).toEqual(Array(4).fill('not_recorded'));
 const value={...summary,runtime_steps:[{id:'received',label:'旧标题',status:'completed',at:'invalid'},
 {id:'summary',label:'汇总结果',status:'completed',at:null},{id:'summary',label:'汇总结果',status:'failed',at:null},
 {id:'delivery',label:'回复同步',status:'unknown',at:null}]} as unknown as WorkSummary;
 expect(workRuntimeSteps(value)).toEqual([
 {id:'received',label:'接收消息',status:'completed',at:null},
 {id:'analysis',label:'分析与接待',status:'not_recorded',at:null},
 {id:'summary',label:'汇总结果',status:'not_recorded',at:null},
 {id:'delivery',label:'回复同步',status:'not_recorded',at:null},
 ]);
});

import {describe,expect,it} from 'vitest';
import {activeResultReconciliation,businessReplyState,type BusinessProcessingIssue,type BusinessReplyLifecycle,type BusinessResultReconciliation} from './business-reply-state';

const scope={customerId:'17',conversationId:'29',latestCustomerSeq:3,controlVersion:1};
function lifecycle(values:Partial<BusinessReplyLifecycle>={}):BusinessReplyLifecycle{
 return {customer_id:'17',conversation_id:'29',request_id:'request-1',through_seq:3,
  control_version:1,phase:'processing',active:true,reason_code:null,retry_after_ms:null,
  local_visible:false,business_synced:false,score_submission:'not_applicable',...values};
}
const state=(values:Partial<BusinessReplyLifecycle>)=>businessReplyState('customer',{reply:lifecycle(values)},false,scope);

describe('业务会话回复状态',()=>{
 it('人工建议完成后无需等待投递或业务消息同步',()=>{
  expect(state({phase:'suggested',active:false,local_visible:false,business_synced:false})).toEqual({waiting:false,notice:''});
 });
 it('本地保存终态不会声称需要上游业务同步',()=>{
  expect(state({phase:'visible',active:false,local_visible:true,delivery_scope:'local',local_persisted:true,business_synced:false})).toEqual({waiting:false,notice:''});
  expect(state({phase:'visible',active:false,local_visible:true,business_synced:false}).notice).toBe('回复已显示，业务消息仍待同步');
 });
 it('历史模型失败保留内部诊断但不要求客户重发',()=>{
  expect(businessReplyState('customer',{reply:lifecycle({phase:'review',active:false,reason_code:'model_error'}),reply_error:'模型服务返回 401'},false,scope)).toEqual({waiting:false,notice:'回复生成失败'});
 });
 it('欢迎语后没有客户消息时保持安静，初始化不能显示输入状态',()=>{
  for(const phase of ['collecting','processing','queued'] as const){
   for(const role of ['ai',undefined]){
    expect(businessReplyState(role,{reply:lifecycle({phase,through_seq:0})},false,
     {...scope,latestCustomerSeq:0})).toEqual({waiting:false,notice:''});
   }
  }
  expect(businessReplyState('ai',{processing_issue:'analysis_failed'},true,
   {...scope,latestCustomerSeq:0})).toEqual({waiting:false,notice:''});
 });
 it('未回复的客户消息及旧分析字段不能证明任务活跃',()=>{
  expect(businessReplyState('customer',{processing_issue:null})).toEqual({waiting:false,notice:'本轮回复状态待确认'});
  expect(businessReplyState('customer',null).waiting).toBe(false);
  expect(businessReplyState('customer',{reply:lifecycle()},true)).toEqual({
   waiting:false,notice:'回复状态暂时无法确认，请稍后刷新',
  });
 });
 it('仅匹配当前客户、会话和消息范围且服务器确认活跃的处理显示输入',()=>{
  for(const phase of ['collecting','processing','queued'] as const){
   expect(state({phase}).waiting).toBe(true);
   expect(state({phase,active:false}).waiting).toBe(false);
  }
  for(const mismatch of [{customer_id:'18'},{conversation_id:'30'},{through_seq:2},{control_version:2}]){
   expect(state(mismatch)).toEqual({waiting:false,notice:'本轮回复状态待确认'});
  }
  expect(state({through_seq:5}).waiting).toBe(true);
  // Local advisor messages awaiting synchronization may appear after a newer customer input.
  expect(businessReplyState('ai',{reply:lifecycle()},false,scope).waiting).toBe(true);
 });
 it('终态停止输入，自动重试提示需要真实调度证据',()=>{
  for(const phase of ['review','cancelled','idle','unknown','retry_wait'] as const){
   const result=state({phase,active:false});
   expect(result.waiting).toBe(false);expect(result.notice).not.toBe('');
   expect(result.notice).not.toContain('自动重试');
  }
  expect(state({phase:'retry_wait',active:true,retry_after_ms:1000})).toEqual({
   waiting:false,notice:'回复处理暂时失败，已安排自动重试',
  });
 });
 it('旧轮待核对会阻止新客户输入，空闲回复任务不会掩盖阻塞',()=>{
  expect(businessReplyState('customer',{processing_issue:null,
   target_chatflow:{request_id:'failed-4',status:'needs_review'},
   reply:lifecycle({phase:'idle',active:false,through_seq:4})},false,{...scope,latestCustomerSeq:5}))
   .toEqual({waiting:false,notice:'工作流结果待核对，自动分析已暂停'});
  expect(businessReplyState('customer',{target_chatflow:{request_id:'failed-4',status:'needs_review'},
   reply:lifecycle({customer_id:'18'})},false,scope).notice).toBe('本轮回复状态待确认');
 });
 it('原结果核对只接受当前原请求的真实活跃投影，客户侧仍只等待回复',()=>{
  const result:BusinessResultReconciliation={active:true,request_id:'original-1',customer_id:'17',
   conversation_id:'29',through_seq:3,control_version:1,state:'waiting',reason_code:'original_run_running'};
  const progress={target_chatflow:{request_id:'original-1',status:'needs_review'},
   reply:lifecycle({request_id:null,phase:'idle',active:false}),result_reconciliation:result};
  for(const phase of ['waiting','checking','ready'] as const){
   const current={...progress,result_reconciliation:{...result,state:phase}};
   expect(activeResultReconciliation(current,scope)?.state).toBe(phase);
   expect(businessReplyState('customer',current,false,scope)).toEqual({waiting:true,notice:''});
  }
  for(const change of [{active:false},{customer_id:'18'},{conversation_id:'old'},
   {control_version:2},{request_id:'other'},{through_seq:2},{through_seq:3.5},{state:'review'}]){
   const current={...progress,result_reconciliation:{...result,...change}} as typeof progress;
   expect(activeResultReconciliation(current,scope)).toBeNull();
   expect(businessReplyState('customer',current,false,scope).waiting).toBe(false);
  }
  expect(activeResultReconciliation(progress,undefined)).toBeNull();
  expect(activeResultReconciliation(progress,{...scope,controlVersion:undefined})).toBeNull();
  expect(activeResultReconciliation(progress,{...scope,lastMessageSeq:2})).toBeNull();
  expect(activeResultReconciliation({...progress,reply:lifecycle({request_id:'other'})},scope)).toBeNull();
  expect(activeResultReconciliation({...progress,target_chatflow:{request_id:'original-1',status:'completed'}},scope)).toBeNull();
  expect(businessReplyState('customer',{...progress,result_reconciliation:null},false,scope))
   .toEqual({waiting:false,notice:'工作流结果待核对，自动分析已暂停'});
  expect(businessReplyState('customer',progress,true,scope).waiting).toBe(false);
 });
 it('非活跃排队显示真实队列状态，不伪装输入或丢成待确认',()=>{
  expect(state({phase:'queued',active:false})).toEqual({
   waiting:false,notice:'回复已排队，等待处理',
  });
  expect(state({phase:'queued',active:false,customer_id:'18'})).toEqual({
   waiting:false,notice:'本轮回复状态待确认',
  });
 });
 it('重试等待的真实倒计时不依赖活跃运行租约',()=>{
  for(const retry_after_ms of [1000,0]){
   expect(state({phase:'retry_wait',active:false,retry_after_ms})).toEqual({
    waiting:false,notice:'回复处理暂时失败，已安排自动重试',
   });
  }
  expect(state({phase:'retry_wait',active:false,retry_after_ms:null})).toEqual({
   waiting:false,notice:'回复处理暂时失败，请稍后核对',
  });
  expect(state({phase:'retry_wait',active:false,retry_after_ms:1000,conversation_id:'30'}).notice)
   .not.toContain('自动重试');
 });
 it('读取失败没有已知消息范围，仍须先隔离客户会话和控制版本',()=>{
  const unavailable={phase:'unknown',active:false,through_seq:0,
   reason_code:'status_unavailable'} as const;
  expect(state(unavailable)).toEqual({
   waiting:false,notice:'回复状态暂时无法确认，请稍后刷新',
  });
  for(const mismatch of [{customer_id:'18'},{conversation_id:'30'},{control_version:2}]){
   expect(state({...unavailable,...mismatch})).toEqual({
    waiting:false,notice:'本轮回复状态待确认',
   });
  }
  expect(businessReplyState('ai',{reply:lifecycle({...unavailable,customer_id:'18'})},false,scope))
   .toEqual({waiting:false,notice:''});
 });
 it('已显示回复、业务同步和正式评分提交分别呈现且不重新等待回复',()=>{
  const reply=lifecycle({phase:'visible',active:false,local_visible:true,score_submission:'review'});
  expect(businessReplyState('ai',{reply},false,scope)).toEqual({waiting:false,notice:'回复已显示，业务消息仍待同步'});
  reply.business_synced=true;
  expect(businessReplyState('ai',{reply},false,scope)).toEqual({waiting:false,notice:'回复已显示，销售分析提交需要核对'});
  reply.score_submission='pending';
  expect(businessReplyState('ai',{reply},false,scope).notice).toContain('仍待提交');
  reply.score_submission='committed';
  expect(businessReplyState('ai',{reply},false,scope)).toEqual({waiting:false,notice:''});
 });
 it('读取失败、媒体不可读及同步受阻都不能伪装输入或承诺人工动作',()=>{
  for(const issue of ['analysis_failed','customer_media_unreadable','visible_message_sync_pending',
   'visible_message_sync_conflict','visible_message_order_conflict'] as BusinessProcessingIssue[]){
   const result=businessReplyState('customer',{processing_issue:issue});
   expect(result.waiting).toBe(false);expect(result.notice).not.toBe('');
   expect(result.notice).not.toContain('自动重试');expect(result.notice).not.toContain('等待顾问回复');
  }
 });
 it('保留面板初始化和迁移缺口提示',()=>{
  expect(businessReplyState('customer',{processing_issue:'missing_initialization',
   score_status:'pending',score_pending_reason:'missing_initialization'})).toEqual({
   waiting:false,notice:'销售分析待初始化，初始化确认后自动恢复',
  });
  expect(businessReplyState('customer',{processing_issue:'migration_required'})).toEqual({
   waiting:false,notice:'销售分析基线待核对，核对后自动恢复',
  });
 });
 it('其他客户的旧失败不污染已回复或空会话',()=>{
  for(const role of ['ai','human',undefined])
   expect(businessReplyState(role,{processing_issue:'analysis_failed'},true)).toEqual({waiting:false,notice:''});
 });
});

 it('does not infer a local reply task from upstream business data',()=>{
  expect(businessReplyState('customer',{execution_owner:'upstream'})).toEqual({waiting:false,notice:''});
  expect(businessReplyState('customer',{execution_owner:'upstream'},true).notice).toBeTruthy();
 });

import {describe,expect,it} from 'vitest';
import {confirmedTargetScore,previewTargetScore} from './target-score-display';
import {currentAnalysisPreview,type AnalysisPreview} from './analysis-preview';
import {employeeScope} from './human-outbox';

const snapshot={profile_id:'301',analysis_status:'READY',analysis_revision:2,current_round_score:61,current_stage:'LV4'};
describe('复购目标正式积分',()=>{
 it('确认同一修订的分数与阶段，包括有效的 0 分',()=>{
  expect(confirmedTargetScore(snapshot,'301',2,true)).toEqual({score:61,stageIndex:3,revision:2});
  expect(confirmedTargetScore({...snapshot,current_round_score:0,current_stage:'LV1'},'301',2,true)?.score).toBe(0);
 });
 it('待分析仍可保留已确认修订，候选修订不能覆盖正式结果',()=>{
  expect(confirmedTargetScore({...snapshot,analysis_status:'STALE'},'301',2,true)?.score).toBe(61);
  expect(confirmedTargetScore({...snapshot,analysis_revision:3,current_round_score:71},'301',2,true)).toBeNull();
 });
 it('保留轮次扣分的小数，不在显示时取整或提前升级',()=>{
  expect(confirmedTargetScore({...snapshot,current_round_score:59.5,current_stage:'LV3'},'301',2,true))
   .toEqual({score:59.5,stageIndex:2,revision:2});
  expect(confirmedTargetScore({...snapshot,current_round_score:60.5,current_stage:'LV3'},'301',2,true)?.stageIndex).toBe(2);
  expect(confirmedTargetScore({...snapshot,current_round_score:60.5,current_stage:'LV4'},'301',2,true)).toBeNull();
  for(const score of [NaN,Infinity,-Infinity,-0.5,100.5])
   expect(confirmedTargetScore({...snapshot,current_round_score:score},'301',2,true)).toBeNull();
 });
 it('读取未核实、空分数、跨画像、阶段不匹配都不显示为 0',()=>{
  expect(confirmedTargetScore(snapshot,'301',2,false)).toBeNull();
  expect(confirmedTargetScore({...snapshot,current_round_score:null},'301',2,true)).toBeNull();
  expect(confirmedTargetScore(snapshot,'302',2,true)).toBeNull();
  expect(confirmedTargetScore({...snapshot,current_stage:'LV2'},'301',2,true)).toBeNull();
  expect(confirmedTargetScore(snapshot,'301',null,true)).toBeNull();
 });
 it('新报告不能把旧累计分或尚未提交的候选标成本轮更新',()=>{
  const old={...snapshot,analysis_revision:3,score_commit_revision:2,score_update_status:'not_updated' as const,
   business_score_binding:{request_id:'old'}};
  expect(confirmedTargetScore(old,'301',3,true)).toEqual({score:61,stageIndex:3,revision:2,historical:true});
  expect(confirmedTargetScore({...old,score_update_status:'pending',current_score_binding:{request_id:'new'}},'301',3,true)?.historical).toBe(true);
  expect(confirmedTargetScore({...old,score_update_status:'updated',current_score_binding:{request_id:'new'}},'301',3,true)).toBeNull();
  expect(confirmedTargetScore({...old,score_update_status:'updated',score_commit_revision:3,current_score_binding:{request_id:'old'}},'301',3,true)?.historical).toBe(false);
 });
});

const preview=():AnalysisPreview=>({binding:{customer_id:'1',profile_id:'301',conversation_id:'c',request_id:'r',
 target_id:'t',target_snapshot_key:'tk',through_message_key:'m',through_message_seq:4,control_version:1,business_control_version:1,analysis_revision:2},
 analysis:{current_round_score:21},stage_assessment:{initial_stage:'LV1',current_stage:'LV2'},persistence_status:'pending',ready_at:'2026-10-19T00:00:00Z'});
describe('本轮即时积分显示',()=>{
 it('计分完成立即显示原请求结果，待保存状态保持明确',()=>{
  expect(previewTargetScore(preview())).toEqual({score:21,stageIndex:1,revision:2,
   preview:{requestId:'r',persistence:'pending',initialStage:'LV1'}});
 });
 it('没有有效计分或阶段时保留正式积分，包括缺分数、空分数与不匹配阶段',()=>{
  const saved=confirmedTargetScore(snapshot,'301',2,true),p=preview();
  for(const value of [undefined,null,NaN,Infinity,-1,101]){
   p.analysis.current_round_score=value;
   expect(previewTargetScore(p)??saved).toEqual(saved);
  }
  p.analysis.current_round_score=21;p.stage_assessment=undefined;expect(previewTargetScore(p)??saved).toEqual(saved);
  p.stage_assessment={current_stage:'LV4'};expect(previewTargetScore(p)??saved).toEqual(saved);
 });
 it('零分与扣分小数是有效即时结果，不继续显示上一轮较高分数',()=>{
  const p=preview();p.analysis.current_round_score=0;p.stage_assessment!.current_stage='LV1';expect(previewTargetScore(p)?.score).toBe(0);
  p.analysis.current_round_score=59.5;p.stage_assessment!.current_stage='LV3';expect(previewTargetScore(p)?.score).toBe(59.5);
 });
 it('保存失败仍显示真实计算结果并标为失败',()=>{
  const p=preview();p.persistence_status='failed';expect(previewTargetScore(p)?.preview?.persistence).toBe('failed');
 });
 it('saved或任意回执不能单独把即时积分称为业务已保存',()=>{
  const p=preview();p.persistence_status='saved';expect(previewTargetScore(p)?.preview?.persistence).toBe('pending');
  p.receipt={request_id:'r'};expect(previewTargetScore(p)?.preview?.persistence).toBe('pending');
  const receipt={...p.binding,persistence_status:'saved',readback:{profile_id:'301',current_round_score:21,current_stage:'LV2',
   sync_context:{profile_id:'301',conversation_id:'c',through_message_key:'m',analysis_revision:3}}};
  p.receipt=receipt;expect(previewTargetScore(p)?.preview?.persistence).toBe('saved');
  for(const key of ['customer_id','profile_id','conversation_id','request_id','through_message_key','through_message_seq']){
   p.receipt={...receipt,[key]:'other'};expect(previewTargetScore(p)?.preview?.persistence).toBe('pending');
  }
  p.receipt={...receipt,readback:{...receipt.readback,current_round_score:61}};
  expect(previewTargetScore(p)?.preview?.persistence).toBe('pending');
  p.receipt={...receipt,readback:{...receipt.readback,current_stage:'LV4'}};
  expect(previewTargetScore(p)?.preview?.persistence).toBe('pending');
 });
 it('通过现有预览校验后才显示，客户切换或消息推进立即回退到正式结果',()=>{
  const identity={user_id:'4',enterprise_id:'2',connection_id:'a'},p=preview(),e={identity,preview:p};
  const scope={scope:employeeScope(identity),customerId:'1',profileId:'301',conversationId:'c',targetId:'t',targetKey:'tk',
   messageKey:'m',messageSeq:4,controlVersion:1,localControlVersion:1,revision:2};
  expect(previewTargetScore(currentAnalysisPreview(e,scope))?.score).toBe(21);
  const saved=confirmedTargetScore(snapshot,'301',2,true);
  expect(previewTargetScore(currentAnalysisPreview(e,{...scope,customerId:'2'}))??saved).toEqual(saved);
  expect(previewTargetScore(currentAnalysisPreview(e,{...scope,messageKey:'new',messageSeq:6}))??saved).toEqual(saved);
 });
});

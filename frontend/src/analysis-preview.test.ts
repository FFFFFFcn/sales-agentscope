import {describe,it,expect} from 'vitest';
import {currentAnalysisPreview,previewSaveLabel,previewDynamics,type PreviewEnvelope,type PreviewScope} from './analysis-preview';
import {employeeScope} from './human-outbox';
const identity={user_id:'4',enterprise_id:'2',connection_id:'a'};
const scope:PreviewScope={scope:employeeScope(identity),customerId:'1',profileId:'p',conversationId:'c',targetId:'t',targetKey:'tk',messageKey:'m',messageSeq:2,controlVersion:1,revision:4};
const envelope=():PreviewEnvelope=>({identity,preview:{binding:{customer_id:'1',profile_id:'p',conversation_id:'c',request_id:'r',target_id:'t',target_snapshot_key:'tk',through_message_key:'m',through_message_seq:2,control_version:8,business_control_version:1,analysis_revision:4},analysis:{intent:'了解用药',purchase_intent_score:60},persistence_status:'pending',ready_at:'2026-10-16T00:00:00Z'}});
describe('即时分析身份与保存状态',()=>{
 it('真实本轮结果不等保存即可显示',()=>expect(currentAnalysisPreview(envelope(),scope)?.analysis.purchase_intent_score).toBe(60));
 for(const [key,value] of Object.entries({scope:'other',customerId:'2',profileId:'p2',conversationId:'c2',targetId:'t2',targetKey:'tk2',messageKey:'m2',messageSeq:3,controlVersion:2,revision:6}))
  it(`拒绝不匹配的 ${key}`,()=>expect(currentAnalysisPreview(envelope(),{...scope,[key]:value})).toBeNull());
 it('更换账号拒绝缓存',()=>{const e=envelope();e.identity={...identity,user_id:'5'};expect(currentAnalysisPreview(e,scope)).toBeNull();});
 it('保存失败仍可显示分析并标明失败',()=>{const e=envelope();e.preview!.persistence_status='failed';expect(currentAnalysisPreview(e,scope)).toBeTruthy();expect(previewSaveLabel(e.preview!)).toContain('保存失败');});
 it('回执与saved状态同时存在才称保存成功',()=>{const e=envelope();e.preview!.persistence_status='saved';expect(previewSaveLabel(e.preview!)).not.toBe('分析已保存');e.preview!.receipt={request_id:'r'};expect(previewSaveLabel(e.preview!)).toBe('分析已保存');});
});
it('无目标key时按完整商品目标核验，目标版本变化即失效',()=>{
 const e=envelope(),target={repurchase_target_id:'t',version_no:2,core_product_id:'p1',cycle_product_id:'p1',products:[{product_id:'p1',name:'产品',specification:'一盒'}]};
 e.preview!.binding.target=target;delete e.preview!.binding.target_snapshot_key;
 const s={...scope,targetKey:null,target};expect(currentAnalysisPreview(e,s)).toBeTruthy();
 expect(currentAnalysisPreview(e,{...s,target:{...target,version_no:3}})).toBeNull();
 expect(currentAnalysisPreview(e,{...s,target:{...target,products:[{product_id:'p1',name:'产品',specification:'两盒'}]}})).toBeNull();
});

it('即时积分由专门预览显示，不合并覆盖业务事实或正式阶段',()=>{
 const e=envelope();Object.assign(e.preview!.analysis,{current_round_score:99,current_stage:'LV5',name:'不应覆盖'});
 expect(previewDynamics(e.preview!)).toEqual({customer_states:[],concern:null,intent:'了解用药',ai_action_suggestion:null,purchase_intent_score:60});
});

it('计分分支尚未完成时保留未提供分数，真实计分仍受全部预览身份边界约束',()=>{
 const e=envelope();
 expect(currentAnalysisPreview(e,scope)?.analysis.current_round_score).toBeUndefined();
 e.preview!.analysis.current_round_score=21;e.preview!.stage_assessment={initial_stage:'LV1',current_stage:'LV2'};
 expect(currentAnalysisPreview(e,scope)?.analysis.current_round_score).toBe(21);
 for(const change of [{customerId:'2'},{profileId:'p2'},{conversationId:'c2'},{targetId:'t2'},{targetKey:'tk2'},
  {messageKey:'m2'},{messageSeq:3},{controlVersion:2},{localControlVersion:9},{profileVersion:99},{revision:6}])
  expect(currentAnalysisPreview(e,{...scope,...change})).toBeNull();
});

it('分别校验本地和业务控制版本及画像版本',()=>{
 const e=envelope();e.preview!.binding.profile_version=3;
 expect(currentAnalysisPreview(e,{...scope,localControlVersion:8,profileVersion:3})).toBeTruthy();
 expect(currentAnalysisPreview(e,{...scope,localControlVersion:9,profileVersion:3})).toBeNull();
 expect(currentAnalysisPreview(e,{...scope,localControlVersion:8,profileVersion:2})).toBeTruthy();
 expect(currentAnalysisPreview(e,{...scope,localControlVersion:8,profileVersion:4})).toBeNull();
});

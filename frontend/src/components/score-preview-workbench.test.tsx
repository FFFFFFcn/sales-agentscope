import {beforeEach,expect,it,vi} from 'vitest';
import {act,render,screen,waitFor} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import {api} from '../api';
import type {AnalysisPreview} from '../analysis-preview';
import type {RuntimeProgress} from '../runtime-progress';
import {TestEventSource} from '../test-support/setup';
import {HoverHintsProvider} from './HoverHints';
import BusinessPreview from './BusinessPreview';

vi.mock('../api',async original=>({...await original<object>(),api:vi.fn()}));
const request=vi.mocked(api);
beforeEach(()=>{request.mockReset();localStorage.clear();sessionStorage.clear();TestEventSource.instances=[];window.history.replaceState(null,'','/#/');});

it('业务快照未返回时独立显示本轮积分、待保存与失败状态，空分数保留正式值',async()=>{
 const identity={user_id:'2',enterprise_id:'5',connection_id:'test'};
 const messages={source_kind:'business_api',customer_id:'17',conversation_id:'c',reception_mode:'ai',control_version:1,
  business_control_version:1,last_message_seq:4,latest_customer_message:{through_message_key:'m3',through_message_seq:3},
  items:[{seq:3,message_id:'3',message_key:'m3',role:'customer',content:'是涂的吗还是吃的',message_type:1},
   {seq:4,message_id:'4',role:'ai',content:'上一轮回复',message_type:1}],local_visible:[],has_more:false,next_before_seq:null};
 const analysis={customer_id:'17',profile_id:'p',conversation_id:'c',analysis_revision:2,analyzed_through_seq:3,
  through_message_key:'m3',pending:null,execution_owner:'harness',analysis_owner:'upstream'};
 const panel={source_kind:'business_api',sources:{customer:'business_api',profile:'business_api',target:'business_api',dynamics:'business_api',orders:'business_api'},
  customer:{customer_id:'17',display_name:'积分预览验收',diseases:[]},profile:{profile_id:'p',initial_stage:'LV1',current_stage:'LV4',version_no:2},
  target:{repurchase_target_id:'t',name:'当前商品',version_no:1,core_product_id:'product',cycle_product_id:'product',products:[{product_id:'product',name:'恒古骨伤愈合剂',specification:'25ml/瓶'}]},
  orders:[],product_usage:[],customer_usage_max:{used_days:null,product_id:null},
  dynamics:{profile_id:'p',analysis_status:'READY',analysis_revision:2,current_round_score:61,current_stage:'LV4',
   sync_context:{profile_id:'p',conversation_id:'c',analysis_revision:2,through_message_key:'m3'},customer_states:[],intent:'原有分析'},
  analysis_context:{scoring_scope:'repurchase_target',repurchase_target_id:'t',target_snapshot_key:'tk',core_product_id:'product',cycle_product_id:'product',trusted_target:true,commit_ready:true,commit_blockers:[]}};
 const preview:AnalysisPreview={binding:{customer_id:'17',profile_id:'p',profile_version:2,conversation_id:'c',request_id:'original-request',
  target_id:'t',target_snapshot_key:'tk',through_message_key:'m3',through_message_seq:3,control_version:1,business_control_version:1,analysis_revision:2},
  analysis:{purchase_intent_score:20},persistence_status:'pending',ready_at:'2026-10-19T00:00:00Z'};
 let blockSnapshot=false;
 let runtime:RuntimeProgress|null=null;
 request.mockImplementation(async(path)=>{
  const url=new URL(path,'http://test');
  if(url.pathname==='/organization')return {enterprise:{name:'测试企业'},employee:{name:'测试员工'}} as any;
  if(url.pathname==='/business/identity')return identity as any;
  if(url.pathname==='/business/customers')return {identity,customers:[{customer_id:'17',display_name:'积分预览验收',reception_mode:'ai'}],total:1} as any;
  if(url.pathname.endsWith('/snapshot')){
   if(blockSnapshot)return new Promise(()=>{});
   return {identity,messages,analysis,panel} as any;
  }
  if(url.pathname.endsWith('/analysis-preview'))return {identity,preview:structuredClone(preview),runtime:structuredClone(runtime)} as any;
  return {} as any;
 });
 render(<ConfigProvider button={{autoInsertSpace:false}}><App><HoverHintsProvider><BusinessPreview strict/></HoverHintsProvider></App></ConfigProvider>);
 await waitFor(()=>expect(document.querySelector('.stage-track')?.getAttribute('aria-label'))
  .toBe('已确认阶段：意向期，积分 61 分；已更新'),{timeout:10_000});
 blockSnapshot=true;
 const refresh=()=>act(()=>{for(const source of TestEventSource.instances.filter(source=>!source.closed))source.emit('activity',{customer_id:'17',kind:'analysis_ready'});});
 preview.analysis.current_round_score=21;preview.stage_assessment={initial_stage:'LV1',current_stage:'LV2'};
 refresh();
 const pending=await screen.findByRole('img',{name:'已计算阶段：兴趣期，积分 21 分；积分已计算，待保存'});
 expect(pending.getAttribute('data-score-request-id')).toBe('original-request');
 expect(screen.queryByText('积分已计算，待保存')).toBeNull();
 expect(document.querySelector('.stage-total > [role="status"]')).toBeNull();
 expect(document.querySelector('.stage-level.current .stage-circle')?.textContent).toBe('兴趣期');
 expect(panel.dynamics.current_round_score).toBe(61);
 preview.binding.request_id='next-request';preview.binding.through_message_seq=5;preview.binding.through_message_key='new-message';
 runtime={binding:{...preview.binding},phase:'processing',revision:100,working_summary:null,runtime_steps:[]};
 refresh();await waitFor(()=>expect(screen.getByRole('img',{name:'已计算阶段：兴趣期，积分 21 分；积分已计算，待保存'})
  .getAttribute('data-score-request-id')).toBe('next-request'));
 preview.persistence_status='failed';refresh();
 await screen.findByRole('img',{name:'已计算阶段：兴趣期，积分 21 分；积分已计算，保存失败'});
 expect(screen.queryByText('积分已计算，保存失败')).toBeNull();
 expect(screen.queryByText('分析已更新，保存失败')).toBeNull();
 preview.analysis.current_round_score=null;refresh();
 await screen.findByRole('img',{name:'已确认阶段：意向期，积分 61 分；已更新'});
 preview.analysis.current_round_score=0;preview.stage_assessment.current_stage='LV1';preview.persistence_status='pending';refresh();
 await screen.findByRole('img',{name:'已计算阶段：关注期，积分 0 分；积分已计算，待保存'});
 preview.persistence_status='saved';preview.receipt={...preview.binding,persistence_status:'saved',readback:{profile_id:'p',
  current_round_score:0,current_stage:'LV1',sync_context:{profile_id:'p',conversation_id:'c',through_message_key:preview.binding.through_message_key,analysis_revision:3}}};
 refresh();await screen.findByRole('img',{name:'已确认阶段：关注期，积分 0 分；已更新'});
 expect(screen.queryByText('积分已计算，待保存')).toBeNull();
 await waitFor(()=>expect(request.mock.calls.some(([,body])=>Boolean(body))).toBe(false));
},30_000);

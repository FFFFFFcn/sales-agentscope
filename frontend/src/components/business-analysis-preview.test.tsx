import {beforeEach,describe,it,expect,vi} from 'vitest';
import {render,screen} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import BusinessPreview from './BusinessPreview';
import {HoverHintsProvider} from './HoverHints';
import {api} from '../api';
vi.mock('../api',async original=>({...await original<object>(),api:vi.fn()}));
const request=vi.mocked(api),identity={user_id:'4',enterprise_id:'2',connection_id:'a'};
const target={repurchase_target_id:'t',name:'产品目标',version_no:1,core_product_id:'p1',cycle_product_id:'p1',products:[{product_id:'p1',name:'产品',specification:'一盒'}]};
let status='pending',previewScore:number|null=60;
beforeEach(()=>{request.mockReset();sessionStorage.clear();localStorage.clear();status='pending';previewScore=60;window.history.replaceState(null,'','/#/workbench?customer_id=17');
 request.mockImplementation(async(path)=>{
  if(path.startsWith('/business/customers?'))return {identity,customers:[{customer_id:'17',display_name:'隔离客户',reception_mode:'ai'}],total:1} as any;
  if(path==='/business/identity')return identity as any;
  if(path.includes('/analysis-preview'))return {identity,preview:{binding:{customer_id:'17',profile_id:'p',profile_version:1,conversation_id:'c',request_id:'original-request',through_message_key:'m',through_message_seq:1,target_id:'t',target,business_control_version:1,control_version:1,analysis_revision:1},analysis:{concern:{type:'效果',description:'本轮效果顾虑',evidence:'担心效果'},intent:'本轮真实意图',ai_action_suggestion:'本轮真实建议',purchase_intent_score:previewScore},persistence_status:status,receipt:status==='saved'?{request_id:'original-request'}:undefined,ready_at:'2026-10-16T08:00:00Z',retry_available:status==='failed'}} as any;
  if(path.includes('/snapshot'))return {identity,messages:{customer_id:'17',conversation_id:'c',reception_mode:'ai',control_version:1,business_control_version:1,last_message_seq:1,items:[{seq:1,message_id:'m',message_key:'m',role:'customer',content:'担心效果',message_type:1}],local_visible:[],has_more:false,next_before_seq:null,latest_customer_message:{through_message_key:'m',through_message_seq:1}},analysis:{customer_id:'17',profile_id:'p',conversation_id:'c',analysis_revision:1,analyzed_through_seq:0,pending:null,execution_owner:'harness',analysis_owner:'upstream',full_analysis:{persistence_status:status},reply:{active:false}},panel:{source_kind:'business_api',sources:{dynamics:'business_api'},customer:{customer_id:'17',display_name:'隔离客户'},profile:{profile_id:'p',version_no:1},target,orders:[],product_usage:[],customer_usage_max:{used_days:null,product_id:null},dynamics:{profile_id:'p',analysis_status:'STALE',analysis_revision:1,concern:{description:'旧顾虑'},intent:'旧意图'},analysis_context:{repurchase_target_id:'t',target_snapshot_key:null}}} as any;
  return {} as any;
 });
});
const mount=()=>render(<ConfigProvider button={{autoInsertSpace:false}}><App><HoverHintsProvider><BusinessPreview strict/></HoverHintsProvider></App></ConfigProvider>);
describe('真实面板快速结果',()=>{
 it.each(['pending','saving','failed'])('状态为 %s 时直接显示实时分析结果',async value=>{
  status=value;mount();expect(await screen.findByText('本轮真实意图')).toBeTruthy();expect(screen.getByText('本轮效果顾虑')).toBeTruthy();expect(screen.queryByText('旧意图')).toBeNull();
  expect(document.querySelector('.intel-scroll')?.firstElementChild).toBe(document.querySelector('.customer-card'));
  expect(screen.queryByText('分析已更新，待保存')).toBeNull();expect(screen.queryByText('分析已更新，保存失败')).toBeNull();
 });
 it.each([0,50,100,null])('保存后的预览购买意向 %s 同时用于复购率',async score=>{
  previewScore=score;status='saved';mount();await screen.findByText('本轮真实意图');
  const expected=score===null?'未评分':`${score}%`;
  const purchase=screen.getByLabelText('购买意向度'),repurchase=screen.getByLabelText('预计复购率');
  expect(purchase.querySelector('.metric-reading')?.textContent).toBe(expected);
  expect(repurchase.querySelector('.metric-reading')?.textContent).toBe(expected);
  expect(repurchase.className).toBe(purchase.className);
  expect(document.querySelector('.analysis-save-status')).toBeNull();
  expect(screen.queryByText('分析已保存')).toBeNull();
 });
 it('保存前两张指标卡同步显示预览值',async()=>{
  previewScore=50;mount();await screen.findByText('本轮真实意图');
  for(const label of ['购买意向度','预计复购率'])
   expect(screen.getByLabelText(label).querySelector('.metric-reading')?.textContent).toBe('50%');
 });
 it.each(['pending','saving','failed'])('已产生空分值的预览在 %s 保存状态显示未评分',async value=>{
  previewScore=null;status=value;mount();await screen.findByText('本轮真实意图');
  for(const label of ['购买意向度','预计复购率']){
   const metric=screen.getByLabelText(label);
   expect(metric.querySelector('.metric-reading')?.textContent).toBe('未评分');
   expect(metric.getAttribute('aria-busy')).toBe('false');
  }
 });
});

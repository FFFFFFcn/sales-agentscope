import {beforeAll,afterAll,beforeEach,describe,it,expect,vi} from 'vitest';
import {render,screen,fireEvent,waitFor,within,configure,act} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import {api} from '../api';
import type {WorkSummary} from '../work-summary';
import BusinessPreview from './BusinessPreview';
import {HoverHintsProvider} from './HoverHints';
import {TestEventSource} from '../test-support/setup';
import type {RuntimeProgress} from '../runtime-progress';

vi.mock('../api',async original=>({...await original<object>(),api:vi.fn()}));
const request=vi.mocked(api),identity={user_id:'4',enterprise_id:'2',connection_id:'summary-test'};
const target={repurchase_target_id:'t1',name:'当前目标',version_no:1,core_product_id:'p1',cycle_product_id:'p1',products:[{product_id:'p1',name:'商品',specification:'25ml/瓶'}]};
const text='客户正在询价，购买意向为一般咨询；主动问价触发积分升级。';
let newCustomerMessage=false,saveStatus='saved';
let runtimeView:RuntimeProgress|null=null,blockSnapshot=false;
beforeAll(()=>configure({asyncUtilTimeout:10_000}));
afterAll(()=>configure({asyncUtilTimeout:1_000}));
const workingSummary=(id:string):WorkSummary=>({binding:{customer_id:id,conversation_id:`c-${id}`,profile_id:`p-${id}`,request_id:`r-${id}`,
 through_message_key:`m-${id}`,through_message_seq:6,control_version:2,business_control_version:2,target_id:'t1',analysis_revision:3},
 phase:saveStatus==='failed'?'review':'visible',customer_message:'这个药多少钱？',intent:'询问价格',summary:text,
 decisions:[{id:'purchase_intent',label:'购买意向',status:'completed',conclusion:'一般咨询，20/100',evidence:[{quote:'这个药多少钱？',message_key:`m-${id}`}],rule:'一般问价对应商品咨询；尚无明确购买决定。',change:'20 → 20'},
  {id:'round_score',label:'积分与阶段',status:'completed',conclusion:'61 分，LV4',evidence:[{quote:'这个药多少钱？',message_key:`m-${id}`}],rule:'主动问价 +30；LV4 起点 61。',change:'0 → 61 分，LV1 → LV4'}],
 action_suggestion:'按商品资料回答价格',persistence_status:saveStatus,delivery_status:saveStatus==='failed'?'pending':'confirmed',
 runtime_steps:[{id:'received',label:'接收消息',status:'completed',at:'2026-10-19T19:01:33+08:00'},
 {id:'analysis',label:'分析与接待',status:'completed',at:'2026-10-19T19:01:58+08:00'},
 {id:'summary',label:'汇总结果',status:saveStatus==='failed'?'failed':'completed',at:'2026-10-19T19:02:00+08:00'},
 {id:'delivery',label:'回复同步',status:saveStatus==='failed'?'pending':'completed',at:saveStatus==='failed'?null:'2026-10-19T19:02:08+08:00'}],
 reception:{conclusion:'识别为价格咨询',details:['尚未选择购买套餐'],evidence:[]},reply_text:'历史回复正文'});

beforeEach(()=>{
 request.mockReset();sessionStorage.clear();localStorage.clear();newCustomerMessage=false;saveStatus='saved';runtimeView=null;blockSnapshot=false;
 window.history.replaceState(null,'','/#/?customer_id=414');
 request.mockImplementation(async(path,body)=>{
  if(path.startsWith('/business/customers?'))return {identity,customers:[{customer_id:'414',display_name:'询价客户',reception_mode:'ai'},{customer_id:'415',display_name:'人工客户',reception_mode:'human'}],total:2} as any;
  if(path==='/business/identity')return identity as any;
  if(path.includes('/analysis-preview'))return {identity,preview:null,runtime:structuredClone(runtimeView)} as any;
  const match=path.match(/^\/business\/customers\/(414|415)\/snapshot/);
  if(match){if(blockSnapshot)return new Promise(()=>{});const id=match[1],human=id==='415',seq=newCustomerMessage?8:6,key=newCustomerMessage?'new-message':`m-${id}`;
   return {identity,messages:{customer_id:id,conversation_id:`c-${id}`,reception_mode:human?'human':'ai',control_version:2,business_control_version:2,
    last_message_seq:newCustomerMessage?8:7,items:[{seq:6,message_id:`m-${id}`,message_key:`m-${id}`,role:'customer',content:'这个药多少钱？',message_type:1},
     {seq:7,message_id:`reply-${id}`,role:'ai',content:'历史回复正文',message_type:1},...(newCustomerMessage?[{seq:8,message_id:key,message_key:key,role:'customer',content:'我还没决定买',message_type:1}]:[])],local_visible:[],has_more:false,next_before_seq:null,latest_customer_message:{through_message_key:key,through_message_seq:seq}},
    analysis:{customer_id:id,profile_id:`p-${id}`,conversation_id:`c-${id}`,analysis_revision:saveStatus==='failed'?3:4,analyzed_through_seq:6,pending:null,
     execution_owner:'harness',analysis_owner:'upstream',working_summary:workingSummary(id),reply:{customer_id:id,conversation_id:`c-${id}`,request_id:`r-${id}`,through_seq:6,control_version:2,phase:saveStatus==='failed'?'review':'visible',active:false,business_synced:saveStatus!=='failed',local_visible:saveStatus!=='failed'}},
    panel:{source_kind:'business_api',sources:{dynamics:'business_api'},customer:{customer_id:id,display_name:human?'人工客户':'询价客户'},profile:{profile_id:`p-${id}`,version_no:6},target,orders:[],product_usage:[],customer_usage_max:{used_days:null,product_id:null},dynamics:{profile_id:`p-${id}`,analysis_status:'READY',analysis_revision:saveStatus==='failed'?3:4,intent:'询价',current_round_score:61,current_stage:'LV4'},analysis_context:{repurchase_target_id:'t1',target_snapshot_key:null}}} as any;
  }
  if(body)throw new Error('摘要展示不应写入业务数据');
  return {} as any;
 });
});
const mount=()=>render(<ConfigProvider button={{autoInsertSpace:false}}><App><HoverHintsProvider><BusinessPreview strict/></HoverHintsProvider></App></ConfigProvider>);

describe('AI 接待输入区的AI运行动态',()=>{
 it('完整业务读取未返回时实时显示新请求步骤，不显示旧轮分析或伪造结束时间',async()=>{
  mount();const region=await screen.findByRole('region',{name:'AI运行动态'});await within(region).findByText('一般咨询，20/100');
  blockSnapshot=true;
  runtimeView={binding:{customer_id:'414',profile_id:'p-414',conversation_id:'c-414',request_id:'new-run',
   through_message_key:'new-message',through_message_seq:8,control_version:2,business_control_version:2},phase:'processing',revision:101,working_summary:null,
   runtime_steps:[{id:'received',label:'接收消息',status:'completed',at:'2026-10-19T11:01:00Z'},
    {id:'analysis',label:'分析与接待',status:'running',at:'2026-10-19T11:01:02Z'},
    {id:'summary',label:'汇总结果',status:'pending',at:null},{id:'delivery',label:'回复同步',status:'pending',at:null}]};
  const emit=()=>act(()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'414',kind:'event_log'}));
  emit();await waitFor(()=>expect(document.querySelector('[data-stage="analysis"]')?.getAttribute('data-status')).toBe('running'));
  expect(screen.queryByText('一般咨询，20/100')).toBeNull();expect(document.querySelectorAll('.work-runtime-steps time')).toHaveLength(2);
  runtimeView.phase='syncing';runtimeView.revision=105;runtimeView.runtime_steps[1].status='completed';
  runtimeView.runtime_steps[2]={id:'summary',label:'汇总结果',status:'completed',at:'2026-10-19T11:01:12Z'};
  runtimeView.runtime_steps[3]={id:'delivery',label:'回复同步',status:'running',at:'2026-10-19T11:01:13Z'};
  emit();await waitFor(()=>expect(document.querySelector('[data-stage="delivery"]')?.getAttribute('data-status')).toBe('running'));
  expect(document.querySelector('[data-stage="delivery"] time')?.getAttribute('dateTime')).toBe('2026-10-19T11:01:13Z');
  expect(request.mock.calls.filter(([,body])=>body)).toEqual([]);
 });
 it('在接管区域默认展开本轮原话、判断依据和阶段结果且不触发业务写入',async()=>{
  mount();const region=await screen.findByRole('region',{name:'AI运行动态'});
  await within(region).findByText('一般咨询，20/100');
  expect(region.closest('.ai-composer-mask')).toBeTruthy();
  expect(within(region).queryByRole('button',{name:'接管对话'})).toBeNull();
  expect(within(region).getByRole('button',{name:'向上展开'})).toBeTruthy();
  expect(screen.getByRole('button',{name:'转人工'})).toBeTruthy();
  expect(within(region).getByText('主动问价 +30；LV4 起点 61。')).toBeTruthy();
  expect(within(region).getByText('0 → 61 分，LV1 → LV4')).toBeTruthy();
  expect(within(region).getByText('识别为价格咨询')).toBeTruthy();
  expect(within(region).getByText('实际回复')).toBeTruthy();
  const progress=within(region).getByRole('list',{name:'本轮运行进度'});
  expect(within(progress).queryByText('已完成')).toBeNull();
  expect(within(progress).getAllByRole('listitem').map(step=>step.getAttribute('data-status'))).toEqual(Array(4).fill('completed'));
  expect(progress.querySelectorAll('time')).toHaveLength(4);
  expect(request.mock.calls.filter(([,body])=>body)).toEqual([]);
 });
 it('新客户消息到达后清除旧轮判断、步骤和回复',async()=>{
  mount();const region=await screen.findByRole('region',{name:'AI运行动态'});await within(region).findByText('一般咨询，20/100');
  fireEvent.click(within(region).getByRole('button',{name:'向上展开'}));
  expect(within(region).getByRole('button',{name:'收起'}).getAttribute('aria-expanded')).toBe('true');
  newCustomerMessage=true;
  act(()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'414',kind:'message'}));
  await waitFor(()=>expect(within(screen.getByRole('region',{name:'AI运行动态'})).queryByText('一般咨询，20/100')).toBeNull());
  const current=screen.getByRole('region',{name:'AI运行动态'});
  expect(within(current).queryByText('实际回复')).toBeNull();
  expect(within(current).queryByText('已完成')).toBeNull();
  expect(within(current).getByRole('button',{name:'收起'}).getAttribute('aria-expanded')).toBe('true');
 });
 it('汇总失败仍保留同轮分析，未同步回复显示为草稿',async()=>{
  saveStatus='failed';mount();const region=await screen.findByRole('region',{name:'AI运行动态'});await within(region).findByText('一般咨询，20/100');
  expect(within(region).getByText('失败')).toBeTruthy();expect(within(region).getByText('等待中')).toBeTruthy();
  expect(within(region).getByText('拟回复')).toBeTruthy();expect(within(region).queryByText('实际回复')).toBeNull();
 });
 it('切换到人工接待客户后保留原人工输入区',async()=>{
  mount();await screen.findByRole('region',{name:'AI运行动态'});
  fireEvent.click(screen.getByRole('button',{name:'查看人工客户的会话'}));
  const input=await screen.findByRole('textbox',{name:'人工消息'});
  await waitFor(()=>expect(input.hasAttribute('disabled')).toBe(false));
  expect(screen.queryByRole('region',{name:'AI运行动态'})).toBeNull();
 });
});

import {businessSnapshotFixture,type BusinessFixtureRead} from '../test-support/business-snapshot-fixture';
import {beforeEach,afterEach,it,expect,vi} from 'vitest';
import {render,screen,act} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import {api} from '../api';
import BusinessPreview from './BusinessPreview';
import {HoverHintsProvider} from './HoverHints';
import {TestEventSource} from '../test-support/setup';
vi.mock('../api',async original=>({...await original<object>(),api:vi.fn()}));
vi.mock('./BusinessCustomerCreateModal',()=>({default:()=>null}));
const request=vi.mocked(api);
const installMock=(implementation:BusinessFixtureRead)=>request.mockImplementation(businessSnapshotFixture(implementation));
const conversation={customer_id:'276',conversation_id:'274',reception_mode:'ai',control_version:1,last_message_seq:1,
 items:[{message_id:'customer-1',seq:1,role:'customer',content:'客户问题',message_type:1}],local_visible:[],has_more:false,next_before_seq:null};
const panel={customer:{customer_id:'276',display_name:'甲',name:'甲',display_diseases:[]},profile:{profile_id:'p276',version_no:1},target:{products:[]},orders:[],product_usage:[],customer_usage_max:{used_days:null,product_id:null},sources:{customer:'business_api',profile:'business_api',target:'business_api',orders:'business_api',dynamics:'business_api'},dynamics:{analysis_revision:0,analysis_status:'PENDING'}};
let directories=0,failDirectory=false;
const mount=()=>render(<ConfigProvider button={{autoInsertSpace:false}}><App><HoverHintsProvider><BusinessPreview strict/></HoverHintsProvider></App></ConfigProvider>);
const tick=async(ms=0)=>act(async()=>{await vi.advanceTimersByTimeAsync(ms);});
beforeEach(()=>{
 vi.useFakeTimers();request.mockReset();sessionStorage.clear();localStorage.clear();TestEventSource.instances=[];
 window.history.replaceState(null,'','/#/workbench?customer_id=276');directories=0;failDirectory=false;
 installMock(async(path)=>{
  if(path.startsWith('/business/customers?page=')){directories++;if(failDirectory){failDirectory=false;throw new Error('目录读取超时');}return {customers:[{customer_id:'276',display_name:'甲'}],total:1} as any;}
  if(path==='/business/identity')return {user_id:'4',enterprise_id:'2',connection_id:'isolated'} as any;
  if(path.endsWith('/workbench-read'))return structuredClone(panel) as any;
  if(path==='/business/customers/276/messages')return structuredClone(conversation) as any;
  if(path.endsWith('/analysis/status'))return {customer_id:'276',conversation_id:'274',analysis_revision:0,analyzed_through_seq:0,pending:null} as any;
  return {} as any;
 });
});
afterEach(()=>vi.useRealTimers());
it('只有欢迎语且无分析结果时显示实时分析中，客户新消息仍进入待分析',async()=>{
 let customerArrived=false;
 const original=request.getMockImplementation()!;
 installMock(async(path,...args)=>{
  if(path.endsWith('/workbench-read'))return {...structuredClone(panel),dynamics:{
   analysis_revision:0,analysis_status:'NOT_ANALYZED',current_round_score:null,current_stage:null}} as any;
  if(path==='/business/customers/276/messages')return {...structuredClone(conversation),
   last_message_seq:customerArrived?2:1,latest_customer_message:customerArrived?
    {through_message_key:'customer-2',through_message_seq:2}:null,
   items:[{message_id:'welcome-1',seq:1,role:'ai',content:'欢迎咨询',message_type:1,is_welcome:true},
    ...(customerArrived?[{message_id:'customer-2',seq:2,role:'customer',content:'客户新问题',message_type:1}]:[])]} as any;
  if(path.endsWith('/analysis/status'))return {customer_id:'276',conversation_id:'274',analysis_revision:0,
   analyzed_through_seq:0,pending:false,reply:{phase:'idle',active:false,request_id:null},processing_issue:null} as any;
  return original(path,...args);
 });
 mount();await tick();
 expect(document.querySelector('.customer-concerns')?.textContent).toBe('实时分析中...');
 expect(document.querySelector('.intelligence')?.textContent).not.toContain('正在思考中');
 expect(Array.from(document.querySelectorAll('.intent-action-card p')).map(node=>node.textContent))
  .toEqual(['实时分析中...','实时分析中...']);
 expect(document.querySelector('[aria-label*="有新消息待分析"]')).toBeNull();
 customerArrived=true;
 await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'276'}));await tick(250);
 expect(screen.getByText('客户新问题')).toBeTruthy();
 expect(document.querySelector('[aria-label*="有新消息待分析"]')).toBeTruthy();
 expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
});
it('情绪只消费同批接待状态，没有额外分类轮询或写回',async()=>{
 const original=request.getMockImplementation()!;
 const emission={schema_version:1,customer_id:'276',profile_id:'p276',conversation_id:'274',request_id:'reception-r1',target_message_ids:['customer-1'],input_sha256:'input-r1',prompt_version:'emotion-v1',view_sha256:'view-r1',
  through_message_key:'k1',through_message_seq:1,task_status:'completed',persistence_status:'failed',
  result:{status:'classified',primary_emotion:'anger'}};
 installMock(async(path,...args)=>{
  if(path.endsWith('/analysis/status'))return {customer_id:'276',profile_id:'p276',conversation_id:'274',
   analysis_revision:1,analyzed_through_seq:2,pending:null,emotion_classification:emission} as any;
  if(path.endsWith('/workbench-read'))return {...structuredClone(panel),dynamics:{profile_id:'p276',analysis_status:'READY',analysis_revision:1}} as any;
  if(path.endsWith('/messages'))return {...structuredClone(conversation),emotion_reference:emission,last_message_seq:2,
   items:[{...conversation.items[0],message_key:'k1'},{message_id:'ai2',seq:2,role:'ai',content:'正式回复',message_type:1}]} as any;
  return original(path,...args);
 });
 mount();await tick();
 expect(document.querySelector('.emotion-result')?.textContent).toBe('愤怒');
 expect(request.mock.calls.filter(([path])=>path.includes('/snapshot?'))).toHaveLength(1);
 await tick(4000);
 expect(request.mock.calls.filter(([path])=>path.includes('/snapshot?'))).toHaveLength(1);
 expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
});
it('首次目录失败，无SSE活动也在10秒后恢复；成功后停止重试',async()=>{
 failDirectory=true;mount();await tick();expect(directories).toBe(1);
 expect(screen.queryByRole('button',{name:'查看甲的会话'})).toBeNull();
 await tick(9999);expect(directories).toBe(1);
 await tick(1);expect(directories).toBe(2);expect(screen.getByRole('button',{name:'查看甲的会话'})).toBeTruthy();
 await tick(20000);expect(directories).toBe(2);
});
it('目录失败后卸载取消待重试，不再读取',async()=>{
 failDirectory=true;const view=mount();await tick();view.unmount();await tick(10000);expect(directories).toBe(1);
});
it('模型增量与生成正文不进入聊天日志，正式回读保持一份',async()=>{
 mount();await tick();expect(screen.getByText('客户问题')).toBeTruthy();
 const source=TestEventSource.instances.at(-1)!;
 const binding={customer_id:'276',conversation_id:'274',control_version:1,through_seq:1,request_id:'r276',streaming_delivery:true};
 for(const full_text of ['候选回答','<think>未审核内部分析</think>候选回答']){
  await act(async()=>source.emit('chatflow',{...binding,event:'answer_chunk',stream_revision:1,full_text}));
 }
 await act(async()=>source.emit('chatflow',{...binding,event:'sentence_stream_finished',state:'complete',stream_revision:1,
  full_text:'<think>未审核内部分析</think>候选回答'}));
 expect(document.body.textContent).not.toContain('未审核内部分析');
 expect(document.body.textContent).not.toContain('候选回答');
 expect(screen.getByRole('button',{name:'转人工'})).toBeTruthy();
 expect(document.querySelector('.ai-composer-mask')?.classList.contains('is-outputting')).toBe(false);
 expect(document.querySelector('.ai-composer-mask .loading-ellipsis')).toBeNull();
 await act(async()=>source.emit('chatflow',{...binding,event:'sentence_stream_finished',state:'complete',stream_revision:1,
  full_text:'已确认正式句',reply_message_id:'preview-r276',business_sync_state:'pending'}));
 expect(document.querySelector('[data-reply-stream="r276"]')).toBeNull();
 expect(screen.queryByText('已确认正式句')).toBeNull();
 const original=request.getMockImplementation()!;
 installMock(async(path,...args)=>path==='/business/customers/276/messages'?{...structuredClone(conversation),last_message_seq:2,
  items:[...conversation.items,{message_id:'delivered-2',seq:2,role:'ai',content:'已确认正式句',message_type:1,reply_preview_message_id:'preview-r276',delivery_part:{streaming_delivery:true,part_id:'r276:1',sentence_index:1,type:'chat',text:'已确认正式句'}}]} as any:original(path,...args));
 await act(async()=>source.emit('activity',{customer_id:'276'}));await tick(250);
 expect(document.querySelector('[data-message-id="delivered-2"]')?.textContent).toContain('已确认正式句');
 expect(document.querySelector('[data-reply-stream="r276"]')).toBeNull();
 expect(screen.getAllByText('已确认正式句')).toHaveLength(1);
 // A newly confirmed reply is visible on read-back without advancing the typing timer.
 installMock(async(path,...args)=>path==='/business/customers/276/messages'?{...structuredClone(conversation),last_message_seq:3,
  items:[...conversation.items,{message_id:'delivered-3',seq:3,role:'ai',content:'正式回复第一句？第二句！',message_type:1}]} as any:original(path,...args));
 await act(async()=>source.emit('activity',{customer_id:'276'}));await tick(250);
 expect(screen.queryByRole('textbox',{name:'AI自动回复'})).toBeNull();
 expect(document.querySelector('[data-message-id="delivered-3"]')?.textContent).toContain('正式回复第一句？第二句！');
 expect(document.body.textContent).not.toContain('未审核内部分析');
 expect(document.querySelectorAll('[data-message-id="delivered-3"]')).toHaveLength(1);
 expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
});

it('HTTP回读不展示任何生成预览，保留正式历史原文',async()=>{
 const original=request.getMockImplementation()!;
 const formal='历史已发送<think>归档原文</think>';
 installMock(async(path,...args)=>path==='/business/customers/276/messages'?{
  ...structuredClone(conversation),last_message_seq:2,
  items:[...conversation.items,{message_id:'formal-2',seq:2,role:'ai',content:formal,message_type:1}],
  local_visible:[
   {message_id:'unsafe-body',seq:null,role:'ai',content:'<think>未审核HTTP分析</think>候选回答',message_type:1,source_kind:'generated_reply_preview',preview_after_seq:1},
   {message_id:'unsafe-part',seq:null,role:'ai',content:'归档候选正文',message_type:1,source_kind:'generated_reply_preview',preview_after_seq:1,
    delivery_part:{part_id:'unsafe',type:'chat',text:'<think>未审核分段分析</think>分段候选回答'}},
   {message_id:'safe-preview',seq:null,role:'ai',content:'安全完成预览',message_type:1,source_kind:'generated_reply_preview',preview_after_seq:1},
  ]} as any:original(path,...args));
 mount();await tick();
 const check=()=>{
  expect(document.querySelector('[data-message-id="unsafe-body"]')).toBeNull();
  expect(document.querySelector('[data-message-id="unsafe-part"]')).toBeNull();
  expect(document.body.textContent).not.toContain('未审核HTTP分析');
  expect(document.body.textContent).not.toContain('未审核分段分析');
  expect(document.querySelector('[data-message-id="formal-2"] .message-bubble')?.textContent).toBe(formal);
  expect(document.querySelector('[data-message-id="safe-preview"]')).toBeNull();
  expect(screen.queryByText('安全完成预览')).toBeNull();
 };
 check();await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'276'}));await tick(250);check();
 expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
});

it('待确认分析不作为当前结果，齐全同版回读后才更新当前结果',async()=>{
 let phase:'initial'|'pending'|'complete'='initial';
 let defer=false;
 const pendingReads=new Map<string,(()=>void)[]>();
 const original=request.getMockImplementation()!;
 const emotion=(fresh:boolean)=>({schema_version:1,customer_id:'276',profile_id:'p276',conversation_id:'274',request_id:fresh?'e2':'e1',target_message_ids:[fresh?'customer-3':'customer-1'],input_sha256:fresh?'h2':'h1',prompt_version:'emotion-v1',view_sha256:fresh?'v2':'v1',
  through_message_key:fresh?'k3':'k1',through_message_seq:fresh?3:1,task_status:'completed',persistence_status:'saved',
  result:{status:'classified',primary_emotion:fresh?'joy':'surprise'}});
 const getValue=(path:string)=>{
  const fresh=phase!=='initial',done=phase==='complete';
  if(path.endsWith('/workbench-read'))return {...structuredClone(panel),
   customer:{...panel.customer,name:fresh?'新姓名':'上轮姓名'},profile:{...panel.profile,current_stage:fresh?'LV5':'LV4',initial_stage:'LV1'},
   dynamics:{analysis_revision:fresh?2:1,analysis_status:phase==='pending'?'PENDING':'READY',profile_id:'p276',
    current_stage:fresh?'LV5':'LV4',current_round_score:fresh?81:61,intent:fresh?'新意图':'上轮意图',
    ai_action_suggestion:fresh?'新建议':'上轮建议',concern:{description:fresh?'新顾虑':'上轮顾虑'},
    purchase_intent_score:fresh?80:60,predicted_repurchase_rate:fresh?.8:.6,
    recommended_script:fresh?'新回复':'上轮回复',
    sync_context:{profile_id:'p276',conversation_id:'274',through_message_key:fresh?'k3':'k1',analysis_revision:fresh?2:1},
    customer_analysis_binding:{status:'current',request_id:fresh?'r2':'r1',profile_id:'p276',conversation_id:'274',
     through_message_key:fresh?'k3':'k1',through_message_seq:fresh?3:1,analysis_revision:fresh?2:1},
    customer_states:[{state:phase==='initial'?'待了解':'黄金购买期'}]}};
  if(path.endsWith('/messages'))return {...structuredClone(conversation),emotion_reference:emotion(fresh),last_message_seq:done?4:fresh?3:2,
   items:[{...conversation.items[0],message_key:'k1'},{message_id:'ai-old',seq:2,role:'ai',content:'上轮回复',message_type:1},
    ...(fresh?[{message_id:'customer-3',message_key:'k3',seq:3,role:'customer',content:'新问题',message_type:1}]:[]),
    ...(done?[{message_id:'ai-new',seq:4,role:'ai',content:'新回复',message_type:1}]:[])]};
  if(path.endsWith('/analysis/status'))return {customer_id:'276',profile_id:'p276',conversation_id:'274',
   analysis_revision:done?2:1,analyzed_through_seq:done?3:1,through_message_key:done?'k3':'k1',pending:phase==='pending'?{request_id:'r2',resolution:'pending'}:null,
   emotion_classification:phase==='pending'?{...emotion(true),task_status:'running',result:null}:emotion(done)};
  return null;
 };
 installMock(async(path,...args)=>{
  const value=getValue(path);if(value===null)return original(path,...args);
  if(defer)return new Promise(resolve=>pendingReads.set(path,[...(pendingReads.get(path)||[]),()=>resolve(value as any)]));
  return value as any;
 });
  mount();await tick();
  const intelligence=()=>document.querySelector('.intelligence')!;
  expect(intelligence().textContent).toContain('暂无复购目标');
  expect(intelligence().textContent).not.toMatch(/已使用\s*\d+\s*天/);
  expect(intelligence().querySelector('.period-tag')).toBeNull();
  expect(intelligence().querySelector('.emotion-result')?.textContent).toBe('惊讶');
  expect(intelligence().querySelector('.emotion-label')).toBeNull();
  const baseline=intelligence().textContent;
  expect(baseline).toContain('上轮意图');expect(baseline).toContain('上轮回复');
  phase='pending';
  await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'276'}));await tick(250);
  expect(intelligence().querySelector('.customer-concerns')?.textContent).toBe('上轮顾虑');
  expect(intelligence().querySelector('.intent-action-card')?.textContent).not.toContain('新意图');
  expect(intelligence().querySelector('.intent-action-card')?.textContent).not.toContain('新建议');
  expect(document.querySelector('[data-message-id="ai-old"]')?.textContent).toContain('上轮回复');
  expect(document.querySelector('[data-message-id="customer-3"]')?.textContent).toContain('新问题');
  expect(document.querySelector('.metric-emotion')?.getAttribute('data-customer-id')).toBe('276');
  expect(document.querySelector('.metric-emotion')?.getAttribute('data-conversation-id')).toBe('274');
  expect(screen.queryByRole('status',{name:'分析完成'})).toBeNull();
  const pendingView=intelligence().textContent;
  phase='complete';defer=true;
  await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'276'}));await tick(250);
  await act(async()=>pendingReads.get('/business/customers/276/workbench-read')!.forEach(resolve=>resolve()));
  await act(async()=>pendingReads.get('/business/customers/276/messages')!.forEach(resolve=>resolve()));
  expect(intelligence().textContent).toBe(pendingView);
  expect(screen.queryByRole('status',{name:'分析完成'})).toBeNull();
  defer=false;
  await act(async()=>pendingReads.get('/business/customers/276/analysis/status')!.forEach(resolve=>resolve()));await tick(1000);
  expect(screen.queryByRole('status',{name:'分析完成'})).toBeNull();
  expect(intelligence().textContent).toContain('新姓名');expect(intelligence().textContent).toContain('新意图');
  expect(intelligence().textContent).toContain('新建议');expect(intelligence().textContent).toContain('新顾虑');
  expect(intelligence().textContent).toContain('80%');expect(intelligence().textContent).toContain('新回复');
  expect(intelligence().querySelector('.period-tag')?.textContent).toBe('黄金购买期');
  await tick(50);expect(screen.queryByRole('status',{name:'分析完成'})).toBeNull();
  await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'276'}));await tick(250);
  expect(screen.queryByRole('status',{name:'分析完成'})).toBeNull();
});

it('版本不一致或读取失败不把旧分析当当前完成，一致回读后才展示新结果',async()=>{
 let phase=0;const original=request.getMockImplementation()!;
 installMock(async(path,...args)=>{
  if(path.endsWith('/workbench-read'))return {...structuredClone(panel),
   dynamics:{profile_id:'p276',analysis_revision:phase?2:1,analysis_status:'READY',
    sync_context:{profile_id:'p276',profile_version:1,conversation_id:'274',analysis_revision:phase?2:1},
    current_round_score:61,current_stage:'LV4',intent:phase?'尚未核对的新意图':'已确认旧意图',
    concern:{description:phase?'新顾虑':'已确认旧顾虑'},ai_action_suggestion:phase?'新建议':'已确认旧建议',customer_states:[]}} as any;
  if(path.endsWith('/analysis/status')){
   if(phase===2)throw new Error('分析状态读取失败');
   return {customer_id:'276',profile_id:'p276',conversation_id:'274',analysis_revision:phase===3?2:1,
    analyzed_through_seq:1,pending:null} as any;
  }
  return original(path,...args);
 });
 mount();await tick();
 const intelligence=document.querySelector('.intelligence')!;
 expect(intelligence.textContent).toContain('已确认旧意图');
 expect(intelligence.textContent).toContain('已确认旧顾虑');
 expect(intelligence.textContent).toContain('已确认旧建议');
 for(phase=1;phase<=2;phase++){
  await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'276'}));await tick(250);
  expect(intelligence.querySelector('.intent-action-card')?.textContent).toContain('已确认旧意图');
  expect(intelligence.querySelector('.intent-action-card')?.textContent).not.toContain('尚未核对的新意图');
  expect(intelligence.querySelector('.customer-concerns')?.textContent).toContain('已确认旧顾虑');
  expect(intelligence.querySelector('.customer-concerns')?.textContent).not.toContain('新顾虑');
  expect(document.querySelector('[data-message-id="customer-1"]')?.textContent).toContain('客户问题');
  expect(document.querySelector('.metric-emotion')?.getAttribute('data-customer-id')).toBe('276');
  expect(document.querySelector('.metric-emotion')?.getAttribute('data-conversation-id')).toBe('274');
  expect(screen.queryByRole('status',{name:'分析完成'})).toBeNull();
 }
 phase=3;
 await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'276'}));await tick(250);
 expect(intelligence.querySelector('.intent-action-card')?.textContent).not.toContain('实时分析中...');
 expect(intelligence.querySelector('.customer-concerns')?.textContent).not.toContain('实时分析中...');
 await tick(1000);
 expect(intelligence.querySelector('.intent-action-card')?.textContent).toContain('尚未核对的新意图');
 expect(intelligence.querySelector('.intent-action-card')?.textContent).toContain('新建议');
 expect(intelligence.querySelector('.customer-concerns')?.textContent).toContain('新顾虑');
});


it('已有购买记录但使用天数缺失时，不误显示无购买记录',async()=>{
 const original=request.getMockImplementation()!;
 installMock(async(path,...args)=>path.endsWith('/workbench-read')?
  {...structuredClone(panel),target:{products:[{product_id:'a',name:'药品A',specification:'25ml'}]},orders:[{order_id:'existing-order',order_status:'paid',paid_at:'2026-10-01T00:00:00Z',products:[{product_id:'a'}]}]} as any:original(path,...args));
 mount();await tick();
 const intelligence=document.querySelector('.intelligence')!;
 expect(intelligence.textContent).not.toContain('无购买记录');
 expect(intelligence.textContent).toContain('收货时间待了解');
});

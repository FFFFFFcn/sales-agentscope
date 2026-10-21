import {businessSnapshotFixture,type BusinessFixtureRead} from '../test-support/business-snapshot-fixture';
import {beforeAll,afterAll,beforeEach,describe,it,expect,vi} from 'vitest';
import {render,screen,fireEvent,waitFor,within,act,configure} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import zhCN from 'antd/locale/zh_CN';
import {api} from '../api';
import {TestEventSource} from '../test-support/setup';
import BusinessPreview from './BusinessPreview';
import BusinessWorkbenchPage from './BusinessWorkbenchPage';
import BusinessChatPage from './BusinessChatPage';
import ChatPage from './ChatPage';
import {HoverHintsProvider} from './HoverHints';
import {makeConfig,makeCustomer,makeDetail} from '../../tests/e2e/fixtures';
import {rememberWelcome} from '../frontend-welcome';
import {PRODUCT_PURCHASE_URL} from './ProductLinkImageMessage';
import {CONSULTATION_ENTRY,DOCTOR_INTRODUCTION_MESSAGE} from './ConsultationLinkImageMessage';

vi.mock('../api',async importOriginal=>({...await importOriginal<object>(),api:vi.fn()}));
const request=vi.mocked(api);
const installMock=(implementation:BusinessFixtureRead)=>request.mockImplementation(businessSnapshotFixture(implementation));
// Full Ant Design page rendering can exceed the DOM library's one-second default.
// This suite waits for the same readiness assertions; no production timeout changes.
beforeAll(()=>configure({asyncUtilTimeout:10_000}));
afterAll(()=>configure({asyncUtilTimeout:1_000}));
const wrapper=({children}:{children:React.ReactNode})=><ConfigProvider locale={zhCN} button={{autoInsertSpace:false}}><App><HoverHintsProvider>{children}</HoverHintsProvider></App></ConfigProvider>;
const mount=(ui:React.ReactNode)=>render(ui,{wrapper});
beforeEach(()=>{request.mockReset();sessionStorage.clear();localStorage.clear();window.history.replaceState(null,'','/#/');TestEventSource.instances=[];});

function businessFixture(recommendedScript?:string){
 const customers=[{customer_id:'17',display_name:'小林',current_stage:'LV4',reception_mode:'ai',created_at:new Date().toISOString(),last_message:{preview:'请发资料',sent_at:'2026-10-04T11:00:00Z'}},
  {customer_id:'18',display_name:'小陈',current_stage:'LV2',reception_mode:'human',created_at:'2026-01-01T00:00:00Z'}];
 const messages:Record<string,any>=Object.fromEntries(customers.map(customer=>[customer.customer_id,{source_kind:'business_api',customer_id:customer.customer_id,
  conversation_id:`business-${customer.customer_id}`,reception_mode:customer.reception_mode,control_version:1,last_message_seq:4,
  items:[{seq:3,message_id:`m-${customer.customer_id}`,role:'customer',content:'请发完整资料',message_type:1,sent_at:'2026-10-04T11:00:00Z'},
   {seq:4,message_id:`reply-${customer.customer_id}`,role:'ai',content:'回复正文\n\n完整段落',message_type:1,sent_at:'2026-10-04T11:01:00Z',delivery_part:{part_id:'part1',type:'content',title:'已发送资料',body:'回复正文\n\n完整段落'}}],local_visible:[],has_more:true,next_before_seq:3}]));
 if(recommendedScript!==undefined)for(const conversation of Object.values(messages))
  conversation.items.find((row:any)=>row.role==='customer').message_key=`key-${conversation.customer_id}-3`;
 const panel=(id:string)=>({source_kind:'business_api',sources:{customer:'business_api',profile:'business_api',target:'business_api',orders:'business_api',dynamics:'business_api'},
  customer:{customer_id:id,name:id==='17'?'小林':'小陈',display_name:id==='17'?'小林':'小陈',gender:0,age:60,mobile:'13800000001',user_source:'SAILING',created_at:'2026-09-29T07:00:00Z',diseases:['高血压'],display_diseases:['高血压'],disease_details:[{name:'高血压',sources:['manual']}]},
  profile:{profile_id:`profile-${id}`,initial_stage:'LV1',current_stage:'LV4',version_no:2},
  target:{repurchase_target_id:`t-${id}`,name:'复购目标',products:[{product_id:'a',name:'药品 A',specification:'6 瓶'},{product_id:'b',name:'药品 B',specification:'2 盒'}],core_product_id:'a',cycle_product_id:'b',version_no:1},
  orders:[{order_id:'order1',order_status:'paid',source_scope:'production',paid_at:'2026-09-01T00:00:00Z',received_at:'2026-09-02T00:00:00Z',source_updated_at:'2026-09-01T00:00:00Z',products:[{product_id:'a',name:'药品 A',specification:'6 瓶',quantity:1}]}],
  product_usage:[{product_id:'a',name:'药品 A',used_days:5,status:'derived_from_received_at',specification:'6 瓶'}],customer_usage_max:{used_days:5,product_id:'a'},
  dynamics:{profile_id:`profile-${id}`,analysis_status:'READY',analysis_revision:2,current_round_score:61,current_stage:'LV4',next_stage:'LV5',intent:'已确认购买诉求',ai_action_suggestion:'核对数量',customer_states:[{state:'黄金购买期',evidence:'使用5天'}],concern:{type:'price',description:'客户顾虑价格',evidence:'贵'},emotion_score:50,emotion_evidence:{score:50,evidence:'请发资料',message_id:`m-${id}`,message_seq:3},purchase_intent_score:0,predicted_repurchase_rate:null,
   sync_context:{profile_id:`profile-${id}`,profile_version:2,conversation_id:`business-${id}`,analysis_revision:2,
    ...(recommendedScript===undefined?{}:{through_message_key:`key-${id}-3`})},
   ...(recommendedScript===undefined?{}:{recommended_script:recommendedScript,
    customer_analysis_binding:{status:'current',request_id:`request-${id}`,profile_id:`profile-${id}`,conversation_id:`business-${id}`,through_message_key:`key-${id}-3`,through_message_seq:3,analysis_revision:2}})},
  analysis_context:{scoring_scope:'repurchase_target',repurchase_target_id:`t-${id}`,core_product_id:'a',cycle_product_id:'b',target_snapshot_key:'snapshot1',trusted_target:true,commit_ready:true,commit_blockers:[]}});
 const calls:any[]=[];let failSend=false;
 installMock(async(path,body)=>{
  calls.push({path,body});const url=new URL(path,'http://test');
  if(path==='/organization')return {source:'api',enterprise:{name:'企业 A'},employee:{name:'员工 A'},reason:null} as any;
  if(path==='/business/identity')return {user_id:'2',enterprise_id:'5'} as any;
  if(url.pathname==='/business/customers')return {customers,total:2} as any;
  if(path==='/business/sample')return {...panel('17'),source_kind:'local_fixture'} as any;
  if(path.includes('/turn/evaluate'))return {status:'completed',analysis:{intents:[{evidence:'想买',type:'purchase',target_product_id:'a',candidate_rule_ids:['purchase']}],primary_intent:'purchase',emotion_score:50,concerns:[{type:'price',description:'担心价格',evidence:'贵',target_product_id:'a'}],disease_mentions:[{name:'高血压',subject:'self',assertion:'affirmed',evidence:'我有高血压'}]},evaluation:{decision:{score:61,level:'LV4',pending_product_attribution:[{reason:'待核查'}]}},reply_status:'ready',reply_messages:['候选回复'],sales_action_suggestion:'发资料'} as any;
  if(url.pathname==='/business/knowledge')return {source_kind:'business_api',items:[{knowledge_id:'k1',title:'购买话术',content:'精选人工话术',media_type:1,file_url:null,script_type_name:'购买',stage_code:'LV4',visibility:'ENTERPRISE'}],total:1} as any;
  if(path==='/customer-create-options')return {sources:[{value:'短信',label:'短信'}],targets:[{repurchase_target_id:'t1',name:'复购目标',products:[{product_id:'a',name:'药品 A',specification:'6 瓶'}],diseases:[]}]} as any;
  const match=url.pathname.match(/^\/business\/customers\/(17|18)\/(.+)$/);
  if(match){const [,id,operation]=match;
   if(operation==='events')return {customer_id:id,conversation_id:messages[id].conversation_id,items:[{seq:1,id:`event-${id}`,
    created_at:'2026-10-13T08:00:00Z',observed_at:'2026-10-13T08:00:00Z',source:'host',type:'REPLY_PERSISTED',
    request_id:`request-${id}`,customer_id:id,conversation_id:messages[id].conversation_id,payload:{message_id:`reply-${id}`}}],
    requests:[{request_id:`request-${id}`,created_at:'2026-10-13T08:00:00Z',completed_at:'2026-10-13T08:00:00Z',phase:'completed',through_seq:1,event_count:1}],
    next_after_seq:1,has_more:false,total:1,history_available_from:'2026-10-13T07:00:00Z'} as any;
   if(operation==='workbench-read'||operation==='panel')return panel(id) as any;
   if(operation==='messages'&&!body){if(url.searchParams.has('before_seq'))return {...messages[id],items:[{seq:1,message_id:'old1',role:'customer',content:'以前的询问',message_type:1}],has_more:false,next_before_seq:null} as any;return structuredClone(messages[id]);}
   if(operation==='analysis/status')return {customer_id:id,profile_id:`profile-${id}`,conversation_id:messages[id].conversation_id,analysis_revision:2,analyzed_through_seq:recommendedScript===undefined?4:3,pending:null,
    ...(recommendedScript===undefined?{}:{through_message_key:`key-${id}-3`})} as any;
   if(operation==='reception'){messages[id].reception_mode=(body as any).reception_mode==='HUMAN'?'human':'ai';messages[id].control_version++;return {control_version:messages[id].control_version} as any;}
   if(operation==='messages'&&body){if(failSend){failSend=false;throw new Error('会话模式或消息已变化');}messages[id].items.push({seq:++messages[id].last_message_seq,message_id:'sent-human',role:'human',content:(body as any).text,message_type:1});return {message_id:'sent-human'} as any;}
   if(operation==='diseases')return {display_diseases:['高血压','糖尿病'],disease_details:[{name:'高血压',sources:['manual']},{name:'糖尿病',sources:['manual']}],manual_diseases:['高血压','糖尿病']} as any;
   if(operation==='demo-customer-messages'){messages[id].items.push({seq:++messages[id].last_message_seq,message_id:'received1',role:'customer',content:(body as any).text,message_type:1});return {conversation_id:messages[id].conversation_id,message_id:'received1',seq:messages[id].last_message_seq} as any;}
  }
  return {} as any;
 });
 return {customers,messages,panel,calls,setFailSend:()=>{failSend=true;}};
}

describe('商品链接图片消息',()=>{
 it.each([
  ['sales','ai'],['sales','human'],['customer','ai'],['customer','human'],
 ] as const)('%s 页面在 %s 回复后追加一张图片，刷新不重复且不写入业务记录',async(page,role)=>{
  const fixture=businessFixture();
  const text=`购买链接：${PRODUCT_PURCHASE_URL}。也可以点击 ${PRODUCT_PURCHASE_URL}。`;
  Object.assign(fixture.messages['17'].items[1],{role,content:'归档正文',approved_urls:[PRODUCT_PURCHASE_URL],
   delivery_part:{part_id:'purchase',type:'chat',text}});
  const saved=structuredClone(fixture.messages['17'].items);
  mount(page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>);
  const messageList=await screen.findByRole('log',{name:page==='sales'?'客户消息':'客户视角消息'});
  const image=await within(messageList).findByRole('img',{name:'恒古骨伤愈合剂商品图片'});
  const reply=document.querySelector('[data-message-id="reply-17"]')!;
  expect(reply.nextElementSibling).toBe(image.closest('.chat-message'));
  expect(image.closest('.chat-message')?.classList.contains('outgoing')).toBe(page==='sales');
  const reads=()=>fixture.calls.filter(call=>call.path.includes('/17/messages')).length;
  const before=reads();fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));
  await waitFor(()=>expect(reads()).toBeGreaterThan(before));
  expect(within(messageList).getAllByRole('img',{name:'恒古骨伤愈合剂商品图片'})).toHaveLength(1);
  expect(fixture.messages['17'].items).toEqual(saved);
  expect(fixture.calls.filter(call=>call.body)).toEqual([]);
 });
 it.each(['sales','customer'] as const)('%s 页面不会为客户发来的链接、其他商品或未展示的归档链接增发图片',async page=>{
  const fixture=businessFixture();
  fixture.messages['17'].items[0].content=PRODUCT_PURCHASE_URL;
  Object.assign(fixture.messages['17'].items[1],{content:PRODUCT_PURCHASE_URL,
   delivery_part:{part_id:'other-product',type:'chat',text:PRODUCT_PURCHASE_URL.replace('274967','274968')}});
  mount(page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>);
  await screen.findByText(PRODUCT_PURCHASE_URL.replace('274967','274968'));
  expect(screen.queryByRole('img',{name:'恒古骨伤愈合剂商品图片'})).toBeNull();
 });
});

describe('医生介绍图片消息',()=>{
 it.each([
  ['sales','ai'],['sales','human'],['customer','ai'],['customer','human'],
 ] as const)('%s 页面在 %s 医生介绍引导后追加图片，刷新保持一张且不写入业务记录',async(page,role)=>{
  const fixture=businessFixture();
  Object.assign(fixture.messages['17'].items[1],{role,content:DOCTOR_INTRODUCTION_MESSAGE,
   delivery_part:{part_id:'doctor-introduction',type:'chat',text:DOCTOR_INTRODUCTION_MESSAGE}});
  const saved=structuredClone(fixture.messages['17'].items);
  mount(page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>);
  const messageList=await screen.findByRole('log',{name:page==='sales'?'客户消息':'客户视角消息'});
  const image=await within(messageList).findByRole('img',{name:'曹毅医生介绍'});
  const reply=document.querySelector('[data-message-id="reply-17"]')!;
  expect(reply.textContent).toContain(DOCTOR_INTRODUCTION_MESSAGE.replace(/。$/u,''));
  expect(reply.nextElementSibling).toBe(image.closest('.chat-message'));
  expect(image.getAttribute('src')).toBe('/doctors/cao-yi-introduction.jpeg');
  const reads=()=>fixture.calls.filter(call=>call.path.includes('/17/messages')).length;
  const before=reads();fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));
  await waitFor(()=>expect(reads()).toBeGreaterThan(before));
  expect(within(messageList).getAllByRole('img',{name:'曹毅医生介绍'})).toHaveLength(1);
  expect(fixture.messages['17'].items).toEqual(saved);
  expect(fixture.calls.filter(call=>call.body)).toEqual([]);
 });
 it.each(['sales','customer'] as const)('%s 页面以实际展示的顾问介绍为准',async page=>{
  const fixture=businessFixture();
  fixture.messages['17'].items[0].content=DOCTOR_INTRODUCTION_MESSAGE;
  Object.assign(fixture.messages['17'].items[1],{content:DOCTOR_INTRODUCTION_MESSAGE,
   delivery_part:{part_id:'other-reply',type:'chat',text:'好的，稍后继续沟通。'}});
  mount(page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>);
  await waitFor(()=>expect(document.querySelector('[data-message-id="reply-17"]')?.textContent).toContain('好的，稍后继续沟通'));
  expect(screen.queryByRole('img',{name:'曹毅医生介绍'})).toBeNull();
 });
});

describe('问诊链接图片消息',()=>{
 it.each([
  ['sales','ai'],['sales','human'],['customer','ai'],['customer','human'],
 ] as const)('%s 页面在 %s 问诊回复后追加医生图片，刷新不重复且不写入业务记录',async(page,role)=>{
  const fixture=businessFixture();
  const text=`您可以通过这个入口进入问诊：\n${CONSULTATION_ENTRY}\n也可以复制 ${CONSULTATION_ENTRY}。`;
  Object.assign(fixture.messages['17'].items[1],{role,content:'归档正文',approved_urls:[CONSULTATION_ENTRY],
   delivery_part:{part_id:'consultation',type:'chat',text}});
  const saved=structuredClone(fixture.messages['17'].items);
  mount(page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>);
  const messageList=await screen.findByRole('log',{name:page==='sales'?'客户消息':'客户视角消息'});
  const image=await within(messageList).findByRole('img',{name:'曹毅医生介绍'});
  const reply=document.querySelector('[data-message-id="reply-17"]')!;
  const companion=image.closest('.chat-message')!;
  expect(reply.nextElementSibling).toBe(companion);
  expect(Array.from(reply.querySelectorAll('a')).map(link=>link.getAttribute('href'))).toEqual([CONSULTATION_ENTRY,CONSULTATION_ENTRY]);
  expect(companion.getAttribute('data-frontend-simulated')).toBe('true');
  expect(companion.classList.contains('outgoing')).toBe(page==='sales');
  expect(image.getAttribute('src')).toBe('/doctors/cao-yi-introduction.jpeg');
  const reads=()=>fixture.calls.filter(call=>call.path.includes('/17/messages')).length;
  const before=reads();fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));
  await waitFor(()=>expect(reads()).toBeGreaterThan(before));
  expect(within(messageList).getAllByRole('img',{name:'曹毅医生介绍'})).toHaveLength(1);
  expect(fixture.messages['17'].items).toEqual(saved);
  expect(fixture.calls.filter(call=>call.body)).toEqual([]);
 });
 it.each(['sales','customer'] as const)('%s 页面只为顾问实际展示的完整问诊链接追加图片',async page=>{
  const fixture=businessFixture();
  fixture.messages['17'].items[0].content=CONSULTATION_ENTRY;
  Object.assign(fixture.messages['17'].items[1],{content:CONSULTATION_ENTRY,
   delivery_part:{part_id:'other-consultation',type:'chat',text:`${CONSULTATION_ENTRY}-other`}});
  mount(page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>);
  await screen.findByText(`${CONSULTATION_ENTRY}-other`);
  expect(screen.queryByRole('img',{name:'曹毅医生介绍'})).toBeNull();
 });
});

describe('未读红点',()=>{
 it.each(['sales','customer'] as const)('%s 页面加载成功消除、刷新保留、新消息恢复',async page=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  Object.assign(fixture.customers[0],{unread_count:3});
  let release:()=>void=()=>{};
  const gate=new Promise<void>(resolve=>{release=resolve;});
  request.mockImplementation(async(path,...args)=>{
   if(path.includes('/17/snapshot'))await gate;
   const response:any=await original(path,...args);
   if(path.includes('/snapshot')){
    const id=path.split('/')[3];response.customer=structuredClone(fixture.customers.find(row=>row.customer_id===id));
   }
   return response;
  });
  const ui=()=>page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>;
  const label=(name:string)=>page==='sales'?`查看${name}的会话`:`以${name}的身份对话`;
  const badge=()=>screen.getByRole('button',{name:label('小林')}).querySelector('.ant-badge-count');
  const view=mount(ui());
  await waitFor(()=>expect(badge()?.getAttribute('title')).toBe('3'));
  await act(async()=>release());
  await waitFor(()=>expect(badge()).toBeNull());
  fireEvent.click(screen.getByRole('button',{name:label('小陈')}));
  await waitFor(()=>expect(screen.getByRole('button',{name:label('小陈')}).getAttribute('aria-pressed')).toBe('true'));
  view.unmount();mount(ui());
  await waitFor(()=>expect(screen.getByRole('button',{name:label('小陈')})).toBeTruthy());
  expect(badge()).toBeNull();
  Object.assign(fixture.customers[0],{unread_count:4,last_message:{preview:'新到消息',sent_at:'2026-10-16T08:00:00Z'}});
  act(()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17',kind:'message'}));
  await waitFor(()=>expect(badge()?.getAttribute('title')).toBe('4'));
  fireEvent.click(screen.getByRole('button',{name:label('小林')}));
  await waitFor(()=>expect(badge()).toBeNull());
 });
 it.each(['sales','customer'] as const)('%s 页面加载失败和隐藏时保留红点',async page=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  Object.assign(fixture.customers[0],{unread_count:3});
  let fail=true;
  request.mockImplementation(async(path,...args)=>{
   if(path.includes('/17/snapshot')&&fail)throw new Error('验收：会话加载失败');
   const response:any=await original(path,...args);
   if(path.includes('/snapshot'))response.customer=structuredClone(fixture.customers.find(row=>row.customer_id===path.split('/')[3]));
   return response;
  });
  const hidden=vi.spyOn(document,'hidden','get').mockReturnValue(false);
  try{
   mount(page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>);
   const label=page==='sales'?'查看小林的会话':'以小林的身份对话';
   const badge=()=>screen.getByRole('button',{name:label}).querySelector('.ant-badge-count');
   await waitFor(()=>expect(request.mock.calls.some(([path])=>path.includes('/17/snapshot'))).toBe(true));
   expect(badge()?.getAttribute('title')).toBe('3');
   expect(Object.keys(localStorage).some(key=>key.startsWith('customer-chat-read:'))).toBe(false);
   fail=false;hidden.mockReturnValue(true);
   act(()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17',kind:'message'}));
   await waitFor(()=>expect(document.querySelector('[data-message-id="m-17"]')).toBeTruthy());
   expect(badge()?.getAttribute('title')).toBe('3');
   hidden.mockReturnValue(false);act(()=>document.dispatchEvent(new Event('visibilitychange')));
   await waitFor(()=>expect(badge()).toBeNull());
  }finally{hidden.mockRestore();}
 });
});

describe('提示精简后的疾病操作',()=>{
 it('新客户暂未进入目录第一页时，使用已核验快照补齐名称和发送入口',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  fixture.messages['17'].delivery_channel='web';
  request.mockImplementation(async(path,...args)=>{
   const value:any=await original(path,...args);
   if(new URL(path,'http://test').pathname==='/business/customers')return {...value,customers:[fixture.customers[1]],total:2};
   if(path.includes('/17/snapshot'))return {...value,customer:fixture.customers[0]};
   return value;
  });
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount(<BusinessChatPage/>);
  await screen.findByRole('heading',{name:'小林'});
  await waitFor(()=>expect((screen.getByRole('textbox',{name:'客户消息内容'}) as HTMLTextAreaElement).disabled).toBe(false));
  expect(screen.getByRole('button',{name:'以小林的身份对话'})).toBeTruthy();
 });
 it('保存失败保留输入且无页面或Toast错误，成功更新内容且无成功Toast',async()=>{
  businessFixture();const original=request.getMockImplementation()!;let fail=true;
  installMock(async(path,body,...args)=>{
   if(path==='/business/customers/17/diseases'&&fail)throw new Error('验收疾病保存失败');
   return original(path,body,...args);
  });
  mount(<BusinessPreview strict/>);
  const add=await screen.findByRole('button',{name:'添加疾病'});
  await waitFor(()=>expect((add as HTMLButtonElement).disabled).toBe(false));fireEvent.click(add);
  const input=screen.getByRole('textbox',{name:'疾病名称'});
  fireEvent.change(input,{target:{value:'糖尿病'}});
  fireEvent.click(screen.getByRole('button',{name:'保存'}));
  await waitFor(()=>expect(request.mock.calls.some(([path])=>path==='/business/customers/17/diseases')).toBe(true));
  await waitFor(()=>expect(screen.getByRole('button',{name:'保存'}).classList.contains('ant-btn-loading')).toBe(false));
  expect(screen.queryByText('验收疾病保存失败')).toBeNull();
  expect((input as HTMLInputElement).value).toBe('糖尿病');
  fail=false;fireEvent.click(screen.getByRole('button',{name:'保存'}));
  await waitFor(()=>expect(screen.queryByRole('textbox',{name:'疾病名称'})).toBeNull());
  expect(screen.queryByText('疾病已保存')).toBeNull();
  expect(screen.queryByRole('button',{name:'核对原消息'})).toBeNull();
 });
});

describe('真实工作台核心流程',()=>{
 it('姓名、性别、手机随业务快照更新，疾病合并多个来源并去重',async()=>{
  businessFixture();const original=request.getMockImplementation()!;let saved=false;
  localStorage.setItem('ai-sales-hover-hints','on');
  installMock(async(path,...args)=>{
   const response:any=await original(path,...args);
   if(path==='/business/customers/17/workbench-read'){
    response.customer={...response.customer,name:saved?'马先生':'原微信名',display_name:'原微信名',
     gender:saved?1:null,mobile:saved?'13255555555':null,diseases:saved?['腰椎间盘突出']:[],
     business_diseases:saved?['腰椎间盘突出']:[],manual_diseases:saved?['糖尿病','关节炎']:[],
     display_diseases:['关节炎'],target_diseases:['关节炎'],
     disease_details:[{name:'关节炎',sources:['target']}],conversation_diseases:saved?[' 腰椎间盘突出 ','腰椎间盘突出']:[]};
   }
   return response;
  });
  mount(<BusinessPreview strict/>);await screen.findByText('已确认购买诉求');
  const profile=()=>document.querySelector('.intelligence .profile') as HTMLElement;
  expect(within(profile()).getByText('关节炎')).toBeTruthy();
  saved=true;act(()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17',kind:'customer_profile'}));
  await waitFor(()=>expect(profile().querySelector('.profile-name')?.textContent).toBe('马先生'));
  expect(within(profile()).getByText('男')).toBeTruthy();
  expect(within(profile()).getByText('13255555555')).toBeTruthy();
  const tags=profile().querySelector('.profile-tags') as HTMLElement;
  expect(within(tags).getByText('腰椎间盘突出')).toBeTruthy();expect(within(tags).getByText('糖尿病')).toBeTruthy();
  expect(within(tags).getAllByText('关节炎')).toHaveLength(1);
  expect(within(tags).getAllByText('腰椎间盘突出')).toHaveLength(1);
  expect(tags.querySelectorAll('.ant-tag')).toHaveLength(3);
  fireEvent.focus(within(tags).getByText('腰椎间盘突出'));
  expect(await screen.findByText('panel.customer.conversation_diseases[]')).toBeTruthy();
 });
 it('手动添加疾病后继续展示目标商品和对话识别的疾病',async()=>{
  businessFixture();const original=request.getMockImplementation()!;let added=false;
  installMock(async(path,...args)=>{
   if(path==='/business/customers/17/diseases'){
    added=true;return {manual_diseases:['糖尿病'],display_diseases:['糖尿病']} as any;
   }
   const response:any=await original(path,...args);
   if(path==='/business/customers/17/workbench-read')response.customer={...response.customer,
    diseases:[],business_diseases:[],target_diseases:['关节炎'],conversation_diseases:['腰突'],
    manual_diseases:added?['糖尿病']:[],display_diseases:[],disease_details:[]};
   return response;
  });
  mount(<BusinessPreview strict/>);await screen.findByText('已确认购买诉求');
  fireEvent.click(screen.getByRole('button',{name:'添加疾病'}));
  fireEvent.change(screen.getByRole('textbox',{name:'疾病名称'}),{target:{value:'糖尿病'}});
  fireEvent.click(screen.getByRole('button',{name:'保存'}));
  const tags=()=>document.querySelector('.intelligence .profile-tags') as HTMLElement;
  await waitFor(()=>expect(within(tags()).getByText('糖尿病')).toBeTruthy());
  expect(within(tags()).getByText('关节炎')).toBeTruthy();
  expect(within(tags()).getByText('腰突')).toBeTruthy();
  expect(tags().querySelectorAll('.ant-tag')).toHaveLength(3);
 });
 it('显示已保存的小数轮次分数和等级，后续AI回复不使客户分析过期，内部候选不覆盖',async()=>{
  businessFixture();const original=request.getMockImplementation()!;
  installMock(async(path,body,...args)=>{
   const response:any=await original(path,body,...args);
   if(path==='/business/customers/17/workbench-read'||path==='/business/customers/17/panel'){
    response.dynamics.current_round_score=59.5;response.dynamics.current_stage='LV3';
    response.dynamics.sync_context={profile_id:'profile-17',profile_version:2,conversation_id:'business-17',through_message_key:'key-3',analysis_revision:2};
    response.round_score_analysis={task_status:'completed',persistence_status:'unsupported',result:{current_round_score:99,current_stage:'LV5'}};
   }
   if(path==='/business/customers/17/analysis/status'){
    response.execution_owner='harness';response.customer_id='17';response.profile_id='profile-17';
    response.analyzed_through_seq=3;response.through_message_key='key-3';
    response.round_score_analysis={task_status:'completed',persistence_status:'unsupported',result:{current_round_score:99,current_stage:'LV5'}};
   }
   if(path==='/business/customers/17/messages'){
    response.items.find((row:any)=>row.role==='customer').message_key='key-3';
    response.latest_customer_message={through_message_seq:3,through_message_key:'key-3'};
   }
   return response;
  });
  mount(<BusinessPreview strict/>);
  const track=await screen.findByRole('img',{name:'已确认阶段：认可期，积分 59.5 分；已更新'});
  expect(track).toBeTruthy();
  expect(document.querySelector('.stage-level.current .stage-circle')?.textContent).toBe('认可期');
  expect(screen.queryByRole('img',{name:/积分 99 分/})).toBeNull();
 });
 it.each([
  {saved:null,binding:'matched',expected:'未评分'},
  {saved:0,binding:'matched',expected:'0%'},
  {saved:50,binding:'matched',expected:'50%'},
  {saved:100,binding:'matched',expected:'100%'},
  {saved:40.2,binding:'matched',expected:'40.2%'},
  {saved:40.2,binding:'missing',expected:'40.2%'},
  {saved:40.2,binding:'stale',expected:'40.2%'},
  {saved:40.2,binding:'newer_boundary',expected:'40.2%'},
 ])('购买意向保留同客户可用业务评分 $binding/$saved，空值统一提示且内部诊断不覆盖',async({saved,binding,expected})=>{
  businessFixture();const original=request.getMockImplementation()!;
  installMock(async(path,body,...args)=>{
   const response:any=await original(path,body,...args);
   if(path==='/business/customers/17/workbench-read'||path==='/business/customers/17/panel'){
    response.dynamics.purchase_intent_score=saved;
    response.dynamics.sync_context={profile_id:'profile-17',profile_version:2,conversation_id:'business-17',through_message_key:'key-3',analysis_revision:2};
    response.purchase_intent_analysis={task_status:'completed',persistence_status:'unsupported',
     result:{purchase_intent_score:95,evidence:'我要买'}};
   }
   if(path==='/business/customers/17/analysis/status'){
    response.execution_owner='upstream';response.analysis_owner='upstream';
    response.customer_id='17';response.profile_id='profile-17';
    response.analyzed_through_seq=['matched','newer_boundary'].includes(binding)?3:binding==='stale'?2:null;
    response.through_message_key=['matched','newer_boundary'].includes(binding)?'key-3':binding==='stale'?'key-2':null;
    response.purchase_intent_analysis={task_status:'completed',persistence_status:'unsupported',
     result:{purchase_intent_score:95,evidence:'我要买'}};
   }
   if(path==='/business/customers/17/messages'){
    response.items.find((row:any)=>row.role==='customer').message_key='key-3';
    response.latest_customer_message=binding==='newer_boundary'?{through_message_seq:5,through_message_key:'key-5'}:
     {through_message_seq:3,through_message_key:'key-3'};
   }
   return response;
  });
  mount(<BusinessPreview strict/>);await screen.findByText('已确认购买诉求');
  await waitFor(()=>expect(screen.getByLabelText('购买意向度').querySelector('.metric-reading')?.textContent)
   .toBe(expected));
  expect(screen.getByLabelText('预计复购率').querySelector('.metric-reading')?.textContent).toBe(expected);
  expect(screen.getByLabelText('预计复购率').className).toBe(screen.getByLabelText('购买意向度').className);
  expect(screen.queryByText('95%')).toBeNull();
 });

 it('销售接待面板正文隐藏句号并保留原始正文、链接和小数',async()=>{
  const original='可以参考 3.5。链接 https://store.example.com/v1.2。还有问题吗？等一下……';
  const fixture=businessFixture(original);
  const reply=fixture.messages['17'].items.find((row:any)=>row.role==='ai');
  reply.content=original;reply.delivery_part={part_id:'part1',type:'chat',text:original};
  mount(<BusinessPreview strict/>);await screen.findByText('已确认购买诉求');
  await waitFor(()=>expect(document.querySelector('.reception-card .script-copy')?.textContent)
   .toBe('可以参考 3.5链接 https://store.example.com/v1.2还有问题吗？等一下……'));
  expect(reply.content).toBe(original);
  expect(fixture.panel('17').dynamics.recommended_script).toBe(original);
 });
 it('销售接待面板固定欢迎正文保持原文且不作为本轮建议',async()=>{
  const fixture=businessFixture();
  const reply=fixture.messages['17'].items.find((row:any)=>row.role==='ai');
  reply.content='您好，很高兴为您服务。';reply.source_kind='frontend_welcome';
  reply.delivery_part={part_id:'welcome',type:'chat',text:reply.content};
  mount(<BusinessPreview strict/>);await screen.findByText('已确认购买诉求');
  await waitFor(()=>expect(document.querySelector('[data-message-id="reply-17"] .message-bubble')?.textContent).toBe('您好，很高兴为您服务。'));
  expect(document.querySelector('.reception-card .script-copy')?.textContent).toBe('实时分析中...');
  expect(screen.queryByRole('button',{name:'选用建议回复'})).toBeNull();
  expect(reply.content).toBe('您好，很高兴为您服务。');
 });

 it('切换客户时共用遮罩等待面板、消息和分析状态全部读取完成',async()=>{
  businessFixture();const original=request.getMockImplementation()!;
  const pendingReads=new Map<string,(()=>void)[]>();
  installMock((path,body,...args)=>{
   if(['/business/customers/18/workbench-read','/business/customers/18/messages','/business/customers/18/analysis/status'].includes(path))
    return new Promise(resolve=>pendingReads.set(path,[...(pendingReads.get(path)||[]),()=>{void Promise.resolve(original(path,body,...args)).then(resolve);}]));
   return original(path,body,...args);
  });
  mount(<BusinessPreview strict/>);await screen.findByText('已确认购买诉求');
  fireEvent.click(screen.getByRole('button',{name:'查看小陈的会话'}));
  expect(screen.getByRole('status',{name:'正在加载，请稍后...'})).toBeTruthy();
  expect(document.querySelectorAll('.customer-selection-mask')).toHaveLength(1);
  expect(document.querySelectorAll('.loading-ellipsis > span')).toHaveLength(3);
  expect(document.querySelector('.conversation')?.hasAttribute('inert')).toBe(true);
  await waitFor(()=>expect(pendingReads.size).toBe(3));
  await act(async()=>{pendingReads.get('/business/customers/18/workbench-read')!.forEach(resolve=>resolve());});
  expect(screen.getByRole('status',{name:'正在加载，请稍后...'})).toBeTruthy();
  await act(async()=>{pendingReads.get('/business/customers/18/messages')!.forEach(resolve=>resolve());});
  expect(screen.getByRole('status',{name:'正在加载，请稍后...'})).toBeTruthy();
  await act(async()=>{pendingReads.get('/business/customers/18/analysis/status')!.forEach(resolve=>resolve());});
  await waitFor(()=>expect(screen.queryByRole('status',{name:'正在加载，请稍后...'})).toBeNull());
  expect(document.querySelector('.conversation')?.hasAttribute('inert')).toBe(false);
  expect(document.querySelector('.intelligence')?.hasAttribute('inert')).toBe(false);
 });
 it('日志入口回读真实事件，切换客户不显示其他客户日志',async()=>{
  businessFixture();const original=request.getMockImplementation()!;
  installMock(async(path,body,...args)=>{
   if(path==='/business/customers/17/analysis/status')return {customer_id:'17',profile_id:'profile-17',conversation_id:'business-17',analysis_revision:2,
    analyzed_through_seq:4,pending:null,chatflow_insight:{report:{customer_id:'17',business_conversation_id:'business-17',
     request_id:'log-request-17',analysis_revision:2,through_seq:4,profile_id:'profile-17',profile_version:2,
     dynamics:{analysis_status:'READY',intent:'报告内的意图'},business_writeback:'confirmed'}}} as any;
   return original(path,body,...args);
  });
  mount(<BusinessWorkbenchPage/>);
  await screen.findByText('已确认购买诉求');
  expect(screen.queryByText('本轮工作流报告')).toBeNull();
  const chat=screen.getByRole('log',{name:'客户消息'});
  expect(within(chat).queryByText('AI销冠')).toBeNull();
  expect(chat.querySelector('.message-role-tag')).toBeNull();
  expect(chat.querySelector('.message-copy')).toBeTruthy();
  expect(chat.textContent).not.toContain('客户');
  expect(chat.textContent).not.toMatch(/2026-10-04/);
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('chatflow',{
   customer_id:'17',event:'node_started',request_id:'log-request-17',node_title:'接待分析节点'});});
  fireEvent.click(screen.getByRole('button',{name:'客户会话：查看系统操作日志'}));
  const dialog=await screen.findByRole('dialog');
  fireEvent.click(await within(dialog).findByRole('radio',{name:'事件列表'}));
  await within(dialog).findByText('REPLY_PERSISTED');
  expect(within(dialog).getAllByText('request-17').length).toBeGreaterThan(0);
  expect(within(dialog).queryByText('本轮工作流报告')).toBeNull();
  expect(within(dialog).queryByText('接待分析节点')).toBeNull();
  fireEvent.click(within(dialog).getByRole('button',{name:'关闭'}));
  await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  fireEvent.click(screen.getByRole('button',{name:'查看小陈的会话'}));
  await waitFor(()=>expect(screen.getByRole('button',{name:'查看小陈的会话'}).getAttribute('aria-pressed')).toBe('true'));
  fireEvent.click(screen.getByRole('button',{name:'客户会话：查看系统操作日志'}));
  const otherDialog=await screen.findByRole('dialog');
  expect(within(otherDialog).queryByText('接待分析节点')).toBeNull();
  expect(within(otherDialog).queryByText('本轮工作流报告')).toBeNull();
  fireEvent.click(await within(otherDialog).findByRole('radio',{name:'事件列表'}));
  await within(otherDialog).findByText('REPLY_PERSISTED');
  expect(within(otherDialog).getAllByText('request-18').length).toBeGreaterThan(0);
  expect(within(otherDialog).queryByText('request-17')).toBeNull();
 });
 it('历史review保持只读，未同步正文不进入聊天，正式回读后显示一次',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  const conversation=fixture.messages['17'];
  conversation.items.push({seq:5,message_id:'purchase5',role:'customer',content:'我要6瓶，请发购买入口',message_type:1});conversation.last_message_seq=5;
  conversation.local_visible=[{seq:null,message_id:'preview-original5',role:'ai',content:'这是已保存的原回复',message_type:1,source_kind:'generated_reply_preview',preview_after_seq:5,sync_status:'pending'}];
  installMock(async(path,body,...args)=>path==='/business/customers/17/analysis/status'?{
   customer_id:'17',conversation_id:'business-17',analysis_revision:2,analyzed_through_seq:5,execution_owner:'harness',analysis_owner:'upstream',pending:null,
   reply:{customer_id:'17',conversation_id:'business-17',request_id:'original5',through_seq:5,control_version:1,phase:'review',active:false,local_persisted:true,
    local_visible:false,business_synced:false,reason_code:'reply_sync_unconfirmed',score_submission:'committed'}} as any:original(path,body,...args));
  mount(<BusinessPreview strict/>);await screen.findByText('我要6瓶，请发购买入口');
  expect(screen.queryByRole('button',{name:'核对回复同步'})).toBeNull();
  expect(screen.queryByText('这是已保存的原回复')).toBeNull();
  conversation.items.push({seq:6,message_id:'original-reply5',role:'ai',content:'这是已保存的原回复',message_type:1});conversation.last_message_seq=6;
  fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));
  await screen.findByText('这是已保存的原回复');
  expect(document.querySelectorAll('[data-message-id="original-reply5"]')).toHaveLength(1);
  expect(fixture.calls.filter(call=>call.body)).toEqual([]);
 });
 it('旧review不能冻结新消息的新版本销售建议，也不提供补发入口',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;let fresh=false;
  const conversation=fixture.messages['17'];conversation.last_message_seq=5;
  conversation.items.push({seq:5,message_id:'customer5',role:'customer',content:'请发购买入口',message_type:1});
  installMock(async(path,body,...args)=>path==='/business/customers/17/analysis/status'?{
   customer_id:'17',conversation_id:'business-17',analysis_revision:2,analyzed_through_seq:fresh?6:5,execution_owner:'harness',analysis_owner:'upstream',pending:null,
   target_chatflow:{request_id:'historic5',status:'needs_review'},
   ...(fresh?{reply_workflow_version:'reply-execution-v1',generated_reply:{customer_id:'17',conversation_id:'business-17',request_id:'new6',input_revision:6,through_seq:6,control_version:1,covered_customer_message_ids:['customer6'],text:'新轮完整建议'}}:{}),
   reply:{customer_id:'17',conversation_id:'business-17',request_id:fresh?'new6':'historic5',input_revision:fresh?6:5,through_seq:fresh?6:5,
    control_version:1,phase:fresh?'suggested':'review',active:false,local_visible:false,business_synced:false,score_submission:'review'}} as any:original(path,body,...args));
  mount(<BusinessPreview strict/>);await screen.findByText('请发购买入口');
  expect(screen.queryByRole('button',{name:'核对回复同步'})).toBeNull();
  fresh=true;conversation.items.push({seq:6,message_id:'customer6',role:'customer',content:'补充最新数量',message_type:1});conversation.last_message_seq=6;
  fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));
  await screen.findByText('新轮完整建议');
  expect(screen.getByRole('log',{name:'客户消息'}).textContent).not.toContain('新轮完整建议');
  expect(fixture.calls.filter(call=>call.body)).toEqual([]);
 });
 it('缺少已保存回复或可恢复原因时保留刷新及接管入口，不展示回复同步核对',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  let persisted=false,reason='reply_sync_unconfirmed',statusReads=0;
  installMock(async(path,body,...args)=>{
   if(path==='/business/customers/17/analysis/status'){
    statusReads++;return {customer_id:'17',conversation_id:'business-17',analysis_revision:2,analyzed_through_seq:3,
     execution_owner:'harness',analysis_owner:'upstream',pending:null,processing_issue:null,
     reply:{customer_id:'17',conversation_id:'business-17',request_id:'original3',through_seq:3,control_version:1,
      phase:'review',active:false,local_persisted:persisted,local_visible:false,business_synced:false,
      reason_code:reason,score_submission:'committed'}} as any;
   }
   return original(path,body,...args);
  });
  mount(<BusinessPreview strict/>);
  await screen.findByRole('button',{name:'转人工'});
  expect(screen.queryByRole('button',{name:'核对回复同步'})).toBeNull();
  const reads=statusReads;persisted=true;reason='model_error';
  fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));
  await waitFor(()=>expect(statusReads).toBeGreaterThan(reads));
  expect(screen.queryByRole('button',{name:'核对回复同步'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'转人工'}));
  expect(within(await screen.findByRole('dialog')).getByRole('button',{name:'切换人工接待'})).toBeTruthy();
  expect(fixture.calls.some(call=>call.path.endsWith('/reply/recover')||call.body?.reception_mode==='HUMAN')).toBe(false);
 });
 it('保存结果在日志中展示应用事件与消息编号',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  installMock(async(path,body,...args)=>path==='/business/customers/17/analysis/status'?{
   customer_id:'17',profile_id:'profile-17',conversation_id:'business-17',analysis_revision:2,analyzed_through_seq:4,pending:null,
   chatflow_insight:{report:{customer_id:'17',business_conversation_id:'business-17',request_id:'report3',
    analysis_revision:2,through_seq:3,profile_id:'profile-17',profile_version:2,business_writeback:'confirmed',
    dynamics:{analysis_status:'READY'},delivery_plan:[fixture.messages['17'].items[1].delivery_part]}}} as any:original(path,body,...args));
  mount(<BusinessPreview strict/>);
  await screen.findByText('已确认购买诉求',{}, {timeout:10_000});
  fireEvent.click(screen.getByRole('button',{name:'客户会话：查看系统操作日志'}));
  const dialog=await screen.findByRole('dialog');
  fireEvent.click(await within(dialog).findByRole('radio',{name:'事件列表'}));
  await within(dialog).findByText('REPLY_PERSISTED');
  expect(within(dialog).getByText('回复已保存')).toBeTruthy();
  expect(within(dialog).getByText('应用事件')).toBeTruthy();
  fireEvent.click(within(dialog).getByText('事件详情'));
  expect(dialog.querySelector('pre')?.textContent).toContain('reply-17');
 });
 it('业务身份和资料来自回读，精简标题、人工接管/发送、交还AI与疾病维护复用业务接口',async()=>{
  const fixture=businessFixture();mount(<BusinessWorkbenchPage/>);
  await screen.findByRole('button',{name:'查看小林的会话'});
  await screen.findByText('已确认购买诉求');expect(screen.getByText('企业 A')).toBeTruthy();
  fireEvent.click(screen.getByText('加载更早消息',{exact:true}));await screen.findByText('以前的询问');
  const header=document.querySelector('.conversation .chat-header')!;
  expect(within(header as HTMLElement).getByRole('heading',{name:'小林'})).toBeTruthy();
  expect(within(header as HTMLElement).getByRole('link',{name:'客户对话'}).getAttribute('href')).toBe('#/chat?customer_id=17');
  expect(header.querySelector('.ant-avatar')).toBeNull();
  expect(within(header as HTMLElement).getByRole('button',{name:'刷新状态'})).toBeTruthy();
  expect(screen.queryByText('发送前切换人工接待')).toBeNull();
  fireEvent.click(screen.getByLabelText('添加疾病'));fireEvent.change(screen.getByLabelText('疾病名称'),{target:{value:'糖尿病'}});
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'保存'}));await waitFor(()=>expect(fixture.calls.some(call=>call.path.endsWith('/diseases')&&call.body.name==='糖尿病')).toBe(true));await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  expect(screen.queryByLabelText('AI自动回复')).toBeNull();
  expect((screen.getByRole('button',{name:'转人工'}) as HTMLButtonElement).disabled).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'转人工'}));
  fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button',{name:'取消'}));
  await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  expect(fixture.calls.some(call=>call.body?.reception_mode==='HUMAN')).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'转人工'}));
  fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button',{name:'切换人工接待'}));
  await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  expect(fixture.calls.filter(call=>call.path.endsWith('/messages')&&call.body)).toHaveLength(0);
  fireEvent.change(screen.getByLabelText('人工消息'),{target:{value:'我来跟进'}});
  fixture.setFailSend();fireEvent.click(screen.getByRole('button',{name:'发送'}));
  await screen.findByText('我来跟进');
  expect(fixture.calls.filter(call=>call.path.endsWith('/messages')&&call.body?.text==='我来跟进')).toHaveLength(2);
  // 消息回读可先于发送流程的 finally；等发送按钮解除 busy 后再交还 AI。
  await waitFor(()=>expect((screen.getByText('转 AI',{exact:true}).closest('button') as HTMLButtonElement).disabled).toBe(false));
  await waitFor(()=>expect(screen.getByText('转 AI',{exact:true}).closest('button')?.classList.contains('ant-btn-loading')).toBe(false));
  await act(async()=>{fireEvent.click(screen.getByText('转 AI',{exact:true}));});
  await waitFor(()=>expect(fixture.calls.some(call=>call.body?.reception_mode==='AUTO')).toBe(true));
  await waitFor(()=>expect((screen.getByText('转人工',{exact:true}).closest('button') as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'查看小陈的会话'}));await waitFor(()=>expect(screen.getByRole('button',{name:'查看小陈的会话'}).getAttribute('aria-pressed')).toBe('true'));
  fireEvent.change(screen.getByLabelText('搜索微信名'),{target:{value:'不存在'}});await screen.findByText('没有符合筛选条件的客户');
  fireEvent.click(screen.getByText('重置筛选',{exact:true}));expect(screen.getByRole('button',{name:'查看小林的会话'})).toBeTruthy();
 },120000);
 it('只读预览展示完整来源和候选分析，不调用消息发送或正式保存',async()=>{
  const fixture=businessFixture();mount(<BusinessPreview/>);
  await screen.findByText('销售实时动态');fireEvent.change(screen.getByLabelText('输入样例客户消息'),{target:{value:'想买药品 A'}});
  fireEvent.click(screen.getByText('分析本轮',{exact:true}));await screen.findByText('候选回复');expect(screen.getByText('发资料',{exact:false})).toBeTruthy();
  expect(fixture.calls.some(call=>call.path==='/business/sample/turn/evaluate'&&call.body.query==='想买药品 A')).toBe(true);
  expect(fixture.calls.some(call=>call.path.endsWith('/messages')&&call.body)).toBe(false);
  fireEvent.click(screen.getByText('清空上下文',{exact:true}));await waitFor(()=>expect(screen.queryByText('此前试跑的客户消息（仅作语义上下文，不累计正式分数）')).toBeNull());
  fireEvent.click(screen.getByRole('button',{name:/刷新$/}));await screen.findByRole('button',{name:'分析本轮'});
 });
 it('销售目录慢请求在连续通知后仍落盘并合并后续刷新',async()=>{
  businessFixture();const original=request.getMockImplementation()!;
  const pending:(()=>void)[]=[];
  installMock((path,body,...args)=>path.startsWith('/business/customers?page=')?
   new Promise(resolve=>pending.push(()=>resolve(original(path,body,...args)))):original(path,body,...args));
  mount(<BusinessPreview strict/>);
  await waitFor(()=>expect(pending).toHaveLength(1));
  for(let index=0;index<3;index++)await act(async()=>{
   TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17',kind:'created'});
  });
  expect(pending).toHaveLength(1);
  await act(async()=>{pending[0]();});
  await screen.findByRole('button',{name:'查看小林的会话'});
  await screen.findByText('已确认购买诉求');
  expect(pending).toHaveLength(2);
  await act(async()=>{pending[1]();});
  expect(pending).toHaveLength(2);
 });
 it('销售目录卸载后不应用慢结果或执行排队刷新',async()=>{
  businessFixture();const original=request.getMockImplementation()!;
  const pending:(()=>void)[]=[];
  installMock((path,body,...args)=>path.startsWith('/business/customers?page=')?
   new Promise(resolve=>pending.push(()=>resolve(original(path,body,...args)))):original(path,body,...args));
  const view=mount(<BusinessPreview strict/>);
  await waitFor(()=>expect(pending).toHaveLength(1));
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'});});
  view.unmount();await act(async()=>{pending[0]();});
  expect(pending).toHaveLength(1);
  expect(screen.queryByRole('button',{name:'查看小林的会话'})).toBeNull();
 });
 it('空客户与失败回读展示读取状态，恢复后由通知重新刷新',async()=>{
  const fixture=businessFixture();const restoredCustomers=fixture.customers.splice(0);mount(<BusinessPreview strict/>);
  await screen.findByText('暂无客户会话');
  expect(screen.getByText('选择客户会话，查看具体内容').closest('.customer-selection-mask')).toBeTruthy();
  expect(document.querySelector('.conversation')?.hasAttribute('inert')).toBe(true);
  expect(document.querySelector('.intelligence')?.hasAttribute('inert')).toBe(true);
  expect(document.querySelector('.conversations')?.hasAttribute('inert')).toBe(false);
  fixture.customers.push(...restoredCustomers);
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17',kind:'created'});});
  await screen.findByRole('button',{name:'查看小林的会话'});
  await waitFor(()=>expect(screen.queryByText('选择客户会话，查看具体内容')).toBeNull());
  expect(document.querySelector('.conversation')?.hasAttribute('inert')).toBe(false);
  expect(document.querySelector('.intelligence')?.hasAttribute('inert')).toBe(false);
  fireEvent.click(screen.getAllByRole('button',{name:'新建客户'})[0]);await screen.findByRole('dialog');
 });
});

describe('业务客户对话',()=>{
 it('客户日志仅暴露本轮原回复绑定，内部确认和错配状态不会替换它',async()=>{
  businessFixture();const original=request.getMockImplementation()!;
  const originalReply={customer_id:'17',conversation_id:'business-17',request_id:'original-sales3',through_seq:3,
   control_version:1,phase:'visible',active:false,local_visible:true,business_synced:true,score_submission:'committed'};
  let reply:any={...originalReply};let readError=false;
  installMock(async(path,body,...args)=>{
   if(path==='/business/customers/17/analysis/status'){
    if(readError)throw new Error('状态读取失败');
    return {reply,target_chatflow:{request_id:'internal-confirmation4',status:'completed'}} as any;
   }
   return original(path,body,...args);
  });
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount(<BusinessChatPage/>);
  const log=await screen.findByRole('log',{name:'客户视角消息'});
  await waitFor(()=>expect(log.getAttribute('data-sales-request-id')).toBe('original-sales3'));
  expect(log.getAttribute('data-sales-through-seq')).toBe('3');expect(log.getAttribute('data-sales-control-version')).toBe('1');
  expect(log.getAttribute('data-sales-phase')).toBe('visible');expect(log.getAttribute('data-sales-local-visible')).toBe('true');
  expect(log.getAttribute('data-sales-business-synced')).toBe('true');expect(log.getAttribute('data-sales-score-submission')).toBe('committed');
  for(const mismatch of [{customer_id:'18'},{conversation_id:'other-chat'},{control_version:2},
      {through_seq:2},{through_seq:4},{request_id:null}]){
   reply={...originalReply,...mismatch};
   await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'});});
   await waitFor(()=>expect(log.hasAttribute('data-sales-request-id')).toBe(false));
   expect(log.hasAttribute('data-sales-phase')).toBe(false);expect(log.hasAttribute('data-sales-business-synced')).toBe(false);
  }
  reply={...originalReply};
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'});});
  await waitFor(()=>expect(log.getAttribute('data-sales-request-id')).toBe('original-sales3'));
  readError=true;
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'});});
  await waitFor(()=>expect(log.hasAttribute('data-sales-request-id')).toBe(false));
 });
 it.each(['customer','workbench'] as const)('%s端忽略旧欢迎缓存，仅显示服务端欢迎，同步回读同ID不重复',async(view)=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  const conversation=fixture.messages['17'];
  conversation.frontend_welcome=null;conversation.items=[];conversation.last_message_seq=0;conversation.has_more=false;
  conversation.local_visible=[{message_id:'welcome-server-17',seq:null,role:'ai',content:'服务端正式欢迎',
   message_type:1,is_welcome:true,source_kind:'demo_local_visible',sync_status:'pending'}];
  rememberWelcome({customer_id:'17',conversation_id:'business-17',request_id:'obsolete-welcome',
   user_source:'OTHER',sent_at:'2026-10-06T00:00:00Z'});
  let release:()=>void=()=>{};
  const blocked=new Promise<void>(resolve=>{release=resolve;});
  let hold=true;
  installMock(async(path,body,...args)=>{
   if(path==='/business/customers/17/messages'&&!body&&hold)await blocked;
   return original(path,body,...args);
  });
  window.history.replaceState(null,'',view==='customer'?'/#/chat?customer_id=17':'/#/');
  mount(view==='customer'?<BusinessChatPage/>:<BusinessPreview strict/>);
  await screen.findByRole('button',{name:view==='customer'?'以小林的身份对话':'查看小林的会话'});
  expect(screen.queryByText('您好，很高兴为您服务。')).toBeNull();
  await act(async()=>{hold=false;release();});
  const log=screen.getByRole('log',{name:view==='customer'?'客户视角消息':'客户消息'});
  await within(log).findByText('服务端正式欢迎');
  expect(within(log).getAllByText('服务端正式欢迎')).toHaveLength(1);
  expect(screen.queryByText('您好，很高兴为您服务。')).toBeNull();
  // GET can briefly return a synced message alongside its pending local projection.
  conversation.items=[{...conversation.local_visible[0],seq:1}];conversation.last_message_seq=1;
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'});});
  if(view==='customer')await waitFor(()=>expect(document.querySelector('[data-message-id="welcome-server-17"][data-message-seq="1"]')).toBeTruthy());
  expect(within(log).getAllByText('服务端正式欢迎')).toHaveLength(1);
  conversation.local_visible=[];
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'});});
  expect(await within(log).findAllByText('服务端正式欢迎')).toHaveLength(1);
 });
 it.each(['customer','workbench'] as const)('%s端在工作台创建返回null欢迎回执后立即读消息，同客户幂等回执也会刷新',async(view)=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  const conversation=fixture.messages['17'];
  conversation.items=[];conversation.local_visible=[];conversation.last_message_seq=0;conversation.has_more=false;
  installMock(async(path,body,...args)=>{
   if(path==='/business/demo-customers'){
    conversation.frontend_welcome=null;
    conversation.local_visible=[{message_id:'welcome-created-17',seq:null,role:'ai',content:'创建后正式欢迎',
     message_type:1,is_welcome:true,source_kind:'demo_local_visible',sync_status:'pending'}];
    return {customer_id:'17',conversation_id:'business-17',display_name:'小林',welcome_status:'queued',frontend_welcome:null} as any;
   }
   return original(path,body,...args);
  });
  vi.spyOn(window,'open').mockReturnValue(null);
  window.history.replaceState(null,'','/#/');
  const page=mount(<BusinessPreview strict/>);
  await screen.findByRole('button',{name:'查看小林的会话'});
  await waitFor(()=>expect(fixture.calls.some(call=>call.path==='/business/customers/17/messages')).toBe(true));
  const reads=fixture.calls.filter(call=>call.path==='/business/customers/17/messages').length;
  fireEvent.click(screen.getByRole('button',{name:'新建客户'}));
  const dialog=await screen.findByRole('dialog');
  await within(dialog).findByText('短信');
  fireEvent.change(within(dialog).getByLabelText('客户昵称 *'),{target:{value:'小林'}});
  fireEvent.click(within(dialog).getByRole('button',{name:'创建客户'}));
  await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  if(view==='customer'){
   await waitFor(()=>expect(window.location.hash).toBe('#/chat?customer_id=17'));
   page.rerender(<BusinessChatPage/>);
  }
  await screen.findByText('创建后正式欢迎');
  expect(screen.getAllByText('创建后正式欢迎')).toHaveLength(1);
  expect(fixture.calls.filter(call=>call.path==='/business/customers/17/messages').length).toBeGreaterThan(reads);
  expect(localStorage.getItem('ai-sales-frontend-welcome-v1:17')).toBeNull();
 });
 it('欢迎仍同步中时保留客户原文气泡和原消息ID，409后原请求自动重试',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  const conversation=fixture.messages['17'];
  conversation.delivery_channel='web';
  conversation.frontend_welcome=null;conversation.items=[];conversation.last_message_seq=0;conversation.has_more=false;
  conversation.local_visible=[{message_id:'welcome-pending-17',seq:null,role:'ai',content:'同步中的正式欢迎',
   message_type:1,is_welcome:true,source_kind:'demo_local_visible',sync_status:'pending'}];
  const writes:any[]=[];let first=true;
  installMock(async(path,body,...args)=>{
   if(path==='/business/customers/17/demo-customer-messages'){
    writes.push(body);
    if(first){first=false;throw Error('欢迎语仍在同步，请稍后重试');}
    // Successful retry follows the welcome's durable sync, so its original ID
    // now precedes the accepted customer message in the formal sequence.
    conversation.items=[{...conversation.local_visible[0],seq:1,sync_status:'synced'}];
    conversation.local_visible=[];conversation.last_message_seq=1;
   }
   return original(path,body,...args);
  });
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount(<BusinessChatPage/>);
  await screen.findByText('同步中的正式欢迎');
  fireEvent.change(screen.getByLabelText('客户消息内容'),{target:{value:'我的膝盖疼了半年'}});
  fireEvent.click(screen.getByRole('button',{name:/发送$/}));
  await waitFor(()=>expect(writes).toHaveLength(1));
  const pending=JSON.parse(sessionStorage.getItem('ai-sales-business-customer-outbox-v1')||'[]');
  expect(pending).toHaveLength(1);expect(pending[0].text).toBe('我的膝盖疼了半年');
  const firstId=pending[0].clientMessageId;
  expect(await screen.findByText('我的膝盖疼了半年')).toBeTruthy();
  expect(document.querySelector('[data-client-message-id="'+firstId+'"]')?.hasAttribute('data-message-id')).toBe(false);
  await waitFor(()=>expect(writes).toHaveLength(2),{timeout:12_000});
  expect(writes[1]).toEqual(writes[0]);expect(writes[1].client_message_id).toBe(firstId);
  await waitFor(()=>expect(sessionStorage.getItem('ai-sales-business-customer-outbox-v1')).toBe('[]'));
  expect(await screen.findAllByText('我的膝盖疼了半年')).toHaveLength(1);
  expect(screen.getAllByText('同步中的正式欢迎')).toHaveLength(1);
 });
 it('欢迎语及客户发送后不展示后台执行状态',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  const conversation=fixture.messages['17'];
  conversation.delivery_channel='web';
  conversation.items=[];conversation.last_message_seq=0;conversation.has_more=false;
  conversation.frontend_welcome={customer_id:'17',conversation_id:'business-17',request_id:'welcome-17',
   user_source:'OTHER',sent_at:'2026-10-06T00:00:00Z'};
  installMock(async(path,body,...args)=>{
   if(path==='/business/customers/17/analysis/status')return {reply:{customer_id:'17',
    conversation_id:'business-17',request_id:null,through_seq:conversation.last_message_seq,
    control_version:1,phase:'processing',active:true,reason_code:null,retry_after_ms:null,
    local_visible:false,business_synced:false,score_submission:'not_applicable'}} as any;
   return original(path,body,...args);
  });
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount(<BusinessChatPage/>);
  await screen.findByText('您好，很高兴为您服务。');
  await waitFor(()=>expect((screen.getByLabelText('客户消息内容') as HTMLTextAreaElement).disabled).toBe(false));
  expect(screen.queryByRole('status',{name:'顾问正在输入'})).toBeNull();
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'});});
  expect(screen.queryByRole('status',{name:'顾问正在输入'})).toBeNull();
  fireEvent.change(screen.getByLabelText('客户消息内容'),{target:{value:'我的膝盖疼'}});
  fireEvent.click(screen.getByRole('button',{name:/发送$/}));
  await screen.findByText('我的膝盖疼');
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'});});
  expect(screen.queryByRole('status',{name:'顾问正在输入'})).toBeNull();
 });
 it('原结果核对时客户页只显示正式消息，不显示内部状态或错误',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  fixture.messages['17'].items.push({seq:5,message_id:'customer5',role:'customer',content:'请发购买入口',message_type:1});
  fixture.messages['17'].last_message_seq=5;
  installMock(async(path,body,...args)=>path==='/business/customers/17/analysis/status'?{
   target_chatflow:{request_id:'original5',status:'needs_review'},
   result_reconciliation:{active:true,request_id:'original5',customer_id:'17',conversation_id:'business-17',
    through_seq:5,control_version:1,state:'waiting',reason_code:'original_run_running'},
   reply:{customer_id:'17',conversation_id:'business-17',request_id:null,through_seq:5,control_version:1,
    phase:'idle',active:false,local_visible:false,business_synced:false,score_submission:'not_applicable'}} as any:original(path,body,...args));
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount(<BusinessChatPage/>);
  await screen.findByText('请发购买入口');
  expect(screen.queryByRole('status',{name:'顾问正在输入'})).toBeNull();
  expect(screen.queryByText('正在核对原工作流结果')).toBeNull();
  expect(screen.queryByText('工作流结果待核对，自动分析已暂停')).toBeNull();
 });
 it('固定客户会话发送回执、完整资料、旧历史和切换客户不串档',async()=>{
  const fixture=businessFixture();fixture.messages['17'].delivery_channel='web';
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount(<BusinessChatPage/>);
  await screen.findByText('回复正文',{exact:false});expect(screen.getAllByText('完整段落',{exact:false}).length).toBe(1);
  fireEvent.click(screen.getByText('加载更早消息',{exact:true}));await screen.findByText('以前的询问');
  fireEvent.change(screen.getByLabelText('客户消息内容'),{target:{value:'咨询新问题'}});fireEvent.keyDown(screen.getByLabelText('客户消息内容'),{key:'Enter',shiftKey:false,isComposing:false});
  await waitFor(()=>expect(fixture.calls.some(call=>call.path.endsWith('/demo-customer-messages')&&call.body.text==='咨询新问题')).toBe(true));
  await screen.findByText('咨询新问题');expect(sessionStorage.getItem('ai-sales-business-customer-outbox-v1')).toBe('[]');
  fireEvent.click(screen.getByRole('button',{name:'以小陈的身份对话'}));await waitFor(()=>expect(window.location.hash).toContain('customer_id=18'));
  await waitFor(()=>expect(screen.queryByText('咨询新问题')).toBeNull());
  const source=TestEventSource.instances.at(-1)!;await act(async()=>{source.emit('activity',{customer_id:'18'});});
  expect(fixture.calls.filter(call=>call.path==='/business/customers/18/messages').length).toBeGreaterThan(0);
 });
 it('网络结果不确定时保留原请求，自动或人工重试复用客户与消息ID',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;let first=true;
  fixture.messages['17'].delivery_channel='web';
  installMock(async(path,body,...args)=>{if(path.endsWith('/demo-customer-messages')&&first){first=false;throw Error('请求超时，状态待核实');}return original(path,body,...args);});
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount(<BusinessChatPage/>);await screen.findByText('回复正文',{exact:false});
  fireEvent.change(screen.getByLabelText('客户消息内容'),{target:{value:'保留原消息'}});fireEvent.click(screen.getByRole('button',{name:/发送$/}));
  await waitFor(()=>expect(JSON.parse(sessionStorage.getItem('ai-sales-business-customer-outbox-v1')||'[]')).toHaveLength(1));
  const originalId=JSON.parse(sessionStorage.getItem('ai-sales-business-customer-outbox-v1')!)[0].clientMessageId;
  const manualRetry=screen.queryByText(/^重试未确认消息/);if(manualRetry){await waitFor(()=>expect((manualRetry.closest('button') as HTMLButtonElement).disabled).toBe(false));fireEvent.click(manualRetry);}
  await waitFor(()=>expect(fixture.calls.some(call=>call.path.endsWith('/demo-customer-messages')&&call.body.client_message_id===originalId)).toBe(true),{timeout:12000});
 });
});

describe('完整本地客户对话核心流程',()=>{
 it('消息读回与发送幂等ID可核验，失败消息原文可重试，客户草稿独立',async()=>{
  const first=makeCustomer({id:'local-a',username:'小刘'}),second=makeCustomer({id:'local-b',username:'小李'});
  const details:Record<string,any>={'local-a':makeDetail(first),'local-b':makeDetail(second)};const writes:any[]=[];let fail=true;
  installMock(async(path,body)=>{
   if(path==='/config')return makeConfig() as any;if(path==='/customers')return {customers:[first,second]} as any;
   if(path.endsWith('/operations')){writes.push(body);if(fail){fail=false;throw Error('offline');}const id=path.split('/')[2];details[id].messages.push({id:'new-message',role:'user',content:(body as any).query,status:'received',created_at:new Date().toISOString(),job_id:'job1',client_message_id:(body as any).client_message_id});return {job:{id:'job1'}} as any;}
   return details[path.split('/')[2]];
  });
  mount(<ChatPage/>);await screen.findByRole('button',{name:'以小刘的身份对话'});await screen.findByText('我想再买一盒');
  const textbox=screen.getByLabelText('客户消息内容');fireEvent.change(textbox,{target:{value:'失败后重试原请求'}});fireEvent.click(screen.getByRole('button',{name:/发送$/}));
  await waitFor(()=>expect(writes).toHaveLength(1));await waitFor(()=>expect((textbox as HTMLTextAreaElement).value).toBe('失败后重试原请求'));
  fireEvent.click(screen.getByRole('button',{name:/发送$/}));await waitFor(()=>expect(writes).toHaveLength(2));expect(writes[0].client_message_id).toBe(writes[1].client_message_id);
  fireEvent.click(screen.getByRole('button',{name:'以小李的身份对话'}));await waitFor(()=>expect(screen.getByRole('button',{name:'以小李的身份对话'}).getAttribute('aria-pressed')).toBe('true'));
  expect((screen.getByLabelText('客户消息内容') as HTMLTextAreaElement).value).toBe('');
 });
 it('无客户时提示新建，不显示可发送的会话',async()=>{
  installMock(async path=>path==='/config'?makeConfig() as any:{customers:[]} as any);mount(<ChatPage/>);await screen.findByText('还没有客户，请先在销售工作台新建测试客户。');expect(screen.queryByRole('textbox',{name:'客户消息内容'})).toBeNull();
 });
});

describe('会话验证与附件发送',()=>{
 it('业务回读客户归属不符时禁用发送，不允许跨客户投递',async()=>{
  const fixture=businessFixture();const implementation=request.getMockImplementation()!;
  installMock(async(path,...args)=>path==='/business/customers/17/messages'?{...fixture.messages['17'],customer_id:'18'}:implementation(path,...args));
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount(<BusinessChatPage/>);
  await screen.findByRole('button',{name:'以小林的身份对话'});
  await waitFor(()=>expect((screen.getByLabelText('客户消息内容') as HTMLTextAreaElement).disabled).toBe(true));
  expect(fixture.calls.some(call=>call.path.endsWith('/demo-customer-messages'))).toBe(false);
 });
 it('图片上传展示草稿，删除后可再次上传，发送只提交已成功的附件ID',async()=>{
  const customer=makeCustomer({id:'with-image',username:'图片客户'});const detail=makeDetail(customer);const calls:any[]=[];
  installMock(async(path,body)=>{calls.push({path,body});
   if(path==='/config')return makeConfig() as any;if(path==='/customers')return {customers:[customer]} as any;
   if(path.endsWith('/images'))return {image:{id:'image1',name:'photo.png',url:'/uploads/photo.png',mime_type:'image/png',size:1}} as any;
   if(path.endsWith('/operations'))return {job:{id:'job1'}} as any;return detail as any;
  });
  const {container}=mount(<ChatPage/>);await screen.findByText('我想再买一盒');
  const selectImage=()=>fireEvent.change(container.querySelector<HTMLInputElement>('input[type=file]')!,{target:{files:[new File(['image'],'photo.png',{type:'image/png'})]}});
  selectImage();await screen.findByRole('button',{name:'移除图片 photo.png'});await screen.findByAltText('photo.png');
  fireEvent.click(screen.getByRole('button',{name:'移除图片 photo.png'}));await waitFor(()=>expect(screen.queryByAltText('photo.png')).toBeNull());
  selectImage();await screen.findByAltText('photo.png');fireEvent.keyDown(screen.getByLabelText('客户消息内容'),{key:'Enter'});
  await waitFor(()=>expect(calls.find(call=>call.path.endsWith('/operations'))?.body.image_ids).toEqual(['image1']));
  expect(calls.filter(call=>call.path.endsWith('/images'))).toHaveLength(2);
 });
 it('工作台接口失败时显示读取失败，点击刷新能重新恢复业务资料',async()=>{
  const fixture=businessFixture();const implementation=request.getMockImplementation()!;let broken=true;
  installMock(async(path,...args)=>{if(broken&&path.includes('workbench-read'))throw Error('业务资料暂不可用');return implementation(path,...args);});
  mount(<BusinessPreview strict/>);
  await screen.findByRole('img',{name:'积分与阶段待确认；积分读取失败，待核实'});broken=false;
  fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));await screen.findByText('已确认购买诉求');
  expect(fixture.calls.some(call=>call.path.endsWith('workbench-read'))).toBe(true);
 });
});

 describe('F01 F03 F05 故障恢复',()=>{
 it('SSE兜底与密集活动不废弃12秒在途读取，完整批次仍可显示',async()=>{
  businessFixture();const original=request.getMockImplementation()!;
  const releases:(()=>void)[]=[];let block=true;
  installMock((path,body,...args)=>{
   if(block&&!body&&/\/17\/(workbench-read|messages|analysis\/status)$/.test(path))
    return new Promise(resolve=>releases.push(()=>{void Promise.resolve(original(path,body,...args)).then(resolve);}));
   return original(path,body,...args);
  });
  mount(<BusinessPreview strict/>);
  await waitFor(()=>expect(releases).toHaveLength(3));
  const events=TestEventSource.instances.at(-1)!;
  events.dispatchEvent(new Event('error'));
  // Wait through one real 10s fallback while the successful GETs remain in flight.
  await act(async()=>{await new Promise(resolve=>setTimeout(resolve,12_000));});
  await act(async()=>{for(let i=0;i<10;i++)events.emit('activity',{customer_id:'17'});});
  expect(releases).toHaveLength(3);
  block=false;await act(async()=>{releases.forEach(release=>release());});
  await screen.findByText('已确认购买诉求');
  expect(screen.queryByRole('status',{name:'正在加载，请稍后...'})).toBeNull();
 },30_000);
 it('刷新保持原客户，更新更晚的其他客户不替换选择',async()=>{
  const fixture=businessFixture();const view=mount(<BusinessPreview strict/>);
  await screen.findByText('已确认购买诉求');
  fireEvent.click(screen.getByRole('button',{name:'查看小陈的会话'}));
  await waitFor(()=>expect(screen.queryByRole('status',{name:'正在加载，请稍后...'})).toBeNull());
  fixture.customers[0].last_message!.sent_at='2026-10-10T23:00:00Z';
  view.unmount();mount(<BusinessPreview strict/>);
  await waitFor(()=>expect(screen.getByRole('button',{name:'查看小陈的会话'}).getAttribute('aria-pressed')).toBe('true'));
  await waitFor(()=>expect(document.querySelector('.profile-name')?.textContent).toBe('小陈'));
 });
 it('明确无效客户显示不可用，不自动跳到另一客户',async()=>{
  businessFixture();window.history.replaceState(null,'','/#/?customer_id=999');
  mount(<BusinessPreview strict/>);
  await screen.findByText('所选客户在当前账号下不可用，请重新选择客户');
  expect(request.mock.calls.some(([path])=>path.includes('/999/'))).toBe(false);
  expect(screen.getByRole('button',{name:'查看小林的会话'}).getAttribute('aria-pressed')).toBe('false');
 });
 it('消息或分析归属错误不会混入面板',async()=>{
  businessFixture();const original=request.getMockImplementation()!;
  installMock(async(path,body,...args)=>{
   if(path==='/business/customers/17/analysis/status')return {customer_id:'18',conversation_id:'business-18',analysis_revision:2,analyzed_through_seq:4,pending:null} as any;
   return original(path,body,...args);
  });
  mount(<BusinessPreview strict/>);
  await screen.findByText('读取会话归属不一致');
  expect(screen.queryByText('已确认购买诉求')).toBeNull();
 });
 it('人工已写入丢响应后，改草稿、切换与刷新仍核对原ID正文且只保存一次',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  const posted:any[]=[];let fail=true;const committed=new Map<string,any>();
  installMock(async(path,body,...args)=>{
   if(path==='/business/customers/18/messages'&&body){
    posted.push(structuredClone(body));const b=body as any;
    if(!committed.has(b.client_message_id)){
     committed.set(b.client_message_id,b);fixture.messages['18'].items.push({seq:++fixture.messages['18'].last_message_seq,message_id:'only-human',role:'human',content:b.text,message_type:1});
    }
    if(fail){fail=false;throw new Error('响应丢失');}
    return {message_id:'only-human',conversation_id:'business-18',already_visible:true} as any;
   }
   return original(path,body,...args);
  });
  const view=mount(<BusinessPreview strict/>);await screen.findByText('已确认购买诉求');
  fireEvent.click(screen.getByRole('button',{name:'查看小陈的会话'}));
  await waitFor(()=>expect(screen.getByRole('textbox',{name:'人工消息'}).hasAttribute('disabled')).toBe(false));
  fireEvent.change(screen.getByRole('textbox',{name:'人工消息'}),{target:{value:'原人工正文'}});
  // Await the async preflight/write before querying its recovery state.
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'发送'}));});
  await screen.findByRole('button',{name:'发送'});
  expect(screen.queryByRole('button',{name:'核对原消息'})).toBeNull();
  fireEvent.change(screen.getByRole('textbox',{name:'人工消息'}),{target:{value:'新的草稿'}});
  fireEvent.click(screen.getByRole('button',{name:'查看小林的会话'}));
  fireEvent.click(screen.getByRole('button',{name:'查看小陈的会话'}));
  await screen.findByRole('button',{name:'发送'});
  expect(screen.queryByRole('button',{name:'核对原消息'})).toBeNull();
  view.unmount();mount(<BusinessPreview strict/>);
  await waitFor(()=>expect(screen.getByRole('button',{name:'发送'}).hasAttribute('disabled')).toBe(false));
  const recover=screen.getByRole('button',{name:'发送'});
  expect(screen.queryByRole('button',{name:'核对原消息'})).toBeNull();
  fireEvent.click(recover);
  await screen.findByRole('button',{name:'发送'});
  expect(posted).toHaveLength(2);expect(posted[1]).toEqual(posted[0]);expect(committed.size).toBe(1);
  fireEvent.change(screen.getByRole('textbox',{name:'人工消息'}),{target:{value:'下一条'}});
  fireEvent.click(screen.getByRole('button',{name:'发送'}));
  await waitFor(()=>expect(posted).toHaveLength(3));
  expect(posted[2].client_message_id).not.toBe(posted[0].client_message_id);
 },120_000);
 });

describe('F01 F03 F05 版本与作用域守卫',()=>{
 it('同会话不同分析修订隐藏旧READY动态',async()=>{
  businessFixture();const original=request.getMockImplementation()!;
  installMock(async(path,body,...args)=>path==='/business/customers/17/analysis/status'?
   {conversation_id:'business-17',analysis_revision:3,analyzed_through_seq:4,pending:null} as any:original(path,body,...args));
  mount(<BusinessPreview strict/>);
  await waitFor(()=>expect(screen.queryByRole('status',{name:'正在加载，请稍后...'})).toBeNull());
  expect(screen.queryByText('已确认购买诉求')).toBeNull();
  expect(screen.queryByText('核对数量',{exact:true})).toBeNull();
 });
 it('人工CAS核对途中换连接，不把原提交发送到新作用域',async()=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  let connection='old',reads=0,release!:()=>void;const posts:any[]=[];
  installMock((path,body,...args)=>{
   if(path==='/business/identity')return Promise.resolve({user_id:'2',enterprise_id:'5',connection_id:connection}) as any;
   if(new URL(path,'http://test').pathname==='/business/customers')return original(path,body,...args).then((value:any)=>({...value,
    identity:{user_id:'2',enterprise_id:'5',connection_id:connection}}));
   if(path==='/business/customers/18/messages'&&!body){reads++;
    if(reads===3)return new Promise(resolve=>{release=()=>{void Promise.resolve(original(path,body,...args)).then(resolve);};});
   }
   if(path==='/business/customers/18/messages'&&body){posts.push(body);return Promise.reject(new Error('会话模式或消息已变化'));}
   return original(path,body,...args);
  });
  mount(<BusinessPreview strict/>);await screen.findByText('已确认购买诉求');
  fireEvent.click(screen.getByRole('button',{name:'查看小陈的会话'}));
  await waitFor(()=>expect(screen.getByRole('textbox',{name:'人工消息'}).hasAttribute('disabled')).toBe(false));
  fireEvent.change(screen.getByRole('textbox',{name:'人工消息'}),{target:{value:'冻结正文'}});
  fireEvent.click(screen.getByRole('button',{name:'发送'}));
  await waitFor(()=>expect(release).toBeTypeOf('function'));
  connection='new';sessionStorage.setItem(`ai-sales-selected-v1:${JSON.stringify([location.origin,'new','5','2'])}`,'18');
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:null});});
  await waitFor(()=>expect(request.mock.calls.filter(([path])=>path.includes('/18/snapshot?')).length).toBeGreaterThan(1));
  expect(request.mock.calls.some(([path])=>path==='/business/identity')).toBe(false);
  await waitFor(()=>expect(document.querySelector('.profile-name')?.textContent).toBe('小陈'));
  await act(async()=>{release();});
  expect(posts).toHaveLength(1);
  expect([...Array(sessionStorage.length)].map((_,i)=>sessionStorage.key(i)).some(key=>key?.includes('old')&&key?.includes('human-outbox'))).toBe(true);
  expect(fixture.messages['18'].items.some((row:any)=>row.content==='冻结正文')).toBe(false);
 });
 it('甲的迟到批次不覆盖已选乙的面板',async()=>{
  businessFixture();const original=request.getMockImplementation()!;const releases:(()=>void)[]=[];
  installMock((path,body,...args)=>!body&&/\/17\/(workbench-read|messages|analysis\/status)$/.test(path)?
   new Promise(resolve=>releases.push(()=>{void Promise.resolve(original(path,body,...args)).then(resolve);})):original(path,body,...args));
  mount(<BusinessPreview strict/>);await waitFor(()=>expect(releases).toHaveLength(3));
  fireEvent.click(screen.getByRole('button',{name:'查看小陈的会话'}));
  await waitFor(()=>expect(document.querySelector('.profile-name')?.textContent).toBe('小陈'));
  await act(async()=>{releases.forEach(resolve=>resolve());});
  expect(document.querySelector('.profile-name')?.textContent).toBe('小陈');
  expect(screen.getByRole('button',{name:'查看小陈的会话'}).getAttribute('aria-pressed')).toBe('true');
 });
});

describe('正式回复与生成预览隔离',()=>{
 it.each(['customer','sales'] as const)('%s页面忽略取消前后的SSE生成正文，迟到事件不产生气泡',async page=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  const conversation=fixture.messages['17'];const text='取消前已生成的完整正文';
  conversation.items.push({seq:5,message_id:'customer5',role:'customer',content:'本轮客户问题',message_type:1});
  conversation.last_message_seq=5;
  let cancelled=false;
  installMock(async(path,body,...args)=>path==='/business/customers/17/analysis/status'?{
   conversation_id:'business-17',analysis_revision:2,analyzed_through_seq:5,pending:null,sentence_stream:null,
   reply:{customer_id:'17',conversation_id:'business-17',request_id:'cancel5',through_seq:5,control_version:1,
    phase:cancelled?'cancelled':'processing',active:!cancelled,local_visible:false,business_synced:false,
    score_submission:'pending',reason_code:cancelled?'reception_changed':null,retry_after_ms:null}} as any:original(path,body,...args));
  window.history.replaceState(null,'','/#/chat?customer_id=17');
  mount(page==='customer'?<BusinessChatPage/>:<BusinessPreview strict/>);
  await screen.findByText('本轮客户问题');
  const complete={customer_id:'17',conversation_id:'business-17',control_version:1,through_seq:5,request_id:'cancel5',
   event:'sentence_stream_finished',state:'complete',stream_revision:1,full_text:text,
   streaming_delivery:true,reply_message_id:'preview-cancel5',business_sync_state:'pending'};
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('chatflow',complete);});
  expect(document.querySelector('[data-reply-stream="cancel5"]')).toBeNull();
  cancelled=true;
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'});});
  await waitFor(()=>expect(document.querySelector('[data-reply-stream="cancel5"]')).toBeNull());
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('chatflow',complete);});
  expect(document.querySelector('[data-reply-stream="cancel5"]')).toBeNull();
  expect(screen.queryByText(text)).toBeNull();
  expect(fixture.calls.some(call=>call.body&&/\/messages$/.test(call.path))).toBe(false);
 });
 it.each(['customer','sales'] as const)('%s页面收到生成完成事件不将其投影为正式消息',async page=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  const conversation=fixture.messages['17'];const text='事件触发的完整回复。\n保留第二段。';
  conversation.items.push({seq:5,message_id:'customer5',role:'customer',content:'这一盒多少元',message_type:1});
  conversation.last_message_seq=5;
  installMock(async(path,body,...args)=>path==='/business/customers/17/analysis/status'?{
   conversation_id:'business-17',analysis_revision:2,analyzed_through_seq:5,pending:null,
   reply:{customer_id:'17',conversation_id:'business-17',request_id:'event5',through_seq:5,control_version:1,
    phase:'processing',active:true,local_visible:false,business_synced:false,score_submission:'pending',reason_code:null,retry_after_ms:null}} as any:original(path,body,...args));
  window.history.replaceState(null,'','/#/chat?customer_id=17');
  mount(page==='customer'?<BusinessChatPage/>:<BusinessPreview strict/>);
  await screen.findByText('这一盒多少元');
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('chatflow',{
   customer_id:'17',conversation_id:'business-17',control_version:1,through_seq:5,request_id:'event5',
   event:'sentence_stream_finished',state:'complete',stream_revision:1,full_text:text,
   streaming_delivery:true,reply_message_id:'preview-event5',business_sync_state:'pending'});});
  expect(document.querySelector('[data-reply-stream="event5"]')).toBeNull();
  expect(screen.queryByText(text)).toBeNull();
  expect(document.querySelector('.typing-message')).toBeNull();
  expect(screen.queryByRole('status',{name:'顾问正在输入'})).toBeNull();
  expect(fixture.calls.some(call=>call.body&&/\/messages$/.test(call.path))).toBe(false);
 });

 it.each(['customer','sales'] as const)('%s页面在业务未确认时不显示生成预览，正式记录确认后显示一份',async page=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  const text='本轮完整回复第一段。\n第二段保留原文。';
  const conversation=fixture.messages['17'];
  conversation.items.push({seq:5,message_id:'customer5',role:'customer',content:'请说明单买价格',message_type:1});
  conversation.last_message_seq=5;
  conversation.local_visible=[{seq:null,message_id:'preview-original5',role:'ai',content:text,message_type:1,
   preview_after_seq:5,source_kind:'generated_reply_preview',sync_status:'pending',
   delivery_part:{streaming_delivery:true,type:'chat',text}}];
  let confirmed=false;
  installMock(async(path,body,...args)=>{
   if(path==='/business/customers/17/analysis/status')return {conversation_id:'business-17',analysis_revision:2,
    analyzed_through_seq:5,pending:null,sentence_stream:{request_id:'original5',conversation_id:'business-17',
     control_version:1,through_seq:5,state:'complete',draft_text:text,delivered_count:0,streaming_delivery:true,
     stream_revision:1,reply_message_id:'preview-original5',business_sync_state:confirmed?'confirmed':'pending'},
    reply:{customer_id:'17',conversation_id:'business-17',request_id:'original5',through_seq:5,control_version:1,
     phase:confirmed?'visible':'processing',active:!confirmed,local_visible:true,business_synced:confirmed,
     local_persisted:true,score_submission:'pending',reason_code:null,retry_after_ms:null}} as any;
   return original(path,body,...args);
  });
  window.history.replaceState(null,'','/#/chat?customer_id=17');
  mount(page==='customer'?<BusinessChatPage/>:<BusinessPreview strict/>);
  await screen.findByText('请说明单买价格');
  expect(document.querySelector('[data-message-id="preview-original5"]')).toBeNull();
  expect(document.querySelector('[data-reply-stream="original5"]')).toBeNull();
  expect(screen.queryByRole('status',{name:'顾问正在输入'})).toBeNull();
  expect(document.querySelector('.typing-message')).toBeNull();
  expect(screen.queryByText('同步中',{exact:true})).toBeNull();
  confirmed=true;
  // Retain the stale local preview in this response to exercise identity-based replacement.
  conversation.items.push({seq:6,message_id:'formal-original5',role:'ai',content:text,message_type:1,
   reply_preview_message_id:'preview-original5',delivery_part:{streaming_delivery:true,type:'chat',text}});
  conversation.last_message_seq=6;
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'});});
  await waitFor(()=>expect(document.querySelector('[data-message-id="formal-original5"] .delivery-chat-text')?.textContent).toBe(text));
  expect(document.querySelector('[data-message-id="preview-original5"]')).toBeNull();
  expect(document.querySelectorAll('[data-message-id="formal-original5"]')).toHaveLength(1);
  expect(document.querySelector('[data-reply-stream="original5"]')).toBeNull();
 });
 it.each(['customer','sales'] as const)('%s页面刷新后不恢复同步未确认正文，聊天日志不展示内部状态',async page=>{
  const fixture=businessFixture();const original=request.getMockImplementation()!;
  const text='已生成的完整答复。\n第二段不会丢失。';const conversation=fixture.messages['17'];
  conversation.items.push({seq:5,message_id:'customer5',role:'customer',content:'我想了解单买价格',message_type:1});
  conversation.last_message_seq=5;
  conversation.local_visible=[{seq:null,message_id:'preview-failed5',role:'ai',content:text,message_type:1,
   preview_after_seq:5,source_kind:'generated_reply_preview',sync_status:'conflict',
   delivery_part:{streaming_delivery:true,type:'chat',text}}];
  installMock(async(path,body,...args)=>path==='/business/customers/17/analysis/status'?{
   conversation_id:'business-17',analysis_revision:2,analyzed_through_seq:5,pending:null,
   sentence_stream:{request_id:'failed5',conversation_id:'business-17',control_version:1,through_seq:5,
    state:'complete',draft_text:text,delivered_count:0,streaming_delivery:true,stream_revision:1,
    reply_message_id:'preview-failed5',business_sync_state:'failed'},
   reply:{customer_id:'17',conversation_id:'business-17',request_id:'failed5',through_seq:5,control_version:1,
    phase:'review',active:false,local_visible:true,business_synced:false,local_persisted:true,
    score_submission:'pending',reason_code:'reply_sync_unconfirmed',retry_after_ms:null}} as any:original(path,body,...args));
  window.history.replaceState(null,'','/#/chat?customer_id=17');
  mount(page==='customer'?<BusinessChatPage/>:<BusinessPreview strict/>);
  await screen.findByText('我想了解单买价格');
  expect(document.querySelector('[data-message-id="preview-failed5"]')).toBeNull();
  expect(document.querySelector('[data-reply-stream="failed5"]')).toBeNull();
  expect(screen.queryByText('同步未确认',{exact:true})).toBeNull();
 });
});


describe('对话本地缓存',()=>{
 it.each(['sales','customer'] as const)('%s 刷新先展示缓存，后端成功后更新，读取失败仍保留缓存',async page=>{
  const fixture=businessFixture();fixture.messages['17'].is_demo=true;const online=request.getMockImplementation()!;
  const view=()=>page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>;
  const first=mount(view());
  await screen.findByText('请发资料');
  first.unmount();
  let resolveRead:((value:any)=>void)|undefined;
  let fail=false;
  request.mockImplementation(async(path,...args)=>{
   if(path.includes('/17/snapshot')){
    if(fail)throw new Error('缓存验收断网');
    return new Promise(resolve=>{resolveRead=resolve;});
   }
   return online(path,...args);
  });
  const second=mount(view());
  await screen.findByText('请发资料');
  await waitFor(()=>expect(resolveRead).toBeTruthy());
  if(page==='customer')expect((screen.getByLabelText('客户消息内容') as HTMLTextAreaElement).disabled).toBe(true);
  fixture.messages['17'].items[0].content='后台更新正文';
  const fresh=await online('/business/customers/17/snapshot?include_panel='+String(page==='sales'));
  await act(async()=>{resolveRead!(fresh);});
  await screen.findByText('后台更新正文');
  if(page==='customer')await waitFor(()=>expect((screen.getByLabelText('客户消息内容') as HTMLTextAreaElement).disabled).toBe(false));
  second.unmount();fail=true;
  mount(view());
  await screen.findByText('后台更新正文');
  await waitFor(()=>expect(request.mock.calls.filter(([path])=>path.includes('/17/snapshot')).length).toBeGreaterThanOrEqual(3));
  expect(screen.getByText('后台更新正文')).toBeTruthy();
  if(page==='customer')expect((screen.getByLabelText('客户消息内容') as HTMLTextAreaElement).disabled).toBe(true);
 });
});


describe('切换客户缓存',()=>{
 it.each(['sales','customer'] as const)('%s 切回客户时立即显示对应缓存，仍请求后端',async page=>{
  businessFixture();const online=request.getMockImplementation()!;
  mount(page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>);
  await screen.findByText('请发资料');
  const label=(id:string)=>page==='sales'?`查看${id==='17'?'小林':'小陈'}的会话`:`以${id==='17'?'小林':'小陈'}的身份对话`;
  fireEvent.click(screen.getByRole('button',{name:label('18')}));
  await waitFor(()=>expect(document.querySelector('[data-message-id="m-18"]')).toBeTruthy());
  request.mockImplementation(async(path,...args)=>{
   if(path.includes('/17/snapshot'))return new Promise(()=>{});
   return online(path,...args);
  });
  const before=request.mock.calls.length;
  fireEvent.click(screen.getByRole('button',{name:label('17')}));
  await waitFor(()=>expect(document.querySelector('[data-message-id="m-17"]')).toBeTruthy());
  expect(document.querySelector('[data-message-id="m-18"]')).toBeNull();
  expect(request.mock.calls.slice(before).some(([path])=>path.includes('/17/snapshot'))).toBe(true);
  if(page==='customer')expect((screen.getByLabelText('客户消息内容') as HTMLTextAreaElement).disabled).toBe(true);
 });
});

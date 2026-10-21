import {beforeAll,afterAll,beforeEach,describe,it,expect,vi} from 'vitest';
import {act,fireEvent,render,screen,waitFor,within,configure} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import {api} from '../api';
import BusinessPreview from './BusinessPreview';
import BusinessChatPage from './BusinessChatPage';
import {HoverHintsProvider} from './HoverHints';
import {salesMessageDisplay} from '../sales-message-display';
import {saveChatCache} from '../customer-chat-cache';
import {employeeScope} from '../human-outbox';
import {TestEventSource} from '../test-support/setup';
vi.mock('../api',async original=>({...await original<object>(),api:vi.fn()}));
vi.mock('./BusinessCustomerCreateModal',()=>({default:()=>null}));
const request=vi.mocked(api);
const identity={user_id:'4',enterprise_id:'2',connection_id:'human-suggestion-test'};
const suggestion='我先帮您核实这次问题，确认后再向您说明。';
let snapshot:any;
// Full Ant Design pages may take more than the DOM library's one-second default.
beforeAll(()=>configure({asyncUtilTimeout:10_000}));
afterAll(()=>configure({asyncUtilTimeout:1_000}));
const mount=(page:'sales'|'customer'='sales')=>render(<ConfigProvider button={{autoInsertSpace:false}}><App><HoverHintsProvider>{page==='sales'?<BusinessPreview strict/>:<BusinessChatPage/>}</HoverHintsProvider></App></ConfigProvider>);
beforeEach(()=>{
 request.mockReset();sessionStorage.clear();localStorage.clear();TestEventSource.instances=[];
 window.history.replaceState(null,'','/#/workbench?customer_id=17');
 snapshot={identity,messages:{source_kind:'business_api',customer_id:'17',conversation_id:'c17',reception_mode:'human',control_version:2,business_control_version:2,last_message_seq:3,
  items:[{seq:1,message_id:'old-ai',role:'ai',content:'上轮已发送回复',message_type:1},{seq:3,message_id:'m3',message_key:'m3',role:'customer',content:'你们怎么还没有处理好！',message_type:1}],local_visible:[],has_more:false,next_before_seq:null,latest_customer_message:{through_message_key:'m3',through_message_seq:3}},
 analysis:{customer_id:'17',profile_id:'p17',conversation_id:'c17',analysis_revision:2,analyzed_through_seq:3,through_message_key:'m3',pending:null,execution_owner:'harness',analysis_owner:'upstream',full_analysis:{persistence_status:'saved'},
  reply:{customer_id:'17',conversation_id:'c17',request_id:'r3',through_seq:3,control_version:2,phase:'suggested',active:false,local_visible:false,business_synced:false,score_submission:'not_applicable'}},
 panel:{source_kind:'business_api',sources:{dynamics:'business_api'},customer:{customer_id:'17',display_name:'隔离客户'},profile:{profile_id:'p17',version_no:1},orders:[],product_usage:[],customer_usage_max:{used_days:null,product_id:null},
  dynamics:{profile_id:'p17',analysis_status:'READY',analysis_revision:2,intent:'核实处理进度',concern:{description:'问题处理进度'},ai_action_suggestion:'先核实处理记录',recommended_script:suggestion,
   sync_context:{profile_id:'p17',conversation_id:'c17',through_message_key:'m3',analysis_revision:2},customer_analysis_binding:{status:'current',request_id:'r3',profile_id:'p17',conversation_id:'c17',through_message_key:'m3',through_message_seq:3,analysis_revision:2}}}};
 request.mockImplementation(async(path,body)=>{
  if(path==='/business/identity')return identity as any;
  if(path.startsWith('/business/customers?'))return {identity,customers:[{customer_id:'17',display_name:'隔离客户',reception_mode:'human'}],total:1} as any;
  if(path.includes('/snapshot'))return structuredClone(snapshot);
  if(path==='/business/customers/17/messages'&&!body)return structuredClone(snapshot.messages);
  if(path==='/business/customers/17/messages'&&body)return {conversation_id:'c17',message_id:'human-sent'} as any;
  return {} as any;
 });
});
describe('人工接待中的销售建议',()=>{
 it.each(['ai','human'] as const)('切换到缓存中的 %s 客户时保持接待标题和动效，实时回读后再允许操作',async cachedMode=>{
  const next=structuredClone(snapshot);
  Object.assign(next.messages,{customer_id:'18',conversation_id:'c18',reception_mode:cachedMode==='ai'?'human':'ai'});
  next.messages.items=[{seq:3,message_id:'m18',message_key:'m3',role:'customer',content:'当前客户的问题',message_type:1}];
  Object.assign(next.analysis,{customer_id:'18',profile_id:'p18',conversation_id:'c18'});
  Object.assign(next.analysis.reply,{customer_id:'18',conversation_id:'c18'});
  next.panel.customer={customer_id:'18',display_name:'切换客户'};
  next.panel.profile.profile_id='p18';next.panel.dynamics.profile_id='p18';
  Object.assign(next.panel.dynamics.sync_context,{profile_id:'p18',conversation_id:'c18'});
  Object.assign(next.panel.dynamics.customer_analysis_binding,{profile_id:'p18',conversation_id:'c18'});
  next.panel.dynamics.recommended_script='当前客户的建议';
  saveChatCache(employeeScope(identity),'18',{...next.messages,reception_mode:cachedMode});
  let release!:(value:unknown)=>void;
  const pending=new Promise(resolve=>{release=resolve;});
  const original=request.getMockImplementation()!;
  request.mockImplementation((path,body,...args)=>{
   if(path.startsWith('/business/customers?'))return Promise.resolve({identity,customers:[
    {customer_id:'17',display_name:'隔离客户',reception_mode:'human'},
    {customer_id:'18',display_name:'切换客户',reception_mode:cachedMode},
   ],total:2}) as any;
   if(path.startsWith('/business/customers/18/snapshot'))return pending as any;
   return original(path,body,...args);
  });
  mount();await screen.findByText('AI销售推荐回复');
  fireEvent.click(screen.getByRole('button',{name:'查看切换客户的会话'}));
  await screen.findByText('当前客户的问题');
  const card=document.querySelector('.reception-card')!;
  expect(card.querySelector('.reception-title')?.textContent).toBe(cachedMode==='human'?'AI销售推荐回复':'AI销售自动接待中');
  expect(card.querySelectorAll('.reception-running>span')).toHaveLength(3);
  expect(card.querySelector('.script-copy')?.textContent).not.toContain(suggestion);
  expect(card.querySelector('.reception-toggle')?.hasAttribute('disabled')).toBe(true);
  await act(async()=>{release(next);});
  await waitFor(()=>expect(card.querySelector('.reception-toggle')?.hasAttribute('disabled')).toBe(false));
  expect(card.querySelector('.reception-title')?.textContent).toBe(cachedMode==='ai'?'AI销售推荐回复':'AI销售自动接待中');
  expect(card.querySelectorAll('.reception-running>span')).toHaveLength(3);
  expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
 });
 it('本轮保存的分析和建议只在销售面板展示，不提供选用按钮',async()=>{
  mount();
  expect(await screen.findByText('AI销售推荐回复')).toBeTruthy();
  expect(document.querySelectorAll('.reception-status .reception-running>span')).toHaveLength(3);
  expect(await screen.findByText('核实处理进度')).toBeTruthy();
  const recommendation=screen.getByLabelText('建议回复');
  expect(within(recommendation).getByText(salesMessageDisplay(suggestion))).toBeTruthy();
  expect(recommendation.textContent).not.toContain('上轮已发送回复');
  expect(document.querySelector('.business-preview-message-list')?.textContent).not.toContain(suggestion);
  expect(document.querySelector('.typing-message')).toBeNull();
  expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
  expect(screen.queryByRole('button',{name:'选用建议回复'})).toBeNull();
  expect((screen.getByLabelText('人工消息') as HTMLTextAreaElement).value).toBe('');
 });
 it('上游已保存投影没有本地保存状态时，仍显示同版本建议',async()=>{
  delete snapshot.analysis.full_analysis.persistence_status;
  mount();
  expect(await screen.findByText(salesMessageDisplay(suggestion))).toBeTruthy();
  expect(screen.queryByRole('button',{name:'选用建议回复'})).toBeNull();
  expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
 });
 it.each(['message','revision','saving','saving_without_pending'])('建议绑定失效或未确认保存时不显示旧建议：%s',async mismatch=>{
  snapshot.panel.dynamics.purchase_intent_score=78;
  if(mismatch==='message')snapshot.panel.dynamics.customer_analysis_binding.through_message_key='old-message';
  if(mismatch==='revision')snapshot.panel.dynamics.sync_context.analysis_revision=1;
  if(mismatch==='saving'){snapshot.analysis.pending={request_id:'r3'};snapshot.analysis.full_analysis.persistence_status='saving';}
  if(mismatch==='saving_without_pending')snapshot.analysis.full_analysis.persistence_status='saving';
  mount();await screen.findByText('AI销售推荐回复');
  await screen.findByText('你们怎么还没有处理好！');
  expect(screen.queryByText(suggestion)).toBeNull();
  expect(screen.queryByRole('button',{name:'选用建议回复'})).toBeNull();
  expect(screen.getByLabelText('建议回复').textContent).toBe('实时分析中...');
  expect(screen.getByLabelText('购买意向度').textContent).not.toContain('78');
  expect(screen.getByLabelText('预计复购率').textContent).not.toContain('78');
 });
 it.each([false,true])('人工模式继续分析时，客户页不显示 AI 正在输入或销售建议（待回读客户消息：%s）',async pendingMessage=>{
  snapshot.analysis.reply.phase='processing';snapshot.analysis.reply.active=true;
  snapshot.analysis.analyzed_through_seq=1;
  if(pendingMessage)sessionStorage.setItem('ai-sales-business-customer-outbox-v1',JSON.stringify([
   {customerId:'17',conversationId:'c17',clientMessageId:'pending-customer',text:'补充情况',createdAt:new Date().toISOString(),ackMessageId:'pending-readback'},
  ]));
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount('customer');
  await screen.findByText('你们怎么还没有处理好！');
  if(pendingMessage)expect(screen.getByText('补充情况')).toBeTruthy();
  expect(screen.queryByRole('status',{name:'顾问正在输入'})).toBeNull();
  expect(screen.queryByText(suggestion)).toBeNull();
 });
});

function execution(mode:'ai'|'human'='human'){
 snapshot.messages.reception_mode=mode;
 snapshot.analysis.reply_workflow_version='reply-execution-v1';
 Object.assign(snapshot.analysis.reply,{reply_workflow_version:'reply-execution-v1',input_revision:3,phase:mode==='human'?'suggested':'ready'});
 snapshot.analysis.generated_reply={customer_id:'17',conversation_id:'c17',request_id:'r3',input_revision:3,control_version:2,through_seq:3,
  covered_customer_message_ids:['m3'],text:'这是针对本轮客户消息的完整建议。'};
 snapshot.panel.dynamics.recommended_script='上一版建议不可覆盖新结果';
 return snapshot.analysis.generated_reply.text as string;
}
const notify=async()=>{await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17',kind:'reply'});});};
describe('新回复链路的面板和客户隔离',()=>{
 it.each(['pending','saving','failed'])('HUMAN 完整建议独立于分析保存状态 %s，历史review不遮盖正文',async persistence=>{
  const text=execution();snapshot.analysis.full_analysis.persistence_status=persistence;
  snapshot.analysis.processing_issue='analysis_failed';
  snapshot.analysis.target_chatflow={request_id:'old-review',status:'needs_review'};
  snapshot.analysis.reply.score_submission='review';
  mount();await screen.findByText(salesMessageDisplay(text));
  expect(screen.getByLabelText('建议回复').textContent).toContain(salesMessageDisplay(text));
  expect(screen.queryByText('上一版建议不可覆盖新结果')).toBeNull();
  expect(screen.getByRole('log',{name:'客户消息'}).textContent).not.toContain(text);
  expect((screen.getByLabelText('人工消息') as HTMLTextAreaElement).value).toBe('');
  expect(screen.queryByRole('button',{name:'选用建议回复'})).toBeNull();
  expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
 });
 it('重复与乱序回读不能覆盖最新建议，更新不会替换人工输入',async()=>{
  execution();const latest=structuredClone(snapshot);mount();await screen.findByText(salesMessageDisplay(snapshot.analysis.generated_reply.text));
  fireEvent.change(screen.getByLabelText('人工消息'),{target:{value:'人工正在编辑的内容'}});
  snapshot.analysis.reply.input_revision=4;snapshot.analysis.reply.request_id='r4';
  snapshot.analysis.generated_reply={...snapshot.analysis.generated_reply,input_revision:4,request_id:'r4',text:'新版完整建议'};
  await notify();await screen.findByText('新版完整建议');
  expect((screen.getByLabelText('人工消息') as HTMLTextAreaElement).value).toBe('人工正在编辑的内容');
  const count=request.mock.calls.filter(([path])=>path.includes('/snapshot')).length;
  snapshot=latest;await notify();
  await waitFor(()=>expect(request.mock.calls.filter(([path])=>path.includes('/snapshot')).length).toBeGreaterThan(count));
  expect(screen.getByLabelText('建议回复').textContent).toBe('新版完整建议');
  expect(screen.getByRole('log',{name:'客户消息'}).textContent).not.toContain('人工正在编辑的内容');
 });
 it.each(['ai','human'] as const)('%s 客户页忽略本地草稿、模型增量及完整生成预览，重复事件不产生气泡',async mode=>{
  const text=execution(mode);
  snapshot.messages.local_visible=[{seq:null,message_id:'preview-r3',role:'ai',message_type:1,source_kind:'generated_reply_preview',content:text}];
  snapshot.analysis.sentence_stream={request_id:'r3',conversation_id:'c17',control_version:2,through_seq:3,state:'complete',draft_text:text,streaming_delivery:true,delivered_count:0,stream_revision:1};
  window.history.replaceState(null,'','/#/chat?customer_id=17');const first=mount('customer');
  await screen.findByText('你们怎么还没有处理好！');
  const event={customer_id:'17',conversation_id:'c17',control_version:2,through_seq:3,request_id:'r3',event:'sentence_stream_finished',state:'complete',full_text:text,stream_revision:1};
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('chatflow',event);TestEventSource.instances.at(-1)!.emit('chatflow',event);});
  expect(screen.getByRole('log',{name:'客户视角消息'}).textContent).not.toContain(text);
  expect(document.querySelector('[data-reply-stream]')).toBeNull();expect(document.querySelector('[data-message-id="preview-r3"]')).toBeNull();
  first.unmount();mount('customer');await screen.findByText('你们怎么还没有处理好！');
  expect(screen.getByRole('log',{name:'客户视角消息'}).textContent).not.toContain(text);
  if(mode==='ai'){
   snapshot.messages.items.push({seq:4,message_id:'formal-r3',role:'ai',content:text,message_type:1,reply_preview_message_id:'preview-r3'});snapshot.messages.last_message_seq=4;
   await notify();await screen.findByText(text);
   await notify();expect(document.querySelectorAll('[data-message-id="formal-r3"]')).toHaveLength(1);
  }
 });
 it('模型未生成或发送失败时不展示兜底、审核或重新发送提示',async()=>{
  execution('ai');snapshot.analysis.generated_reply=null;
  Object.assign(snapshot.analysis.reply,{phase:'failed',reason_code:'model_error'});
  snapshot.analysis.reply_error='模型请求失败';
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount('customer');await screen.findByText('你们怎么还没有处理好！');
  expect(screen.queryByText(/回复生成失败|重新发送|回复校验未通过|请稍等/)).toBeNull();
  expect(screen.getByRole('log',{name:'客户视角消息'}).querySelectorAll('[data-message-role="ai"]')).toHaveLength(1);
 });
});

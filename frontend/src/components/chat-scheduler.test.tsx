import {beforeEach,afterEach,describe,it,expect,vi} from 'vitest';
import {render,screen,fireEvent,act} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import {api} from '../api';
import {useDiagnosticMessage} from '../useErrorMessage';
import {createChatReadScheduler} from '../chat-read-scheduler';
import {TestEventSource} from '../test-support/setup';
import BusinessChatPage from './BusinessChatPage';
import {HoverHintsProvider} from './HoverHints';
vi.mock('../api',async original=>({...await original<object>(),api:vi.fn()}));
vi.mock('../useErrorMessage',()=>({useDiagnosticMessage:vi.fn(),useErrorMessage:vi.fn()}));
vi.mock('./BusinessConnectionModal',()=>({default:()=>null}));
vi.mock('./BusinessCustomerCreateModal',()=>({default:()=>null}));
const request=vi.mocked(api);
const identity={user_id:'2',enterprise_id:'5',connection_id:'test'};
const messages=(id='17',seq=1)=>({customer_id:id,conversation_id:`c-${id}`,control_version:1,
 reception_mode:'human',last_message_seq:seq,items:[{message_id:`m-${id}-${seq}`,seq,role:'human',content:`消息${id}-${seq}`,message_type:1}],local_visible:[],has_more:false,next_before_seq:null});
const snapshot=(id='17',seq=1)=>({identity,messages:messages(id,seq),analysis:{customer_id:id,conversation_id:`c-${id}`,analysis_revision:1}});
const snapshotPath=(id='17')=>`/business/customers/${id}/snapshot?include_panel=false`;
const snapshots=()=>request.mock.calls.filter(([path])=>path.includes('/snapshot?'));
const directories=()=>request.mock.calls.filter(([path])=>path.startsWith('/business/customers?'));
const mount=()=>render(<ConfigProvider button={{autoInsertSpace:false}}><App><HoverHintsProvider><BusinessChatPage/></HoverHintsProvider></App></ConfigProvider>);
const tick=async(ms=0)=>{await act(async()=>{await vi.advanceTimersByTimeAsync(ms);});};
let processing=false;
beforeEach(()=>{
 vi.useFakeTimers();request.mockReset();vi.mocked(useDiagnosticMessage).mockClear();sessionStorage.clear();localStorage.clear();
 window.history.replaceState(null,'','/#/chat?customer_id=17');TestEventSource.instances=[];processing=false;
 request.mockImplementation(async path=>{
  if(path.startsWith('/business/customers?'))return {identity,customers:[{customer_id:'17',display_name:'甲'},{customer_id:'18',display_name:'乙'}],total:2} as any;
  const match=path.match(/customers\/(17|18)\/snapshot/);
  if(match){const value=snapshot(match[1]);if(processing)Object.assign(value.analysis,{pending:{phase:'running',active:true},reply:{active:true,phase:'running',request_id:'r1',customer_id:match[1],conversation_id:`c-${match[1]}`} });return value as any;}
  if(path.endsWith('/directory-entry'))return {identity,customer:{customer_id:path.split('/').at(-2),display_name:'甲'}} as any;
  if(path.endsWith('/messages'))return messages(path.split('/').at(-2)) as any;
  throw new Error(`Unexpected request: ${path}`);
 });
});
afterEach(()=>{vi.useRealTimers();vi.restoreAllMocks();});
describe('客户页作用域读取调度',()=>{
 it('补充消息前后始终隐藏未同步完整预览，保留正式投递历史',async()=>{
  const original=request.getMockImplementation()!;let acknowledge!:()=>void;let sent=false;
  request.mockImplementation(async(path,body,...args)=>{
   if(path.endsWith('/demo-customer-messages')){
    await new Promise<void>(resolve=>{acknowledge=resolve;});sent=true;
    return {conversation_id:'c-17',message_id:'sent',seq:4} as any;
   }
   if(path===snapshotPath()){
    const value=snapshot('17',3);value.messages.reception_mode='ai';value.messages.items[0].role='customer';
    const official={message_id:'official',seq:2,role:'ai',content:'已正式投递历史',message_type:1};
    Object.assign(value.messages,{items:[official,...value.messages.items,...(sent?[{message_id:'sent',seq:4,role:'customer',content:'补充消息',message_type:1}]:[])],
     last_message_seq:sent?4:3,local_visible:sent?[]:[{message_id:'preview',seq:null,role:'ai',content:'尚未同步的旧完整预览',message_type:1,
      source_kind:'generated_reply_preview',sync_status:'pending',preview_after_seq:3}]});
    return value as any;
   }
   return original(path,body,...args);
  });
  mount();await tick();expect(screen.queryByText('尚未同步的旧完整预览')).toBeNull();
  fireEvent.change(screen.getByRole('textbox',{name:'客户消息内容'}),{target:{value:'补充消息'}});
  fireEvent.click(screen.getByRole('button',{name:/发送$/}));await tick();
  expect(screen.queryByText('尚未同步的旧完整预览')).toBeNull();
  expect(screen.getByText('已正式投递历史')).toBeTruthy();
  acknowledge();await tick();expect(screen.getByText('已正式投递历史')).toBeTruthy();
 });
 it('补充消息前后忽略模型事件，只有正式回读的新轮次进入消息列表',async()=>{
  const original=request.getMockImplementation()!;let sent=false,formal=false;let acknowledge!:()=>void;
  request.mockImplementation(async(path,body,...args)=>{
   if(path.endsWith('/demo-customer-messages')){
    await new Promise<void>(resolve=>{acknowledge=resolve;});sent=true;
    return {conversation_id:'c-17',message_id:'sent',seq:2} as any;
   }
   if(path===snapshotPath()){
    const value=snapshot('17',sent?2:1);value.messages.reception_mode='ai';value.messages.items[0].role='customer';
    if(sent)Object.assign(value.messages.items[0],{message_id:'sent',content:'已经三个月了'});
    if(formal){value.messages.items.push({message_id:'formal-new',seq:3,role:'ai',content:'结合补充后的回复',message_type:1});value.messages.last_message_seq=3;}
    return value as any;
   }
   return original(path,body,...args);
  });
  mount();await tick();const source=TestEventSource.instances.at(-1)!;
  const progress={customer_id:'17',event:'sentence_stream_finished',state:'complete',request_id:'old',conversation_id:'c-17',control_version:1,
   through_seq:1,streaming_delivery:true,stream_revision:1,full_text:'旧回复正在输出'};
  await act(async()=>source.emit('chatflow',progress));
  expect(screen.queryByText('旧回复正在输出')).toBeNull();
  fireEvent.change(screen.getByRole('textbox',{name:'客户消息内容'}),{target:{value:'已经三个月了'}});
  fireEvent.click(screen.getByRole('button',{name:/发送$/}));await tick();
  expect(screen.queryByText('旧回复正在输出')).toBeNull();
  await act(async()=>source.emit('chatflow',{...progress,stream_revision:2,full_text:'迟到的旧回复'}));
  expect(screen.queryByText('迟到的旧回复')).toBeNull();
  acknowledge();await tick();
  await act(async()=>source.emit('chatflow',{...progress,request_id:'new',through_seq:2,full_text:'结合补充后的回复'}));
  expect(screen.queryByText('结合补充后的回复')).toBeNull();
  formal=true;await act(async()=>source.emit('activity',{customer_id:'17',kind:'reply'}));await tick(250);
  expect(screen.getAllByText('结合补充后的回复')).toHaveLength(1);
  await act(async()=>source.emit('chatflow',{...progress,stream_revision:3,full_text:'旧轮次不能恢复'}));
  expect(screen.queryByText('旧轮次不能恢复')).toBeNull();
 });
 it('首次只读50条；每次切客户只有1个snapshot，目录和身份请求均为0',async()=>{
  mount();await tick();expect(directories().map(([path])=>path)).toEqual(['/business/customers?page=1&page_size=50']);
  expect(snapshots()).toHaveLength(1);const source=TestEventSource.instances.at(-1)!;source.emit('open',{});await tick();
  const connectionCount=TestEventSource.instances.length;
  request.mockClear();fireEvent.click(screen.getByRole('button',{name:'以乙的身份对话'}));await tick();
  expect(screen.getByText('消息18-1')).toBeTruthy();expect(request.mock.calls.map(([path])=>path)).toEqual([snapshotPath('18')]);
  expect(TestEventSource.instances).toHaveLength(connectionCount);expect(source.closed).toBe(false);
 });
 it('空闲前台60秒最多2轮兜底读取，不重复读取身份或目录',async()=>{
  mount();await tick();request.mockClear();await tick(60000);
  expect(snapshots()).toHaveLength(2);expect(request.mock.calls.every(([path])=>path===snapshotPath())).toBe(true);
 });
 it('处理中每2.5秒兜底读取',async()=>{
  processing=true;mount();await tick();request.mockClear();await tick(2499);expect(snapshots()).toHaveLength(0);
  await tick(1);expect(snapshots()).toHaveLength(1);await tick(2500);expect(snapshots()).toHaveLength(2);
 });
 it('后台每60秒读取，恢复可见时补读一轮',async()=>{
  vi.spyOn(document,'hidden','get').mockReturnValue(true);
  mount();await tick();request.mockClear();await tick(59999);expect(snapshots()).toHaveLength(0);
  await tick(1);expect(snapshots()).toHaveLength(1);
  vi.spyOn(document,'hidden','get').mockReturnValue(false);
  await act(async()=>document.dispatchEvent(new Event('visibilitychange')));await tick();expect(snapshots()).toHaveLength(2);
 });
 it('情绪和分析事件只刷新当前会话，日志和草稿不触发读取',async()=>{
  mount();await tick();request.mockClear();const source=TestEventSource.instances.at(-1)!;
  for(const kind of ['event_log','reply_draft']){source.emit('activity',{customer_id:'17',kind});await tick(250);}
  expect(request).not.toHaveBeenCalled();
  for(const kind of ['emotion','analysis','reply_status']){source.emit('activity',{customer_id:'17',kind});await tick(250);}
  expect(snapshots()).toHaveLength(3);expect(directories()).toHaveLength(0);
  expect(request.mock.calls.every(([path])=>path===snapshotPath())).toBe(true);
 });
 it('3秒响应可接纳，刷新突发只追加一轮',async()=>{
  const original=request.getMockImplementation()!;
  request.mockImplementation(async(path,...args)=>{const value=await original(path,...args);if(path===snapshotPath())await new Promise(resolve=>setTimeout(resolve,3000));return value;});
  mount();await tick();expect(snapshots()).toHaveLength(1);await tick(2500);
  for(let i=0;i<12;i++)TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17',kind:'analysis'});
  await tick(250);expect(snapshots()).toHaveLength(1);await tick(250);
  expect(screen.getByText('消息17-1')).toBeTruthy();expect(snapshots()).toHaveLength(2);
 });
 it('切换客户后乱序旧响应不能覆盖新会话',async()=>{
  const original=request.getMockImplementation()!;
  request.mockImplementation(async(path,...args)=>{const value=await original(path,...args);if(path===snapshotPath())await new Promise(resolve=>setTimeout(resolve,3000));return value;});
  mount();await tick();fireEvent.click(screen.getByRole('button',{name:'以乙的身份对话'}));await tick();expect(screen.getByText('消息18-1')).toBeTruthy();
  await tick(3000);expect(screen.queryByText('消息17-1')).toBeNull();expect(screen.getByRole('log',{name:'客户视角消息'}).getAttribute('data-conversation-id')).toBe('c-18');
 });
 it('连续刷新保留已接纳消息，seq和status revision不回退',async()=>{
  let seq=2,revision=2;const original=request.getMockImplementation()!;
  request.mockImplementation(async(path,...args)=>{
   if(path===snapshotPath()){const value=snapshot('17',seq);value.messages.items[0].role='customer';Object.assign(value.analysis,{analysis_revision:revision,target_chatflow:{request_id:'r1',status:revision===2?'needs_review':'completed'}});return value as any;}
   return original(path,...args);
  });
  mount();await tick();expect(screen.getByText('消息17-2')).toBeTruthy();seq=1;revision=1;fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));await tick();
  expect(screen.getByText('消息17-2')).toBeTruthy();expect(screen.queryByText('消息17-1')).toBeNull();seq=3;fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));await tick();
  expect(screen.getByText('消息17-3')).toBeTruthy();expect(vi.mocked(useDiagnosticMessage).mock.calls.filter(row=>row[1]==='customer-chat-reply').at(-1)?.[0]).toBe('工作流结果待核对，自动分析已暂停');
 });
 it('拒绝错误客户或会话绑定，保留已确认旧缓存并禁止发送',async()=>{
  const original=request.getMockImplementation()!;let wrong=false;
  request.mockImplementation(async(path,...args)=>path===snapshotPath()&&wrong?snapshot('18') as any:original(path,...args));
  mount();await tick();wrong=true;fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));await tick();
  expect(screen.queryByText('消息18-1')).toBeNull();expect(screen.getByText('消息17-1')).toBeTruthy();
  expect(screen.getByRole('log',{name:'客户视角消息'}).getAttribute('data-conversation-id')).toBe('c-17');
  const composer=screen.getByRole('textbox',{name:'客户消息内容'});
  expect(composer.hasAttribute('disabled')).toBe(true);
  fireEvent.change(composer,{target:{value:'不得发送的草稿'}});
  fireEvent.keyDown(composer,{key:'Enter'});
  expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
 });
 it('snapshot返回其他连接身份时拒绝消息并停止发送',async()=>{
  const original=request.getMockImplementation()!;let changed=false;
  request.mockImplementation(async(path,...args)=>{
   if(path===snapshotPath()&&changed)return {...snapshot('17',2),identity:{...identity,connection_id:'other'}} as any;
   return original(path,...args);
  });
  mount();await tick();changed=true;fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));await tick();
  expect(screen.queryByText('消息17-2')).toBeNull();expect(screen.getByRole('textbox',{name:'客户消息内容'}).hasAttribute('disabled')).toBe(true);
  expect(request.mock.calls.some(([path])=>path==='/business/identity')).toBe(false);
 });
 it('发送后等待写前在途快照结束，再由新尾批正式消息确认原ack清除outbox',async()=>{
  const original=request.getMockImplementation()!;let written=false;let count=0;const release:Array<()=>void>=[];
  request.mockImplementation(async(path,body,...args)=>{
   if(path==='/business/customers/17/demo-customer-messages'){written=true;return {conversation_id:'c-17',message_id:'sent',seq:2} as any;}
   if(path===snapshotPath()){
    count++;const value=written?{...snapshot(),messages:{...messages(),last_message_seq:2,items:[...messages().items,{message_id:'sent',seq:2,role:'customer',content:'新消息',message_type:1}]}}:snapshot();
    if(count>1)await new Promise<void>(resolve=>release.push(resolve));return value as any;
   }
   return original(path,body,...args);
  });
  mount();await tick();
  TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17',kind:'analysis'});await tick(250);expect(count).toBe(2);
  fireEvent.change(screen.getByRole('textbox',{name:'客户消息内容'}),{target:{value:'新消息'}});fireEvent.click(screen.getByRole('button',{name:/发送$/}));await tick();
  expect(written).toBe(true);expect(count).toBe(2);
  expect(JSON.parse(sessionStorage.getItem('ai-sales-business-customer-outbox-v1')||'[]')).toHaveLength(1);
  release[0]();await tick();expect(count).toBe(3);
  expect(JSON.parse(sessionStorage.getItem('ai-sales-business-customer-outbox-v1')||'[]')).toHaveLength(1);
  release[1]();await tick();expect(JSON.parse(sessionStorage.getItem('ai-sales-business-customer-outbox-v1')||'[]')).toHaveLength(0);expect(document.querySelector('[data-message-id="sent"]')).toBeTruthy();
  expect(request.mock.calls.filter(([path])=>path.endsWith('/demo-customer-messages'))).toHaveLength(1);
 });
 it('写入后的读取等待尾批而不复用写入前在途快照',async()=>{
  let finish!:(value:number)=>void;let count=0;
  const scheduler=createChatReadScheduler(()=>{count++;return new Promise<number>(resolve=>{finish=resolve;});});
  const before=scheduler.request();const after=scheduler.request();const other=scheduler.request();finish(1);await expect(before).resolves.toBe(1);expect(count).toBe(2);
  finish(2);await expect(after).resolves.toBe(2);await expect(other).resolves.toBe(2);const pending=scheduler.request();scheduler.dispose();await expect(pending).resolves.toBeUndefined();finish(3);await tick();expect(count).toBe(3);
 });
});

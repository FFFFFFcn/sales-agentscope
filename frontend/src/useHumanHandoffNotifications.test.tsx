import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {act,fireEvent,renderHook,screen,waitFor} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import {api,APIError} from './api';
import {useHumanHandoffNotifications} from './useHumanHandoffNotifications';
import {humanHandoffEvent,type HumanHandoffEvent,type HandoffSnapshot} from './human-handoff-notifications';
import {TestEventSource} from './test-support/setup';

vi.mock('./api',async original=>({...await original<object>(),api:vi.fn()}));
const request=vi.mocked(api);
const wrapper=({children}:{children:React.ReactNode})=><ConfigProvider button={{autoInsertSpace:false}}><App>{children}</App></ConfigProvider>;
type TestNotification={title:string;options:NotificationOptions;onclick:((event:Event)=>void)|null;onerror:(()=>void)|null;onshow:(()=>void)|null;onclose:(()=>void)|null;close:ReturnType<typeof vi.fn>};
let sequence=0,identity:{enterprise_id:string;user_id:string;connection_id:string};
let event:HumanHandoffEvent,snapshot:HandoffSnapshot,natives:TestNotification[],constructor:ReturnType<typeof vi.fn>,ask:ReturnType<typeof vi.fn>;
let permission:NotificationPermission;
const onOpen=vi.fn(),customerName=(id:string)=>id==='17'?'本地验证客户':undefined;
function visible(value:boolean){
 Object.defineProperty(document,'visibilityState',{configurable:true,value:value?'visible':'hidden'});
 Object.defineProperty(document,'hidden',{configurable:true,value:!value});
 document.dispatchEvent(new Event('visibilitychange'));
}
function emit(value:unknown=event){TestEventSource.instances.at(-1)!.emit('activity',value);}
async function settle(){await act(async()=>{await new Promise(resolve=>setTimeout(resolve,20));});}
function mount(props:Partial<Parameters<typeof useHumanHandoffNotifications>[0]>={}){
 return renderHook(useHumanHandoffNotifications,{wrapper,initialProps:{enabled:true,identity,onOpen,customerName,...props}});
}
beforeEach(()=>{
 localStorage.clear();sessionStorage.clear();request.mockReset();onOpen.mockReset();natives=[];permission='granted';
 identity={enterprise_id:'2',user_id:'4',connection_id:`handoff-test-${++sequence}`};
 event={kind:'human_handoff_confirmed',event_id:`event-${sequence}`,customer_id:'17',conversation_id:'c17',
  enterprise_id:'2',user_id:'4',connection_id:identity.connection_id,control_version:2,
  previous_reception_mode:'ai',reception_mode:'human',occurred_at:'2026-10-18T01:00:00Z'};
 snapshot={identity,customer:{customer_id:'17',display_name:'本地验证客户',reception_mode:'human'},
  messages:{source_kind:'business_api',customer_id:'17',conversation_id:'c17',reception_mode:'human',control_version:2}};
 request.mockImplementation(async()=>structuredClone(snapshot) as any);
 ask=vi.fn(async()=>permission);
 constructor=vi.fn(function(title:string,options:NotificationOptions){
  const row:TestNotification={title,options,onclick:null,onerror:null,onshow:null,onclose:null,close:vi.fn()};natives.push(row);return row;
 });
 Object.defineProperty(constructor,'permission',{get:()=>permission});Object.assign(constructor,{requestPermission:ask});
 vi.stubGlobal('Notification',constructor);vi.stubGlobal('isSecureContext',true);
 vi.spyOn(window,'focus').mockImplementation(()=>{});vi.spyOn(console,'info').mockImplementation(()=>{});visible(true);
});
afterEach(()=>{visible(true);vi.restoreAllMocks();});

describe('每次转人工提醒',()=>{
 it('工作台打开时立即申请权限，身份加载与重新挂载不反复申请',()=>{
  permission='default';const view=mount({identity:null});expect(ask).toHaveBeenCalledTimes(1);
  view.rerender({enabled:true,identity,onOpen,customerName});expect(ask).toHaveBeenCalledTimes(1);
  view.unmount();mount();expect(ask).toHaveBeenCalledTimes(1);
 });
 it('客户页面不申请或订阅提醒，已有授权时工作台不重复申请',()=>{
  const view=mount({enabled:false});expect(ask).not.toHaveBeenCalled();expect(constructor).not.toHaveBeenCalled();
  view.rerender({enabled:true,identity,onOpen,customerName});expect(ask).not.toHaveBeenCalled();
 });
 it('自动申请被浏览器拒绝后仍显示可操作的页内提醒',async()=>{
  permission='default';ask.mockRejectedValue(new Error('user activation required'));mount();emit();
  expect(await screen.findByRole('button',{name:'查看会话'})).toBeTruthy();expect(constructor).not.toHaveBeenCalled();
 });
 it('事件到达时授权弹窗仍待选择，允许后补发该次系统通知',async()=>{
  permission='default';let approve!:(value:NotificationPermission)=>void;
  ask.mockImplementation(()=>new Promise(resolve=>{approve=resolve;}));mount();emit();
  expect(await screen.findByRole('button',{name:'查看会话'})).toBeTruthy();expect(natives).toHaveLength(0);
  act(()=>{permission='granted';approve('granted');});await waitFor(()=>expect(natives).toHaveLength(1));
  expect(ask).toHaveBeenCalledTimes(1);
 });
 it('首次加载及普通接待刷新不提醒，不读取历史状态充当新事件',async()=>{
  mount();emit({customer_id:'17',kind:'reception'});await settle();
  expect(request).not.toHaveBeenCalled();expect(constructor).not.toHaveBeenCalled();
  expect(screen.queryByRole('button',{name:'查看会话'})).toBeNull();
 });
 it('确认事件直接触发系统和页内提醒，后台分析读取失败不阻断提醒',async()=>{
  request.mockRejectedValue(new APIError('analysis conflict',409));mount();emit();emit();
  await waitFor(()=>expect(constructor).toHaveBeenCalledTimes(1));
  expect(natives[0].title).toBe('有客户需要人工接待');expect(natives[0].options.body).toBe('本地验证客户已转人工，点击查看');
  expect(await screen.findAllByRole('button',{name:'查看会话'})).toHaveLength(1);
  expect(request).not.toHaveBeenCalled();emit();await settle();expect(natives).toHaveLength(1);
 });
 it('同一客户每次新的转人工控制版本都提醒，通知标签互不覆盖',async()=>{
  mount();for(const version of [2,4,6])emit({...event,event_id:`${event.event_id}-${version}`,control_version:version});
  await waitFor(()=>expect(natives).toHaveLength(3));
  expect(new Set(natives.map(row=>row.options.tag)).size).toBe(3);
  expect(await screen.findAllByRole('button',{name:'查看会话'})).toHaveLength(3);
 });
 it('不在已加载目录中的客户也提醒，名称暂缺时使用客户标识',async()=>{
  mount({customerName:()=>undefined});emit();await waitFor(()=>expect(natives).toHaveLength(1));
  expect(natives[0].options.body).toBe('客户 17已转人工，点击查看');
 });
 it('工作台切到后台时仍创建系统通知，回到可见后显示页内提醒',async()=>{
  mount();act(()=>visible(false));emit();await waitFor(()=>expect(natives).toHaveLength(1));
  expect(screen.queryByRole('button',{name:'查看会话'})).toBeNull();
  act(()=>visible(true));expect(await screen.findByRole('button',{name:'查看会话'})).toBeTruthy();
  expect(natives).toHaveLength(1);expect(request).not.toHaveBeenCalled();
 });
 it('权限拒绝时后台发生的多次转人工在返回后逐次显示',async()=>{
  permission='denied';mount();act(()=>visible(false));emit();emit({...event,event_id:`${event.event_id}-again`,control_version:4});
  expect(screen.queryByRole('button',{name:'查看会话'})).toBeNull();
  act(()=>visible(true));expect(await screen.findAllByRole('button',{name:'查看会话'})).toHaveLength(2);
  expect(natives).toHaveLength(0);
 });
 it.each(['denied','default'] as const)('权限为 %s 时提供可进入会话的页内提醒',async state=>{
  permission=state;mount();emit();const action=await screen.findByRole('button',{name:'查看会话'});
  expect(constructor).not.toHaveBeenCalled();fireEvent.click(action);
  await waitFor(()=>expect(onOpen).toHaveBeenCalledWith(snapshot.customer));
  expect(request).toHaveBeenCalledExactlyOnceWith('/business/customers/17/reception-state');
 });
 it.each(['unsupported','insecure','throws'] as const)('%s 环境仍显示页内提醒',async state=>{
  if(state==='unsupported')vi.stubGlobal('Notification',undefined);
  if(state==='insecure')vi.stubGlobal('isSecureContext',false);
  if(state==='throws')constructor.mockImplementation(()=>{throw new TypeError('unsupported');});
  mount();emit();expect(await screen.findByRole('button',{name:'查看会话'})).toBeTruthy();
 });
 it('系统通知异步报错仍保留同一页内入口并记录结果',async()=>{
  mount();emit();await waitFor(()=>expect(natives).toHaveLength(1));
  act(()=>{natives[0].onerror?.();natives[0].onerror?.();});
  expect(await screen.findAllByRole('button',{name:'查看会话'})).toHaveLength(1);
  expect(JSON.parse(document.body.getAttribute('data-handoff-notification')!).stage).toBe('native_error');
 });
 it('系统通知 show 事件有独立可检查的结果记录',async()=>{
  mount();emit();await waitFor(()=>expect(natives).toHaveLength(1));act(()=>natives[0].onshow?.());
  const trace=JSON.parse(document.body.getAttribute('data-handoff-notification')!);
  expect(trace).toMatchObject({stage:'native_shown',event_id:event.event_id,permission:'granted'});
 });
 it('点击系统通知只回读轻量接待状态，再进入客户最新会话',async()=>{
  mount();emit();await waitFor(()=>expect(natives).toHaveLength(1));expect(request).not.toHaveBeenCalled();
  snapshot.messages.control_version=3;snapshot.messages.reception_mode='ai';snapshot.customer.reception_mode='ai';
  act(()=>natives[0].onclick?.(new Event('click')));await waitFor(()=>expect(onOpen).toHaveBeenCalledWith(snapshot.customer));
  expect(request).toHaveBeenCalledExactlyOnceWith('/business/customers/17/reception-state');
  expect(natives[0].close).toHaveBeenCalled();expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
 });
 it('点击后状态回读第一次409时有界重试，成功后才进入客户',async()=>{
  request.mockRejectedValueOnce(new APIError('temporarily changed',409));mount();emit();
  fireEvent.click(await screen.findByRole('button',{name:'查看会话'}));
  await waitFor(()=>expect(onOpen).toHaveBeenCalledOnce(),{timeout:2000});expect(request).toHaveBeenCalledTimes(2);
 });
 it('持续回读失败最多重试3次，不阻断先前已产生的提醒',async()=>{
  request.mockRejectedValue(new APIError('unavailable',503));mount();emit();await waitFor(()=>expect(natives).toHaveLength(1));
  fireEvent.click(await screen.findByRole('button',{name:'查看会话'}));
  await screen.findByText('暂时无法读取客户会话，请刷新后查看',{}, {timeout:4000});
  expect(request).toHaveBeenCalledTimes(3);expect(onOpen).not.toHaveBeenCalled();expect(natives).toHaveLength(1);
 });
 it('点击回读明确无权限时不重试或导航',async()=>{
  request.mockRejectedValue(new APIError('forbidden',403));mount();emit();
  fireEvent.click(await screen.findByRole('button',{name:'查看会话'}));
  await screen.findByText('暂时无法读取客户会话，请刷新后查看');expect(request).toHaveBeenCalledOnce();expect(onOpen).not.toHaveBeenCalled();
 });
 it.each(['enterprise_id','user_id','connection_id'] as const)('事件 %s 不属于当前身份时不提醒',async field=>{
  mount();emit({...event,[field]:'other'});await settle();expect(natives).toHaveLength(0);
  expect(screen.queryByRole('button',{name:'查看会话'})).toBeNull();expect(request).not.toHaveBeenCalled();
 });
 it.each(['identity','customer','conversation','invalid-mode','older-version','source'] as const)('点击后回读 %s 不匹配时不导航',async mismatch=>{
  if(mismatch==='identity')snapshot.identity={...identity,user_id:'other'};
  if(mismatch==='customer')snapshot.customer.customer_id='other';
  if(mismatch==='conversation')snapshot.messages.conversation_id='other';
  if(mismatch==='invalid-mode')snapshot.messages.reception_mode='invalid' as any;
  if(mismatch==='older-version')snapshot.messages.control_version=1;
  if(mismatch==='source')snapshot.messages.source_kind='local_fixture';
  mount();emit();fireEvent.click(await screen.findByRole('button',{name:'查看会话'}));
  await screen.findByText('客户会话已变化，请刷新后查看');expect(onOpen).not.toHaveBeenCalled();
 });
 it('重新挂载后的同一事件不会重复创建系统通知',async()=>{
  const view=mount();emit();await waitFor(()=>expect(natives).toHaveLength(1));view.unmount();mount();emit();await settle();expect(natives).toHaveLength(1);
 });
 it('多个订阅同时收到事件只创建一次系统通知',async()=>{
  mount();mount();emit();await waitFor(()=>expect(natives).toHaveLength(1));await settle();expect(natives).toHaveLength(1);
 });
 it('身份切换关闭旧通知、丢弃排队页内提醒，旧点击失效',async()=>{
  const view=mount();act(()=>visible(false));emit();await waitFor(()=>expect(natives).toHaveLength(1));
  view.rerender({enabled:true,identity:{...identity,user_id:'other'},onOpen,customerName});act(()=>visible(true));
  expect(natives[0].close).toHaveBeenCalled();act(()=>natives[0].onclick?.(new Event('click')));await settle();
  expect(onOpen).not.toHaveBeenCalled();expect(screen.queryByRole('button',{name:'查看会话'})).toBeNull();
 });
});

describe('转人工事件边界',()=>{
 it.each([{kind:'reception'},{reception_mode:'ai'},{previous_reception_mode:'human'},{event_id:''},{control_version:1},{control_version:2.5},{occurred_at:'invalid'}])
 ('不接受不完整或不表示切换成功的事件：%j',change=>expect(humanHandoffEvent({...event,...change})).toBeNull());
});

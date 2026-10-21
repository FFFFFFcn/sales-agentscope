import {businessSnapshotFixture} from '../test-support/business-snapshot-fixture';
import {beforeEach,afterEach,describe,it,expect,vi} from 'vitest';
import {render,screen,fireEvent,act,within} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import {api} from '../api';
import {TestEventSource} from '../test-support/setup';
import {HoverHintsProvider} from './HoverHints';
import BusinessPreview from './BusinessPreview';
import BusinessChatPage from './BusinessChatPage';

vi.mock('../api',async original=>({...await original<object>(),api:vi.fn()}));
vi.mock('../useErrorMessage',()=>({useDiagnosticMessage:vi.fn(),useErrorMessage:vi.fn()}));
vi.mock('./BusinessCustomerCreateModal',()=>({default:()=>null}));
vi.mock('./BusinessKnowledgeDrawer',()=>({default:()=>null}));
vi.mock('./SystemOperationLogModal',()=>({default:()=>null}));

const request=vi.mocked(api);
const directoryCalls=()=>request.mock.calls.map(([path])=>path).filter(path=>path.startsWith('/business/customers?'));
const tick=async(ms=0)=>{await act(async()=>{await vi.advanceTimersByTimeAsync(ms);});};
const mount=(page:'workbench'|'chat'='workbench')=>render(<ConfigProvider button={{autoInsertSpace:false}}><App><HoverHintsProvider>{page==='chat'?<BusinessChatPage/>:<BusinessPreview strict/>}</HoverHintsProvider></App></ConfigProvider>);
const nearBottom=(list:HTMLElement)=>{
 Object.defineProperties(list,{scrollHeight:{configurable:true,value:3000},clientHeight:{configurable:true,value:600},scrollTop:{configurable:true,writable:true,value:2240}});
 fireEvent.scroll(list);
};
const customers=Array.from({length:101},(_,index)=>({customer_id:String(index+1),display_name:`客户${index+1}`,
 reception_mode:'human',current_stage:'LV1',created_at:'2026-10-01T00:00:00Z'}));

beforeEach(()=>{
 vi.useFakeTimers();request.mockReset();sessionStorage.clear();localStorage.clear();
 window.history.replaceState(null,'','/#/workbench?customer_id=1');TestEventSource.instances=[];
 request.mockImplementation(businessSnapshotFixture(async path=>{
  const url=new URL(path,'http://test');
  if(path==='/business/identity')return {user_id:'2',enterprise_id:'5'} as any;
  if(url.pathname==='/business/customers'){
   const page=Number(url.searchParams.get('page')||1),size=Number(url.searchParams.get('page_size')||50);
   return {customers:customers.slice((page-1)*size,page*size),total:customers.length} as any;
  }
  const match=url.pathname.match(/^\/business\/customers\/(\d+)\/(.+)$/);
  if(match){const [,id,operation]=match;
   if(operation==='messages')return {source_kind:'business_api',customer_id:id,conversation_id:`c-${id}`,
    reception_mode:'human',control_version:1,last_message_seq:1,items:[{message_id:`m-${id}`,seq:1,
     role:'customer',content:`会话正文${id}`,message_type:1}],local_visible:[],has_more:false,next_before_seq:null} as any;
   if(operation==='analysis/status')return {customer_id:id,conversation_id:`c-${id}`,analysis_revision:1,
    analyzed_through_seq:1,pending:null} as any;
   if(operation==='workbench-read')return {source_kind:'business_api',sources:{},
    customer:{customer_id:id,display_name:`客户${id}`},profile:null,target:null,orders:[],product_usage:[],
    customer_usage_max:{used_days:null,product_id:null},dynamics:null,analysis_context:null} as any;
  }
  return {} as any;
 }));
});
afterEach(()=>vi.useRealTimers());

describe('工作台客户目录请求',()=>{
 it.each(['workbench','chat'] as const)('%s 首次只读50条，滚动自动接续分页且不重复请求',async page=>{
  let resolvePage!:(value:unknown)=>void;
  const nextPage=new Promise(resolve=>{resolvePage=resolve;});
  const read=request.getMockImplementation()!;
  request.mockImplementation((path,...args)=>path==='/business/customers?page=2&page_size=50'?nextPage as any:read(path,...args));
  const view=mount(page);await tick();const list=view.container.querySelector<HTMLElement>('.customer-list')!;
  expect(directoryCalls()).toEqual(['/business/customers?page=1&page_size=50']);
  expect(screen.getByText('会话正文1')).toBeTruthy();
  expect(list.querySelectorAll('.customer-row')).toHaveLength(30);
  expect(within(list).queryByRole('button',{name:/加载更多客户/})).toBeNull();
  nearBottom(list);await tick();
  expect(list.querySelectorAll('.customer-row')).toHaveLength(50);
  expect(directoryCalls()).toHaveLength(1);
  nearBottom(list);nearBottom(list);nearBottom(list);await tick();
  expect(directoryCalls()).toEqual(['/business/customers?page=1&page_size=50','/business/customers?page=2&page_size=50']);
  expect(within(list).getByRole('status').textContent).toBe('正在加载客户…');
  await act(async()=>resolvePage({customers:customers.slice(50,100),total:customers.length}));await tick();
  expect(list.querySelectorAll('.customer-row')).toHaveLength(80);expect(list.scrollTop).toBe(2240);
  expect(within(list).queryByRole('status')).toBeNull();
  nearBottom(list);nearBottom(list);await tick();
  expect(list.querySelectorAll('.customer-row')).toHaveLength(101);
  expect(list.textContent).toContain('客户101');
  expect(directoryCalls()).toEqual(['/business/customers?page=1&page_size=50','/business/customers?page=2&page_size=50','/business/customers?page=3&page_size=50']);
  nearBottom(list);await tick();expect(directoryCalls()).toHaveLength(3);
 });

 it('连接建立后连续切换客户只读取所选会话，保留同一个SSE订阅',async()=>{
  mount();await tick();
  expect(TestEventSource.instances).toHaveLength(1);
  const source=TestEventSource.instances[0];
  const baseline=directoryCalls().length;
  await act(async()=>{source.dispatchEvent(new Event('open'));});await tick();
  expect(directoryCalls()).toHaveLength(baseline);
  for(const id of ['2','3','1']){
   const start=request.mock.calls.length;
   fireEvent.click(screen.getByRole('button',{name:`查看客户${id}的会话`}));await tick();
   expect(screen.getByText(`会话正文${id}`)).toBeTruthy();
   expect(request.mock.calls.slice(start).map(([path])=>path).filter(path=>!path.split('?')[0].endsWith('/analysis-preview')).sort()).toEqual([
    `/business/customers/${id}/snapshot?include_panel=true`,
   ].sort());
   expect(directoryCalls()).toHaveLength(baseline);
   expect(TestEventSource.instances).toHaveLength(1);
   expect(source.closed).toBe(false);
  }
  await act(async()=>{source.dispatchEvent(new Event('error'));source.dispatchEvent(new Event('open'));});await tick();
  expect(directoryCalls()).toHaveLength(baseline+1);
 });

 it('客户消息只更新目录单行及当前会话',async()=>{
  mount();await tick();
  const baseline=directoryCalls().length;
  const start=request.mock.calls.length;
  await act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'1',kind:'message'});});await tick(250);
  expect(directoryCalls()).toHaveLength(baseline);
  expect(request.mock.calls.slice(start).map(([path])=>path).filter(path=>!path.split('?')[0].endsWith('/analysis-preview')).sort()).toEqual(['/business/customers/1/snapshot?include_panel=true'].sort());
 });

 it('已加载2页后新客户事件只刷新第一页50条',async()=>{
  const view=mount();await tick();const list=view.container.querySelector<HTMLElement>('.customer-list')!;
  nearBottom(list);nearBottom(list);await tick();request.mockClear();
  await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'102',kind:'created'}));await tick(500);
  expect(directoryCalls()).toEqual(['/business/customers?page=1&page_size=50']);
  expect(request.mock.calls.some(([path])=>path==='/business/identity')).toBe(false);
 });

 it('其他已加载客户消息只读取目录单行，分析事件不读取目录',async()=>{
  mount();await tick();request.mockClear();
  await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'2',kind:'message'}));await tick(500);
  expect(request.mock.calls.map(([path])=>path)).toEqual(['/business/customers/2/directory-entry']);
  request.mockClear();
  await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'2',kind:'analysis'}));await tick(250);
  expect(request).not.toHaveBeenCalled();
 });

 it('搜索时按需补全目录，清除搜索复用已经加载的客户',async()=>{
  mount();await tick();
  expect(directoryCalls()).toEqual(['/business/customers?page=1&page_size=50']);
  fireEvent.change(screen.getByRole('textbox',{name:'搜索微信名'}),{target:{value:'客户101'}});
  await tick();
  expect(directoryCalls()).toHaveLength(1);
  await act(async()=>{await vi.advanceTimersByTimeAsync(250);});
  expect(screen.getByRole('button',{name:'查看客户101的会话'})).toBeTruthy();
  expect(directoryCalls()).toEqual([
   '/business/customers?page=1&page_size=50',
   '/business/customers?page=1&page_size=50',
   '/business/customers?page=2&page_size=50',
   '/business/customers?page=3&page_size=50',
  ]);
  const baseline=directoryCalls().length;
  fireEvent.change(screen.getByRole('textbox',{name:'搜索微信名'}),{target:{value:''}});
  await act(async()=>{await vi.advanceTimersByTimeAsync(250);});
  expect(directoryCalls()).toHaveLength(baseline);
  expect(screen.getByRole('button',{name:'查看客户1的会话'})).toBeTruthy();
 });
 it('分页失败后停止请求，后续滚动可重试',async()=>{
  const read=request.getMockImplementation()!;let failed=false;
  request.mockImplementation((path,...args)=>{
   if(path==='/business/customers?page=2&page_size=50'&&!failed){failed=true;return Promise.reject(new Error('读取失败'));}
   return read(path,...args);
  });
  const view=mount();await tick();const list=view.container.querySelector<HTMLElement>('.customer-list')!;
  nearBottom(list);nearBottom(list);await tick();
  expect(directoryCalls().filter(path=>path.includes('page=2&'))).toHaveLength(1);
  await tick(5000);expect(directoryCalls().filter(path=>path.includes('page=2&'))).toHaveLength(1);
  nearBottom(list);await tick();
  expect(directoryCalls().filter(path=>path.includes('page=2&'))).toHaveLength(2);
  expect(list.querySelectorAll('.customer-row')).toHaveLength(80);
 });
});

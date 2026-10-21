import {beforeEach,afterEach,describe,it,expect,vi} from 'vitest';
import {render,screen,fireEvent,waitFor,act,within} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import {api} from '../api';
import {MOBILE_CHAT_QUERY} from '../useMobileChatViewport';
import BusinessChatPage from './BusinessChatPage';

vi.mock('../api',async original=>({...await original<object>(),api:vi.fn()}));
const request=vi.mocked(api);
const originalMedia=window.matchMedia;
let mobile=true;
let changeViewport:()=>void;
const customers=[{customer_id:'17',display_name:'小林',unread_count:2,last_message:{preview:'你好',sent_at:'2026-10-18T01:00:00Z'}},
 {customer_id:'18',display_name:'小陈',unread_count:1,last_message:{preview:'你好',sent_at:'2026-10-18T00:00:00Z'}}];
const identity={user_id:'mobile-test',enterprise_id:'test'};
function snapshot(id:string){return {identity,customer:customers.find(row=>row.customer_id===id),
 messages:{source_kind:'business_api',delivery_channel:'web',customer_id:id,conversation_id:`chat-${id}`,reception_mode:'ai',control_version:1,
  last_message_seq:1,items:[{message_id:`message-${id}`,seq:1,role:'ai',content:`${id} 的完整回复`,message_type:1}],local_visible:[],has_more:false,next_before_seq:null},
 analysis:{customer_id:id,conversation_id:`chat-${id}`,analysis_revision:1,reply:null}};}
function mount(){return render(<ConfigProvider button={{autoInsertSpace:false}}><App><BusinessChatPage/></App></ConfigProvider>);}
function view(){return document.querySelector('.chat-page')?.getAttribute('data-mobile-view');}
beforeEach(()=>{
 sessionStorage.clear();localStorage.clear();request.mockReset();mobile=true;
 window.history.replaceState(null,'','/#/chat');
 window.matchMedia=vi.fn(query=>query===MOBILE_CHAT_QUERY?{
  get matches(){return mobile;},media:query,onchange:null,
  addEventListener:(_name:string,listener:EventListenerOrEventListenerObject)=>{changeViewport=()=>typeof listener==='function'?listener(new Event('change')):listener.handleEvent(new Event('change'));},
  removeEventListener:vi.fn(),addListener:vi.fn(),removeListener:vi.fn(),dispatchEvent:()=>true,
 }:originalMedia(query));
 request.mockImplementation(async(path:string)=>{
  if(path.startsWith('/business/customers?'))return {identity,customers,total:2} as any;
  const match=path.match(/\/business\/customers\/(\d+)\/snapshot/);
  if(match)return snapshot(match[1]) as any;
  throw new Error(`Unexpected request: ${path}`);
 });
});
afterEach(()=>{window.matchMedia=originalMedia;});

describe('customer chat mobile navigation',()=>{
 it('starts on the list without reading or acknowledging the first conversation',async()=>{
  mount();await screen.findByRole('button',{name:'以小林的身份对话'});
  expect(view()).toBe('list');expect(screen.queryByRole('log')).toBeNull();
  expect(request.mock.calls.some(([path])=>path.includes('/snapshot'))).toBe(false);
 });
 it('opens a conversation, returns to the same filtered list, and supports browser forward',async()=>{
  mount();await screen.findByRole('button',{name:'以小林的身份对话'});
  fireEvent.change(screen.getByRole('textbox',{name:'搜索微信名'}),{target:{value:'小林'}});
  const list=document.querySelector('.customer-list') as HTMLElement;list.scrollTop=120;
  fireEvent.click(screen.getByRole('button',{name:'以小林的身份对话'}));
  await screen.findByText('17 的完整回复');expect(view()).toBe('conversation');
  fireEvent.click(screen.getByRole('button',{name:'返回会话列表'}));
  await waitFor(()=>expect(view()).toBe('list'));
  expect((screen.getByRole('textbox',{name:'搜索微信名'}) as HTMLInputElement).value).toBe('小林');
  expect(list.scrollTop).toBe(120);expect(screen.queryByRole('log')).toBeNull();
  act(()=>window.history.forward());
  await waitFor(()=>expect(view()).toBe('conversation'));await screen.findByText('17 的完整回复');
 });
 it('provides a usable back button while a directly linked conversation is loading',async()=>{
  window.history.replaceState(null,'','/#/chat?customer_id=17');
  let finish:(value:any)=>void=()=>{};
  request.mockImplementation(async(path:string)=>path.includes('/snapshot')?new Promise(resolve=>{finish=resolve;}):{identity,customers,total:2} as any);
  mount();await screen.findByRole('button',{name:'以小林的身份对话'});
  await waitFor(()=>expect(request.mock.calls.some(([path])=>path.includes('/snapshot'))).toBe(true));
  fireEvent.click(screen.getByRole('button',{name:'返回会话列表'}));
  expect(view()).toBe('list');expect(location.hash).toBe('#/chat');
  await act(async()=>{finish(snapshot('17'));});
  expect(screen.queryByRole('log')).toBeNull();
 });
 it('keeps desktop automatic selection and switches to the list when resized to mobile',async()=>{
  mobile=false;mount();await screen.findByText('17 的完整回复');
  expect(location.hash).toBe('#/chat');
  act(()=>{mobile=true;changeViewport();});
  await waitFor(()=>expect(screen.queryByRole('log')).toBeNull());
  expect(view()).toBe('list');
 });
 it('shows the current human reception status beside the mobile name and clears it when AI resumes',async()=>{
  window.history.replaceState(null,'','/#/chat?customer_id=17');
  let mode:'human'|'ai'='human';
  request.mockImplementation(async(path:string)=>{
   if(path.includes('/snapshot')){
    const result=snapshot('17');result.messages.reception_mode=mode;
    return result as any;
   }
   return {identity,customers,total:2} as any;
  });
  mount();await screen.findByText('17 的完整回复');
  const header=within(document.querySelector('.chat-header') as HTMLElement);
  expect(header.getByRole('img',{name:'人工接待'})).toBeTruthy();
  mode='ai';fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));
  await waitFor(()=>expect(header.queryByRole('img',{name:'人工接待'})).toBeNull());
 });
 it('keeps the new reception icon exclusive to mobile',async()=>{
  mobile=false;window.history.replaceState(null,'','/#/chat?customer_id=17');
  request.mockImplementation(async(path:string)=>{
   if(path.includes('/snapshot')){const result=snapshot('17');result.messages.reception_mode='human';return result as any;}
   return {identity,customers,total:2} as any;
  });
  mount();await screen.findByText('17 的完整回复');
  expect(within(document.querySelector('.chat-header') as HTMLElement).queryByRole('img',{name:'人工接待'})).toBeNull();
 });
 it('uses Enter as a line break on mobile instead of sending the draft',async()=>{
  window.history.replaceState(null,'','/#/chat?customer_id=17');mount();await screen.findByText('17 的完整回复');
  const input=screen.getByRole('textbox',{name:'客户消息内容'});
  fireEvent.change(input,{target:{value:'测试草稿'}});fireEvent.keyDown(input,{key:'Enter'});
  expect(request.mock.calls.some(([,body])=>body!==undefined)).toBe(false);
  expect((input as HTMLTextAreaElement).value).toBe('测试草稿');
 });
});

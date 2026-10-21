import {useState} from 'react';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {App} from 'antd';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from '../api';
import BusinessCustomerCreateModal from './BusinessCustomerCreateModal';

vi.mock('../api',()=>({api:vi.fn()}));
const mockApi=vi.mocked(api);
const scope='same-owner';
const key='business-customer-create-outbox-v1:'+scope;
const confirmedKey='business-customer-create-confirmed-v1:'+scope;
const pending={request_id:'original',username:'old-name',scenario:'new',user_source:'SAILING',repurchase_target_id:'T1',product_id:'P1'};
const receipt={customer_id:'297',conversation_id:'295',display_name:'renamed',welcome_status:'synced'};
const options={sources:[{value:'短信',label:'短信'}],targets:[{repurchase_target_id:'T1',name:'目标',products:[{product_id:'P1',name:'商品',specification:'盒'}],diseases:[]}]};
const statusPath='/business/demo-customers/creation-status?request_id=original';
function ui(onCreated=vi.fn()){
 function Harness(){const [open,setOpen]=useState(true);return <><button onClick={()=>setOpen(true)}>打开创建</button><BusinessCustomerCreateModal open={open} storageScope={scope} onClose={()=>setOpen(false)} onCreated={onCreated}/></>;}
 return render(<App><Harness/></App>);
}
beforeEach(()=>{vi.restoreAllMocks();window.history.replaceState(null,'','/#/');sessionStorage.clear();localStorage.clear();mockApi.mockReset();});
describe('creation result recovery',()=>{
 it('puts promoted targets first and defaults to their first product without replacing a restored selection',async()=>{
  const promoted={repurchase_target_id:'PROMOTED',name:'【主推】套餐',products:[{product_id:'MAIN',name:'主推商品',specification:'瓶'},{product_id:'SECOND',name:'配套商品',specification:'盒'}],diseases:[]};
  mockApi.mockResolvedValue({...options,targets:[...options.targets,promoted]});
  const page=ui();
  await screen.findByText('主推商品（瓶） · 【主推】套餐');
  fireEvent.mouseDown(screen.getByRole('combobox',{name:'目标商品'}));
  expect(Array.from(document.querySelectorAll('.ant-select-item-option-content'),row=>row.textContent)).toEqual([
   '主推商品（瓶） · 【主推】套餐','配套商品（盒） · 【主推】套餐','商品（盒） · 目标',
  ]);
  page.unmount();sessionStorage.setItem(key,JSON.stringify(pending));
  mockApi.mockImplementation(async path=>path===statusPath?{status:'unknown',request_id:'original'}:{...options,targets:[...options.targets,promoted]});
  ui();await screen.findByText('商品（盒） · 目标');
  expect(JSON.parse(sessionStorage.getItem(key)!).product_id).toBe('P1');
 });
 it('allows correcting a rejected target only when the server confirms no creation was submitted',async()=>{
  mockApi.mockImplementation(async(path,body)=>{
   if(path==='/business/demo-customers')throw Object.assign(new Error('目标商品已变化'),{code:'demo_create_validation',submission_stage:'not_submitted',request_id:(body as Record<string,unknown>).request_id});
   return options;
  });ui();
  await screen.findByText('商品（盒） · 目标');
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'新客户'}});
  fireEvent.click(screen.getByRole('button',{name:'创建客户'}));
  await screen.findByText('目标商品已变化');
  await waitFor(()=>expect(screen.getByRole('combobox',{name:'目标商品'}).getAttribute('disabled')).toBeNull());
  expect(sessionStorage.getItem(key)).toBeNull();
  expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(false);
 });
 it('saves a chosen first-consultation product with its own target and no orders',async()=>{
  const choices={...options,targets:[...options.targets,{repurchase_target_id:'T2',name:'另一目标',products:[{product_id:'P2',name:'另一商品',specification:'包'}],diseases:[]}]};
  mockApi.mockImplementation(async path=>path==='/business/demo-customers'?receipt:choices);
  const onCreated=vi.fn();ui(onCreated);
  await screen.findByText('商品（盒） · 目标');
  expect(screen.queryByText('首购订单')).toBeNull();
  fireEvent.mouseDown(screen.getByRole('combobox',{name:'目标商品'}));
  fireEvent.click(await screen.findByText('另一商品（包） · 另一目标'));
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'新客户'}});
  fireEvent.click(screen.getByRole('button',{name:'创建客户'}));
  await waitFor(()=>expect(onCreated).toHaveBeenCalledWith(receipt));
  const body=mockApi.mock.calls.find(([path])=>path==='/business/demo-customers')![1];
  expect(body).toMatchObject({scenario:'new',repurchase_target_id:'T2',product_id:'P2'});
  expect(body).not.toHaveProperty('target_product');expect(body).not.toHaveProperty('repurchase_orders');
 });
 it('uses business source options, defaults to SMS and saves the chosen value',async()=>{
  const choices={...options,sources:[{value:'REMOTE_OTHER',label:'业务其他来源'},...options.sources]};
  mockApi.mockImplementation(async path=>path==='/business/demo-customers'?receipt:choices);
  const onCreated=vi.fn();ui(onCreated);
  await screen.findByText('短信');
  const source=screen.getByRole('combobox',{name:'用户来源'});
  fireEvent.mouseDown(source);fireEvent.click(await screen.findByText('业务其他来源'));
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'新客户'}});
  fireEvent.click(screen.getByRole('button',{name:'创建客户'}));
  await waitFor(()=>expect(onCreated).toHaveBeenCalledWith(receipt));
  expect(mockApi.mock.calls.find(([path])=>path==='/business/demo-customers')![1]).toMatchObject({user_source:'REMOTE_OTHER'});
 });
 it('requires a manual choice when SMS is absent and invents no source when the business list is empty',async()=>{
  mockApi.mockResolvedValue({...options,sources:[{value:'REMOTE_OTHER',label:'业务其他来源'}]});
  const page=ui();await screen.findByText('商品（盒） · 目标');
  expect(screen.queryByText('业务其他来源')).toBeNull();
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'新客户'}});
  expect((screen.getByRole('button',{name:'创建客户'}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.mouseDown(screen.getByRole('combobox',{name:'用户来源'}));fireEvent.click(await screen.findByText('业务其他来源'));
  expect((screen.getByRole('button',{name:'创建客户'}) as HTMLButtonElement).disabled).toBe(false);
  page.unmount();mockApi.mockResolvedValue({...options,sources:[],source_mode:'free_text'});ui();
  await screen.findByText('暂无来源选项，请联系管理员配置。');
  expect(screen.queryByText('其他')).toBeNull();expect(screen.queryByText('短信')).toBeNull();
  expect((screen.getByRole('combobox',{name:'用户来源'}) as HTMLInputElement).disabled).toBe(true);
 });
 it('edits the welcome per scenario and preserves each edit when switching back',async()=>{
  mockApi.mockResolvedValue(options);ui();
  const input=await screen.findByLabelText('欢迎语 *') as HTMLTextAreaElement;
  await waitFor(()=>expect(input.disabled).toBe(false));
  expect(input.value.trim().length).toBeGreaterThan(0);
  fireEvent.change(input,{target:{value:'首次咨询自定义欢迎\n请说说您的情况'}});
  fireEvent.mouseDown(screen.getByRole('combobox',{name:'进线场景'}));
  fireEvent.click(await screen.findByText('历史复购'));
  expect(input.value).toContain('复购');
  fireEvent.change(input,{target:{value:'复购自定义欢迎'}});
  fireEvent.mouseDown(screen.getByRole('combobox',{name:'进线场景'}));
  fireEvent.click(screen.getByText('首次咨询'));
  expect(input.value).toBe('首次咨询自定义欢迎\n请说说您的情况');
 });
 it('sends the edited welcome through the formal message endpoint without changing customer creation fields',async()=>{
  const fresh={...receipt,welcome_status:'not_requested'};
  mockApi.mockImplementation(async path=>path==='/business/demo-customers'?fresh:
   path.endsWith('/welcome')?{message_id:'welcome-edit',conversation_id:'295',seq:1,status:'visible',source_kind:'business_api'}:options);
  const onCreated=vi.fn();ui(onCreated);
  await waitFor(()=>expect(mockApi).toHaveBeenCalledWith('/customer-create-options'));
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'新客户'}});
  fireEvent.change(screen.getByLabelText('欢迎语 *'),{target:{value:'自定义欢迎语\n第二行'}});
  fireEvent.click(screen.getByRole('button',{name:'创建客户'}));
  await waitFor(()=>expect(onCreated).toHaveBeenCalledWith(fresh));
  const creation=mockApi.mock.calls.find(([path])=>path==='/business/demo-customers')![1] as Record<string,unknown>;
  expect(creation).not.toHaveProperty('welcome_text');
  expect(creation).toMatchObject({scenario:'new',repurchase_target_id:'T1',product_id:'P1'});
  expect(creation).not.toHaveProperty('target_product');
  expect(creation).not.toHaveProperty('repurchase_orders');
  expect(mockApi).toHaveBeenCalledWith('/business/customers/297/welcome',{
   conversation_id:'295',client_message_id:`welcome-${creation.request_id}`,text:'自定义欢迎语\n第二行',
  });
 });
 it('keeps an empty welcome editable and blocks submission before creating a customer',async()=>{
  mockApi.mockResolvedValue(options);ui();await waitFor(()=>expect(mockApi).toHaveBeenCalledWith('/customer-create-options'));
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'新客户'}});
  fireEvent.change(screen.getByLabelText('欢迎语 *'),{target:{value:'   '}});
  fireEvent.click(screen.getByRole('button',{name:'创建客户'}));
  await screen.findByText('请填写欢迎语（最多 8000 个字符）');
  expect(mockApi.mock.calls.some(([path])=>path==='/business/demo-customers')).toBe(false);
 });
 it('confirmed creation sends the frontend scenario text before handing the customer to the parent',async()=>{
  sessionStorage.setItem(key,JSON.stringify({...pending,scenario:'outside_cycle',welcome_text:'原请求中的自定义欢迎语'}));
  const fresh={...receipt,welcome_status:'not_requested'};
  mockApi.mockImplementation(async path=>{
   if(path===statusPath)return {status:'confirmed',request_id:'original',receipt:fresh};
   if(path==='/business/customers/297/welcome')return {message_id:'welcome-1',conversation_id:'295',seq:1,status:'visible',source_kind:'business_api'};
   return options;
  });
  const onCreated=vi.fn();ui(onCreated);
  await waitFor(()=>expect(onCreated).toHaveBeenCalledWith(fresh));
  expect(mockApi).toHaveBeenCalledWith('/business/customers/297/welcome',{
   conversation_id:'295',client_message_id:'welcome-original',text:'原请求中的自定义欢迎语',
  });
  expect(mockApi.mock.calls.filter(([path])=>path==='/business/demo-customers')).toHaveLength(0);
 });
 it('welcome failure preserves its request while the confirmed customer creation remains final',async()=>{
  sessionStorage.setItem(key,JSON.stringify(pending));
  mockApi.mockImplementation(async path=>{
   if(path===statusPath)return {status:'confirmed',request_id:'original',receipt:{...receipt,welcome_status:'not_requested'}};
   if(path.endsWith('/welcome'))throw new Error('欢迎语发送尚未确认');
   return options;
  });
  const onCreated=vi.fn();ui(onCreated);
  await waitFor(()=>expect(onCreated).toHaveBeenCalledTimes(1));
  expect(sessionStorage.getItem(key)).toBeNull();
  const saved=Object.keys(localStorage).find(key=>key.startsWith('sales-scenario-welcome-v1:'))!;
  expect(JSON.parse(localStorage.getItem(saved)!)).toMatchObject({body:{client_message_id:'welcome-original'}});
 });
 it('copied pending is recovered with GET and the same request, then reopening is editable',async()=>{
  sessionStorage.setItem(key,JSON.stringify(pending));
  mockApi.mockImplementation(async path=>path===statusPath?{status:'confirmed',request_id:'original',receipt}:options);
  const onCreated=vi.fn();ui(onCreated);
  await waitFor(()=>expect(onCreated).toHaveBeenCalledWith(receipt));
  expect(sessionStorage.getItem(key)).toBeNull();expect(JSON.parse(sessionStorage.getItem(confirmedKey)!)).toMatchObject({request_id:'original',receipt});
  expect(mockApi.mock.calls.every(([,body])=>body===undefined)).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'打开创建'}));
  await waitFor(()=>expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(false));
  expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).value).toBe('');
 });
 it.each(['unknown','offline','foreign'])('%s status preserves exact unknown body through close/reopen',async mode=>{
  sessionStorage.setItem(key,JSON.stringify(pending));
  mockApi.mockImplementation(async path=>{
   if(path!==statusPath)return options;
   if(mode==='offline')throw new Error('offline');
   return mode==='foreign'?{status:'confirmed',request_id:'other',receipt}:{status:'unknown',request_id:'original'};
  });
  const onCreated=vi.fn();ui(onCreated);
  await waitFor(()=>expect((screen.getByRole('button',{name:'创建客户'}) as HTMLButtonElement).disabled).toBe(false));
  expect(screen.queryByText('创建结果待核对，重试将沿用原请求')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'取 消'}));fireEvent.click(screen.getByRole('button',{name:'打开创建'}));
  await waitFor(()=>expect((screen.getByRole('button',{name:'创建客户'}) as HTMLButtonElement).disabled).toBe(false));
  expect(screen.queryByText('创建结果待核对，重试将沿用原请求')).toBeNull();
  expect(JSON.parse(sessionStorage.getItem(key)!)).toEqual(pending);expect(onCreated).not.toHaveBeenCalled();
  expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(true);
  expect(mockApi.mock.calls.every(([,body])=>body===undefined)).toBe(true);
 });
 it('final stored receipt clears only the matching copied request',async()=>{
  sessionStorage.setItem(key,JSON.stringify(pending));sessionStorage.setItem(confirmedKey,JSON.stringify({request_id:'original',receipt}));mockApi.mockResolvedValue(options);ui();
  await waitFor(()=>expect(mockApi).toHaveBeenCalledWith('/customer-create-options'));expect(sessionStorage.getItem(key)).toBeNull();expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(false);
  expect(mockApi).toHaveBeenCalledTimes(1);
 });
 it('opens the final conversation only after confirmed creation and focuses it without a waiting tab',async()=>{
  let resolve!:(value:typeof receipt)=>void;
  const creation=new Promise<typeof receipt>(done=>{resolve=done;});
  const focus=vi.fn();const newTab={opener:{},focus};
  const open=vi.spyOn(window,'open').mockReturnValue(newTab as unknown as Window);
  mockApi.mockImplementation(async(path,body)=>path==='/business/demo-customers'&&body?creation:options);
  render(<App><BusinessCustomerCreateModal open openChatInNewTab storageScope={scope} onClose={()=>{}} onCreated={()=>{}}/></App>);
  await screen.findByText('商品（盒） · 目标');
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'new-name'}});
  fireEvent.click(screen.getByRole('button',{name:'创建客户'}));
  await waitFor(()=>expect(mockApi.mock.calls.some(([path])=>path==='/business/demo-customers')).toBe(true));
  expect(open).not.toHaveBeenCalled();
  resolve(receipt);
  await waitFor(()=>expect(open).toHaveBeenCalledWith(expect.stringContaining('#/chat?customer_id=297'),'_blank'));
  expect(focus).toHaveBeenCalled();expect(newTab.opener).toBeNull();
  expect(sessionStorage.getItem(key)).toBeNull();
  expect(JSON.parse(sessionStorage.getItem(confirmedKey)!)).toMatchObject({receipt});
  expect(screen.queryByText('客户已创建')).toBeNull();
 });
 it('uses the current window when popup opening is blocked and shows no fallback toast',async()=>{
  vi.spyOn(window,'open').mockReturnValue(null);
  mockApi.mockImplementation(async(path,body)=>path==='/business/demo-customers'&&body?receipt:options);
  render(<App><BusinessCustomerCreateModal open openChatInNewTab storageScope={scope} onClose={()=>{}} onCreated={()=>{}}/></App>);
  await screen.findByText('商品（盒） · 目标');fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'new-name'}});
  fireEvent.click(screen.getByRole('button',{name:'创建客户'}));
  await waitFor(()=>expect(location.hash).toBe('#/chat?customer_id=297'));
  expect(screen.queryByRole('link',{name:'打开客户聊天页'})).toBeNull();
  expect(screen.queryByText('客户已创建')).toBeNull();
 });
 it('allows retry after every timeout, shows a toast each time and reuses the original request',async()=>{
  mockApi.mockImplementation(async(path,body)=>{
   if(path==='/business/demo-customers'&&body)throw new Error('请求超时，状态待核实。请勿重复操作。');
   return options;
  });ui();await screen.findByText('商品（盒） · 目标');
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'new-name'}});
  for(let attempt=1;attempt<=2;attempt++){
   fireEvent.click(screen.getByRole('button',{name:'创建客户'}));
   await waitFor(()=>expect(screen.getAllByText('创建超时，请重试')).toHaveLength(attempt));
   await waitFor(()=>expect((screen.getByRole('button',{name:'创建客户'}) as HTMLButtonElement).disabled).toBe(false));
  }
  const bodies=mockApi.mock.calls.filter(([path])=>path==='/business/demo-customers').map(([,body])=>body);
  expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);
  expect(screen.queryByText('创建结果待核对，重试将沿用原请求')).toBeNull();
  expect(screen.queryByRole('button',{name:'核对并创建'})).toBeNull();
 });
 it('hands off the created customer without waiting for welcome persistence and keeps failures out of toasts',async()=>{
  let rejectWelcome!:(reason:unknown)=>void;
  const welcome=new Promise((_,reject)=>{rejectWelcome=reject;});
  mockApi.mockImplementation(async(path,body)=>path==='/business/demo-customers'&&body?{...receipt,welcome_status:'not_requested'}:
   path.endsWith('/welcome')?welcome:options);
  const onCreated=vi.fn();ui(onCreated);await screen.findByText('商品（盒） · 目标');
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'new-name'}});
  fireEvent.click(screen.getByRole('button',{name:'创建客户'}));
  await waitFor(()=>expect(onCreated).toHaveBeenCalledTimes(1));
  rejectWelcome(new Error('welcome upstream failed'));
  await waitFor(()=>expect(sessionStorage.getItem(key)).toBeNull());
  expect(document.querySelector('.ant-message-notice')).toBeNull();
  expect(Object.keys(localStorage).some(key=>key.startsWith('sales-scenario-welcome-v1:'))).toBe(true);
 });
});

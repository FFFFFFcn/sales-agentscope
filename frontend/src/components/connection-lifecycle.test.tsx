import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {App as AntApp} from 'antd';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from '../api';
import BusinessConnectionModal from './BusinessConnectionModal';
import {HoverHintsProvider} from './HoverHints';
vi.mock('../api',()=>({api:vi.fn()}));
const mockApi=vi.mocked(api);
const info={framework:'AgentScope',version:'2.0.4',model:'fixture-model',base_url:'https://model.example.test',key_configured:true};
const business={base_url:'https://a.example.test',configured:true,source_kind:'server',execution_owner:'harness',delivery_channel:'web'};
function deferred<T>(){let resolve!:(value:T)=>void;let reject!:(reason:unknown)=>void;const promise=new Promise<T>((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};}
function show(){fireEvent.click(screen.getByRole('button',{name:'查看本地连接'}));}
async function close(){fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:/^关\s*闭$/}));await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());}
function ui(){return render(<AntApp><HoverHintsProvider><BusinessConnectionModal/></HoverHintsProvider></AntApp>);}
beforeEach(()=>{mockApi.mockReset();localStorage.clear();sessionStorage.clear();});
describe('只读连接窗口生命周期',()=>{
 it('尚未打开不读取，打开只读取当前运行信息且没有保存入口',async()=>{
  mockApi.mockImplementation(async path=>path==='/harness/info'?info:business);
  ui();expect(mockApi).not.toHaveBeenCalled();show();await screen.findByText(business.base_url);
  expect(mockApi.mock.calls).toEqual([['/harness/info'],['/business/info']]);
  const dialog=screen.getByRole('dialog');expect(within(dialog).queryByRole('textbox')).toBeNull();expect(within(dialog).queryByRole('button',{name:/保存|切换|测试连接/})).toBeNull();
  await close();expect(mockApi).toHaveBeenCalledTimes(2);
 });
 it('关闭后旧读取晚于新窗口返回，不能覆盖本次服务端信息',async()=>{
  const oldInfo=deferred<typeof info>(),oldBusiness=deferred<typeof business>();
  mockApi.mockResolvedValueOnce(info).mockResolvedValueOnce(business).mockReturnValueOnce(oldInfo.promise).mockReturnValueOnce(oldBusiness.promise)
   .mockResolvedValueOnce({...info,model:'new-model'}).mockResolvedValueOnce({...business,base_url:'https://b.example.test'});
  ui();show();await screen.findByText(business.base_url);await close();show();await close();show();await screen.findByText('https://b.example.test');
  await act(async()=>{oldInfo.resolve({...info,model:'old-model'});oldBusiness.resolve({...business,base_url:'https://old.example.test'});});
  expect(screen.getByText('new-model')).toBeTruthy();expect(screen.queryByText('old-model')).toBeNull();expect(screen.queryByText('https://old.example.test')).toBeNull();
 });
 it('重新打开清除上次显示，等本次两项读取均成功才展示配置',async()=>{
  const nextInfo=deferred<typeof info>(),nextBusiness=deferred<typeof business>();
  mockApi.mockResolvedValueOnce(info).mockResolvedValueOnce(business).mockReturnValueOnce(nextInfo.promise).mockReturnValueOnce(nextBusiness.promise);
  ui();show();await screen.findByText(business.base_url);await close();show();
  expect(screen.getByRole('status').textContent).toBe('正在读取连接信息…');expect(screen.queryByText(business.base_url)).toBeNull();
  await act(async()=>nextInfo.resolve({...info,model:'new-model'}));expect(screen.queryByText('new-model')).toBeNull();
  await act(async()=>nextBusiness.resolve({...business,base_url:'https://current.example.test'}));
  expect(screen.getByText('new-model')).toBeTruthy();expect(screen.getByText('https://current.example.test')).toBeTruthy();
 });
 it('任一信息读取失败保留错误，重开后可恢复当前只读结果',async()=>{
  mockApi.mockResolvedValueOnce(info).mockRejectedValueOnce(new Error('业务信息不可用'))
   .mockResolvedValueOnce(info).mockResolvedValueOnce(business);
  ui();show();expect((await screen.findByRole('alert')).textContent).toBe('业务信息不可用');
  expect(screen.queryByText('fixture-model')).toBeNull();await close();show();await screen.findByText(business.base_url);expect(screen.queryByRole('alert')).toBeNull();
 });
 it('卸载后完成的旧读取不污染另一个连接窗口',async()=>{
  const oldInfo=deferred<typeof info>(),oldBusiness=deferred<typeof business>();
  mockApi.mockReturnValueOnce(oldInfo.promise).mockReturnValueOnce(oldBusiness.promise)
   .mockResolvedValueOnce({...info,model:'current-model'}).mockResolvedValueOnce(business);
  const first=ui();show();first.unmount();ui();show();await screen.findByText('current-model');
  await act(async()=>{oldInfo.resolve({...info,model:'discarded-model'});oldBusiness.resolve({...business,base_url:'https://discarded.example.test'});});
  expect(screen.queryByText('discarded-model')).toBeNull();expect(screen.queryByText('https://discarded.example.test')).toBeNull();
  expect(screen.getByText('current-model')).toBeTruthy();
 });
 it('多次打开只查询白名单接口，不持久化或发送接口附带的秘密',async()=>{
  mockApi.mockImplementation(async path=>path==='/harness/info'?{...info,api_key:'synthetic-private-key'}:{...business,token:'synthetic-private-token'});
  ui();for(let index=0;index<2;index++){
   show();await screen.findByText(business.base_url);expect(screen.getByRole('dialog').textContent).not.toMatch(/synthetic-private/);await close();
  }
  expect(mockApi.mock.calls).toEqual([['/harness/info'],['/business/info'],['/harness/info'],['/business/info']]);
  expect(localStorage.length).toBe(0);expect(sessionStorage.length).toBe(0);
 });
});

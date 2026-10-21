import {useState,type ReactNode} from 'react';
import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {App as AntApp} from 'antd';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {api,type Detail,type DebugData} from '../api';
import type {ChatflowPreviewReport} from '../chatflow-preview';
import BusinessConnectionModal from './BusinessConnectionModal';
import BusinessCustomerCreateModal from './BusinessCustomerCreateModal';
import BusinessKnowledgeDrawer from './BusinessKnowledgeDrawer';
import PersonalScripts from './PersonalScripts';
import CustomerHistoryFields,{emptyHistory,type HistoryInput} from './CustomerHistoryFields';
import {SalesAssistant,ScriptLibrary,ProductResources,buildScripts,answerAI} from './DemoModules';
import RepurchaseMetric from './RepurchaseMetric';
import PurchaseIntent from './PurchaseIntent';
import CustomerConcerns from './CustomerConcerns';
import RiskHandoff from './RiskHandoff';
import EmotionHandoff from './EmotionHandoff';
import RunObservability from './RunObservability';
import ScoreDetails from './ScoreDetails';
import TargetProducts from './TargetProducts';
import FieldOrigin from './FieldOrigin';
import {HoverHintsProvider,HoverHintsToggle} from './HoverHints';
import ChatflowCandidate from './ChatflowCandidate';
import ChatflowCandidateReply from './ChatflowCandidateReply';
import DeliveredMessageContent from './DeliveredMessageContent';
import ConversationDraftBubble from './ConversationDraftBubble';
import {CustomerAvatar,StaffAvatar,asset} from './Avatars';

vi.mock('../api',()=>({api:vi.fn()}));
const mockApi=vi.mocked(api);
const getComputed=vi.isMockFunction(window.getComputedStyle)?window.getComputedStyle.getMockImplementation()!:window.getComputedStyle.bind(window);
function ui(node:ReactNode){return render(<AntApp><HoverHintsProvider>{node}</HoverHintsProvider></AntApp>);}
function button(name:string|RegExp){return screen.getByRole('button',{name:typeof name==='string'?(value=>value.replace(/\s/g,'').endsWith(name.replace(/\s/g,''))):name});}
async function choose(label:string,option:string){
 fireEvent.mouseDown(screen.getByLabelText(label));
 const options=await screen.findAllByText(option,{selector:'.ant-select-item-option-content'});
 fireEvent.click(options.at(-1)!);
}
function deferred<T>(){let resolve!:(value:T)=>void;let reject!:(reason:unknown)=>void;const promise=new Promise<T>((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};}
beforeEach(()=>{mockApi.mockReset();localStorage.clear();sessionStorage.clear();if(vi.isMockFunction(window.matchMedia))window.matchMedia.mockImplementation((query:string)=>({matches:false,media:query,onchange:null,addListener:vi.fn(),removeListener:vi.fn(),addEventListener:vi.fn(),removeEventListener:vi.fn(),dispatchEvent:vi.fn()}));vi.spyOn(window,'getComputedStyle').mockImplementation(element=>getComputed(element));});
afterEach(()=>{vi.useRealTimers();vi.restoreAllMocks();});

describe('只读业务连接信息',()=>{
 const info={framework:'AgentScope',version:'2.0.4',model:'fixture-model',base_url:'https://model.example.test',key_configured:true};
 const business={base_url:'https://business.example.test',configured:true,source_kind:'server',execution_owner:'harness',delivery_channel:'web'};
 function reads(overrides:Partial<typeof business>={}){
  mockApi.mockImplementation(async path=>path==='/harness/info'?info:{...business,...overrides});
 }
 async function open(){fireEvent.click(button('查看本地连接'));return screen.findByRole('dialog',{name:'本地连接'});}
 it('只在打开时回读服务端连接，展示当前运行与投递信息',async()=>{
  reads();ui(<BusinessConnectionModal/>);expect(mockApi).not.toHaveBeenCalled();
  const dialog=await open();await within(dialog).findByText(business.base_url);
  expect(within(dialog).getByText('AgentScope 2.0.4')).toBeTruthy();
  expect(within(dialog).getByText('fixture-model')).toBeTruthy();expect(within(dialog).getByText(info.base_url)).toBeTruthy();
  expect(within(dialog).getByText('Harness')).toBeTruthy();expect(within(dialog).getByText('客户页与工作台共享会话')).toBeTruthy();
  expect(mockApi.mock.calls).toEqual([['/harness/info'],['/business/info']]);
 });
 it('凭据只显示是否已配置，接口意外附带的秘密不进入界面',async()=>{
  mockApi.mockImplementation(async path=>path==='/harness/info'?{...info,api_key:'synthetic-model-secret'}:{...business,token:'synthetic-business-secret'});
  ui(<BusinessConnectionModal/>);const dialog=await open();await within(dialog).findByText(business.base_url);
  expect(within(dialog).getAllByText('后端已配置')).toHaveLength(2);
  expect(dialog.textContent).not.toContain('synthetic-model-secret');expect(dialog.textContent).not.toContain('synthetic-business-secret');
  expect(within(dialog).queryByRole('textbox')).toBeNull();expect(within(dialog).queryByRole('combobox')).toBeNull();
 });
 it('未配置的业务和模型认证保持未配置状态，不伪造有效身份',async()=>{
  mockApi.mockImplementation(async path=>path==='/harness/info'?{...info,key_configured:false}:{...business,configured:false,execution_owner:'unknown',delivery_channel:'external'});
  ui(<BusinessConnectionModal/>);const dialog=await open();await within(dialog).findByText(business.base_url);
  expect(within(dialog).getAllByText('后端未配置')).toHaveLength(2);
  expect(within(dialog).queryByText('Harness')).toBeNull();expect(within(dialog).queryByText('客户页与工作台共享会话')).toBeNull();
 });
 it('读取失败显示具体错误，窗口不提供连接写入或诊断动作',async()=>{
  mockApi.mockRejectedValue(new Error('连接信息读取失败'));ui(<BusinessConnectionModal/>);const dialog=await open();
  expect((await within(dialog).findByRole('alert')).textContent).toBe('连接信息读取失败');
  expect(within(dialog).queryByRole('button',{name:/保存|测试连接|切换/})).toBeNull();
  expect(mockApi.mock.calls.every(([,body])=>body===undefined)).toBe(true);
 });
 it('关闭后重新打开回读当前配置，不复用上次连接结果',async()=>{
  reads();ui(<BusinessConnectionModal/>);let dialog=await open();await within(dialog).findByText(business.base_url);
  fireEvent.click(within(dialog).getByRole('button',{name:/^关\s*闭$/}));await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  reads({base_url:'https://changed.example.test'});dialog=await open();await within(dialog).findByText('https://changed.example.test');
  expect(within(dialog).queryByText(business.base_url)).toBeNull();expect(mockApi).toHaveBeenCalledTimes(4);
 });
 it('关闭只读窗口不改浏览器状态，不提交连接或凭据',async()=>{
  localStorage.setItem('existing-setting','retained');sessionStorage.setItem('existing-session','retained');
  reads();ui(<BusinessConnectionModal/>);const dialog=await open();await within(dialog).findByText(business.base_url);
  fireEvent.click(within(dialog).getByRole('button',{name:/^关\s*闭$/}));await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  expect(localStorage.getItem('existing-setting')).toBe('retained');expect(sessionStorage.getItem('existing-session')).toBe('retained');
  expect(mockApi.mock.calls).toEqual([['/harness/info'],['/business/info']]);
 });
});

describe('测试客户创建',()=>{
 const options={sources:[{value:'weixin',label:'微信'}],targets:[{repurchase_target_id:'T1',name:'复购目标',enabled:true,cycle_days:30,metadata:{origin:'catalog'},products:[{product_id:'P1',name:'商品一',specification:'盒',enabled:false,notes:null}],diseases:['湿疹']}]};
 async function fill(){await waitFor(()=>expect(mockApi).toHaveBeenCalledWith('/customer-create-options'));fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:' 阳光 '}});await choose('用户来源','微信');await choose('目标商品','商品一（盒） · 复购目标'); }
 it('身份未就绪禁止编辑，身份确认重挂载后可正常创建',async()=>{
  mockApi.mockResolvedValueOnce(options).mockResolvedValueOnce(options).mockResolvedValueOnce({customer_id:'ready',conversation_id:'ready-conversation',welcome_status:'synced'});
  const onCreated=vi.fn();
  function IdentityHarness(){const [ready,setReady]=useState(false);return <><button onClick={()=>setReady(true)}>确认身份</button><BusinessCustomerCreateModal key={ready?'ready-scope':''} storageScope={ready?'ready-scope':undefined} open onClose={()=>{}} onCreated={onCreated}/></>;}
  ui(<IdentityHarness/>);await waitFor(()=>expect(mockApi).toHaveBeenCalledWith('/customer-create-options'));
  for(const label of ['客户昵称 *','进线场景','用户来源','目标商品'])expect((screen.getByLabelText(label) as HTMLInputElement).disabled).toBe(true);
  // Even a programmatic change must not create an unscoped draft.
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'身份未确认草稿'}});
  expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).value).toBe('');
  expect((button('创建客户') as HTMLButtonElement).disabled).toBe(true);expect(screen.queryByLabelText('首购支付时间')).toBeNull();
  fireEvent.click(button('确认身份'));await waitFor(()=>expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(false));
  await fill();fireEvent.click(button('创建客户'));await waitFor(()=>expect(onCreated).toHaveBeenCalledWith(expect.objectContaining({customer_id:'ready',conversation_id:'ready-conversation'})));
  expect(mockApi).toHaveBeenLastCalledWith('/business/demo-customers',expect.objectContaining({username:'阳光',scenario:'new'}),20000);
 });
 it('页面按身份作用域重建表单，失效身份禁发且新身份不显示旧资料',async()=>{
  mockApi.mockResolvedValue(options);
  const view=ui(<BusinessCustomerCreateModal key="ready-scope" storageScope="ready-scope" open onClose={()=>{}} onCreated={()=>{}}/>);await fill();await choose('进线场景','历史复购');
  expect(screen.getByLabelText('首购支付时间')).toBeTruthy();
  view.rerender(<AntApp><HoverHintsProvider><BusinessCustomerCreateModal key="" open onClose={()=>{}} onCreated={()=>{}}/></HoverHintsProvider></AntApp>);
  expect(screen.queryByLabelText('首购支付时间')).toBeNull();expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(true);
  expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).value).toBe('');expect((button('创建客户') as HTMLButtonElement).disabled).toBe(true);
  view.rerender(<AntApp><HoverHintsProvider><BusinessCustomerCreateModal key="other-scope" storageScope="other-scope" open onClose={()=>{}} onCreated={()=>{}}/></HoverHintsProvider></AntApp>);
  await waitFor(()=>expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(false));
  expect(screen.queryByLabelText('首购支付时间')).toBeNull();expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).value).toBe('');
  expect(mockApi.mock.calls.some(([path])=>path==='/business/demo-customers')).toBe(false);
 });
 it('默认选择短信、第一个商品及首次咨询，并提交默认值',async()=>{
  mockApi.mockResolvedValueOnce({...options,sources:[{value:'weixin',label:'微信'},{value:'短信',label:'短信'}]}).mockResolvedValueOnce({customer_id:'defaults',conversation_id:'conversation-defaults',welcome_status:'synced'});
  const onCreated=vi.fn();ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={onCreated}/>);
  await screen.findByText('短信');expect(screen.getByText('商品一（盒） · 复购目标')).toBeTruthy();
  expect(screen.getByRole('combobox',{name:'进线场景'}).closest('.ant-select')?.textContent).toContain('首次咨询');
  fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'平安喜乐'}});
  fireEvent.click(button('创建客户'));await waitFor(()=>expect(onCreated).toHaveBeenCalled());
  expect(mockApi).toHaveBeenLastCalledWith('/business/demo-customers',expect.objectContaining({scenario:'new',user_source:'短信',repurchase_target_id:'T1',product_id:'P1'}),20000);
  expect(mockApi.mock.calls[1][1]).not.toHaveProperty('gender');expect(mockApi.mock.calls[1][1]).not.toHaveProperty('mobile');
 });
 it('隐藏详情与标题，并提交客户身份与成功回执',async()=>{
  const created={customer_id:'C1',conversation_id:'S1',display_name:'阳光',welcome_status:'synced'};mockApi.mockResolvedValueOnce(options).mockResolvedValueOnce(created);
  const onClose=vi.fn(),onCreated=vi.fn();ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={onClose} onCreated={onCreated}/>);
  expect((button('创建客户') as HTMLButtonElement).disabled).toBe(true);await fill();
  expect(screen.queryByLabelText('当前目标商品详情')).toBeNull();expect(screen.queryByText('新建测试客户')).toBeNull();
  expect(screen.queryByLabelText('性别')).toBeNull();expect(screen.queryByLabelText('手机号')).toBeNull();fireEvent.click(button('创建客户'));
  await waitFor(()=>expect(onCreated).toHaveBeenCalledWith(created));expect(onClose).toHaveBeenCalledTimes(1);
  expect(mockApi).toHaveBeenLastCalledWith('/business/demo-customers',expect.objectContaining({username:'阳光',user_source:'weixin',repurchase_target_id:'T1',product_id:'P1',scenario:'new'}),20000);
  expect((mockApi.mock.calls[1][1] as any).request_id).toMatch(/^[\w-]+$/);
 });
 it('失败锁定本次信息，重试沿用原请求，成功后恢复表单',async()=>{
  mockApi.mockResolvedValueOnce(options).mockRejectedValueOnce(new Error('网络暂未确认')).mockResolvedValueOnce({customer_id:'C2',conversation_id:'conversation-C2',welcome_status:'queued'});
  const onCreated=vi.fn();ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={onCreated}/>);await fill();fireEvent.click(button('创建客户'));
  await screen.findByText('网络暂未确认');
  const original=mockApi.mock.calls[1][1];expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(true);
  await waitFor(()=>{expect((button('创建客户') as HTMLButtonElement).disabled).toBe(false);expect(button('创建客户').classList.contains('ant-btn-loading')).toBe(false);});fireEvent.click(button('创建客户'));await waitFor(()=>expect(onCreated).toHaveBeenCalledTimes(1));expect(mockApi.mock.calls[2][1]).toEqual(original);
  await waitFor(()=>expect(onCreated).toHaveBeenCalled());expect(screen.queryByText('客户已创建 会话状态发生变化 欢迎语未发送')).toBeNull();
 });
 it('创建结果只在相同连接员工范围恢复，身份未就绪时禁止发送',async()=>{
  sessionStorage.setItem('business-customer-create-outbox-v1:other-scope',JSON.stringify({request_id:'other-key',username:'其他身份',scenario:'new',user_source:'weixin',repurchase_target_id:'T1',product_id:'P1'}));mockApi.mockResolvedValue(options);
  const view=ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={()=>{}}/>);await waitFor(()=>expect(mockApi).toHaveBeenCalled());expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).value).toBe('');expect(screen.queryByRole('status')).toBeNull();view.unmount();
  ui(<BusinessCustomerCreateModal open onClose={()=>{}} onCreated={()=>{}}/>);await waitFor(()=>expect(mockApi).toHaveBeenCalledTimes(2));expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(true);expect((button('创建客户') as HTMLButtonElement).disabled).toBe(true);expect(mockApi.mock.calls.filter(([path])=>path==='/business/demo-customers')).toHaveLength(0);
 });
 it('浏览器无法保存原请求时阻止POST并允许调整未提交资料',async()=>{
  mockApi.mockResolvedValue(options);ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={()=>{}}/>);await fill();vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw new Error('storage blocked');});fireEvent.click(button('创建客户'));await screen.findByText('无法保存创建请求，请允许浏览器存储后重试');expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(false);expect(mockApi).toHaveBeenCalledTimes(1);
 });
 it('明确未提交校验拒绝解锁编辑，并以新键提交修正正文',async()=>{
  let original:any;
  mockApi.mockResolvedValueOnce(options).mockImplementationOnce(async(_path,body)=>{original=body;throw Object.assign(new Error('目标商品已变化'),{status:400,code:'demo_create_validation',submission_stage:'not_submitted',request_id:(body as any).request_id});}).mockResolvedValueOnce({customer_id:'corrected',conversation_id:'conversation-corrected',welcome_status:'synced'});
  const onCreated=vi.fn();ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={onCreated}/>);await fill();fireEvent.click(button('创建客户'));
  await screen.findByText('目标商品已变化');await waitFor(()=>expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(false));
  expect(sessionStorage.length).toBe(0);fireEvent.change(screen.getByLabelText('客户昵称 *'),{target:{value:'修正客户'}});fireEvent.click(button('创建客户'));await waitFor(()=>expect(onCreated).toHaveBeenCalled());
  expect(mockApi.mock.calls[2][1]).toMatchObject({username:'修正客户'});expect((mockApi.mock.calls[2][1] as any).request_id).not.toBe(original.request_id);
 });
 it('创建后400仍冻结原正文，不把后处理失败视为未创建',async()=>{
  mockApi.mockResolvedValueOnce(options).mockRejectedValueOnce(Object.assign(new Error('目标绑定失败'),{status:400}));ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={()=>{}}/>);await fill();fireEvent.click(button('创建客户'));
  await screen.findByText('目标绑定失败');expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(true);expect(sessionStorage.length).toBe(1);
 });
 it('响应丢失后重挂载恢复原身份正文，原键核对只创建一份',async()=>{
  const records=new Map<string,unknown>();let attempts=0;
  mockApi.mockImplementation(async(path,body)=>{if(path==='/customer-create-options')return options;if(path.startsWith('/business/demo-customers/creation-status?'))return {status:'unknown',request_id:'original'};const key=(body as any).request_id;records.set(key,body);if(attempts++===0)throw new Error('响应丢失');return {customer_id:'recovered',conversation_id:'conversation-recovered',welcome_status:'synced'};});
  const first=ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={()=>{}}/>);await fill();fireEvent.click(button('创建客户'));await screen.findByText('响应丢失');const original=mockApi.mock.calls[1][1];first.unmount();
  const onCreated=vi.fn();ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={onCreated}/>);await waitFor(()=>expect(mockApi).toHaveBeenCalledTimes(4));await waitFor(()=>{expect((button('创建客户') as HTMLButtonElement).disabled).toBe(false);expect(button('创建客户').classList.contains('ant-btn-loading')).toBe(false);});expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).value).toBe('阳光');expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(true);
  fireEvent.click(button('创建客户'));await waitFor(()=>expect(onCreated).toHaveBeenCalled());expect(mockApi.mock.calls[4][1]).toEqual(original);expect(records.size).toBe(1);expect(sessionStorage.getItem('business-customer-create-outbox-v1:test-scope')).toBeNull();
 });
 it('未知结果后的重试校验拒绝仍保留原键，避免丢失前次提交',async()=>{
  mockApi.mockResolvedValueOnce(options).mockRejectedValueOnce(new Error('响应丢失')).mockImplementationOnce(async(_path,body)=>{throw Object.assign(new Error('选项已变化'),{code:'demo_create_validation',submission_stage:'not_submitted',request_id:(body as any).request_id});});ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={()=>{}}/>);await fill();fireEvent.click(button('创建客户'));await screen.findByText('响应丢失');const original=mockApi.mock.calls[1][1];
  await waitFor(()=>expect(button('创建客户').classList.contains('ant-btn-loading')).toBe(false));fireEvent.click(button('创建客户'));await screen.findByText('选项已变化');expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(true);expect(mockApi.mock.calls[2][1]).toEqual(original);expect(sessionStorage.length).toBe(1);
 });
 it('复购早于首购支付时阻止POST，改正后可继续创建',async()=>{
  mockApi.mockResolvedValueOnce(options).mockResolvedValueOnce({customer_id:'dates',conversation_id:'conversation-dates',welcome_status:'synced'});const onCreated=vi.fn();ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={onCreated}/>);await fill();await choose('进线场景','历史复购');fireEvent.click(button('添加复购订单'));
  for(const [label,value] of [['首购支付时间','2025-01-08 12:00:00'],['首购收货时间','2025-01-09 12:00:00'],['复购 1 支付时间','2025-01-07 12:00:00'],['复购 1 收货时间','2025-01-09 12:00:00']]){const input=screen.getByLabelText(label);fireEvent.change(input,{target:{value}});fireEvent.keyDown(input,{key:'Enter',code:'Enter'});}
  fireEvent.click(button('创建客户'));await screen.findByText('复购支付时间不能早于首购支付时间');expect(mockApi).toHaveBeenCalledTimes(1);
  const input=screen.getByLabelText('复购 1 支付时间');fireEvent.change(input,{target:{value:'2025-01-08 13:00:00'}});fireEvent.keyDown(input,{key:'Enter',code:'Enter'});fireEvent.click(button('创建客户'));await waitFor(()=>expect(onCreated).toHaveBeenCalled());
 });
 it('创建回执缺少固定会话时保留原请求而不宣布成功',async()=>{
  mockApi.mockResolvedValueOnce(options).mockResolvedValueOnce({customer_id:'bad-receipt',welcome_status:'synced'});
  const onCreated=vi.fn();ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={onCreated}/>);await fill();fireEvent.click(button('创建客户'));
  await screen.findByText('创建回执缺少客户或固定会话身份，请核对原请求');expect(onCreated).not.toHaveBeenCalled();
  expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).disabled).toBe(true);expect(sessionStorage.length).toBe(1);
 });
 it('无选项时阻止创建，并通过错误通知暴露失败原因',async()=>{
  mockApi.mockRejectedValue(new Error('目标读取失败'));ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={()=>{}}/>);
  await screen.findByText('选项读取失败：目标读取失败');expect((button('创建客户') as HTMLButtonElement).disabled).toBe(true);
 });
 it('历史缺少日期不发送创建请求',async()=>{
  mockApi.mockResolvedValue(options);ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={()=>{}}/>);await fill();
  await choose('进线场景','历史复购');fireEvent.click(button('创建客户'));await screen.findByText('请填写首购支付时间和收货时间');
  expect(mockApi).toHaveBeenCalledTimes(1);
 });
 it.each([
  ['2099-01-01 00:00:00','2099-01-02 00:00:00','订单时间不能晚于当前时间'],
  ['2025-01-02 00:00:00','2025-01-01 00:00:00','收货时间不能早于支付时间'],
 ])('历史订单支付%s、签收%s必须通过日期校验',async(paid,signed,error)=>{
  mockApi.mockResolvedValue(options);ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={()=>{}}/>);await fill();await choose('进线场景','历史复购');
  for(const [label,value] of [['首购支付时间',paid],['首购收货时间',signed]]){
   const input=screen.getByLabelText(label);fireEvent.change(input,{target:{value}});fireEvent.keyDown(input,{key:'Enter',code:'Enter'});
  }
  fireEvent.click(button('创建客户'));await screen.findByText(error);expect(mockApi).toHaveBeenCalledTimes(1);
 });
 it('历史目标商品提交原始ISO支付及收货时间',async()=>{
  mockApi.mockResolvedValueOnce(options).mockResolvedValueOnce({customer_id:'history',conversation_id:'conversation-history',welcome_status:'synced'});const onCreated=vi.fn();ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={()=>{}} onCreated={onCreated}/>);await fill();await choose('进线场景','周期外老客');
  for(const [label,value] of [['首购支付时间','2025-01-01 12:00:00'],['首购收货时间','2025-01-03 12:00:00']]){
   const input=screen.getByLabelText(label);fireEvent.change(input,{target:{value}});fireEvent.keyDown(input,{key:'Enter',code:'Enter'});
  }
  await waitFor(()=>{expect((button('创建客户') as HTMLButtonElement).disabled).toBe(false);expect(button('创建客户').classList.contains('ant-btn-loading')).toBe(false);});fireEvent.click(button('创建客户'));await waitFor(()=>expect(onCreated).toHaveBeenCalledTimes(1));expect(mockApi).toHaveBeenLastCalledWith('/business/demo-customers',expect.objectContaining({scenario:'outside_cycle',target_product:expect.objectContaining({repurchase_target_id:'T1',product_id:'P1',first_paid_at:expect.stringMatching(/2025-01-01T/),first_received_at:expect.stringMatching(/2025-01-03T/)}),repurchase_orders:[]}),20000);
 });
 it('取消时重置字段，目标详情保持隐藏',async()=>{
  mockApi.mockResolvedValue({...options,targets:[{...options.targets[0],diseases:[],diseases_status:'unavailable'}]});
  const onClose=vi.fn();const view=ui(<BusinessCustomerCreateModal storageScope="test-scope" open onClose={onClose} onCreated={()=>{}}/>);await fill();expect(screen.queryByText('关联疾病数据暂未提供')).toBeNull();
  fireEvent.click(button('取消'));expect(onClose).toHaveBeenCalled();expect((screen.getByLabelText('客户昵称 *') as HTMLInputElement).value).toBe('');view.unmount();
 });
 it('创建确认后直接打开客户对话，不预留等待页或显示成功提示',async()=>{
  mockApi.mockResolvedValueOnce(options).mockResolvedValueOnce({customer_id:'C/3',conversation_id:'conversation-C/3',welcome_status:'synced'});
  const focus=vi.fn();const newTab={opener:{},focus};const open=vi.spyOn(window,'open').mockReturnValue(newTab as any);
  ui(<BusinessCustomerCreateModal storageScope="test-scope" open openChatInNewTab onClose={()=>{throw new Error('parent')}} onCreated={()=>{throw new Error('parent')}}/>);await fill();fireEvent.click(button('创建客户'));
  await waitFor(()=>expect(open).toHaveBeenCalledWith(expect.stringContaining('#/chat?customer_id=C%2F3'),'_blank'));
  expect(newTab.opener).toBeNull();expect(focus).toHaveBeenCalled();
  expect(screen.queryByText('客户已创建，请刷新列表查看')).toBeNull();
 });
 it('弹窗被浏览器拦截时直接进入当前窗口的客户聊天',async()=>{
  mockApi.mockResolvedValueOnce(options).mockResolvedValueOnce({customer_id:'C4',conversation_id:'conversation-C4',welcome_status:'synced'});vi.spyOn(window,'open').mockReturnValue(null);
  ui(<BusinessCustomerCreateModal storageScope="test-scope" open openChatInNewTab onClose={()=>{}} onCreated={()=>{}}/>);await fill();fireEvent.click(button('创建客户'));
  await waitFor(()=>expect(location.hash).toContain('customer_id=C4'));
  expect(screen.queryByRole('link',{name:'打开客户聊天页'})).toBeNull();
 });
});

describe('历史订单字段',()=>{
 function History({initial=emptyHistory()}:{initial?:HistoryInput}){const [value,setValue]=useState(initial);return <><CustomerHistoryFields value={value} onChange={setValue}/><output aria-label="订单值">{JSON.stringify(value)}</output></>;}
 it('新增复购订单、改变有效状态、删除订单',async()=>{
  ui(<History/>);expect((screen.getByLabelText('订单 1 状态') as HTMLInputElement).disabled).toBe(true);fireEvent.click(button('添加复购订单'));
  expect(screen.getByLabelText('复购 1 支付时间')).toBeTruthy();await choose('订单 2 状态','已退款／失效');expect(screen.getByLabelText('订单值').textContent).toContain('refunded');
  fireEvent.click(button('删除'));expect(screen.queryByLabelText('复购 1 支付时间')).toBeNull();
 });
 it('回显 ISO 时间，清空后移除日期字段',async()=>{
  ui(<History initial={{historical_orders:[{status:'paid',paid_at:'2025-01-02T03:04:05Z',signed_at:'2025-01-03T03:04:05Z'}]}}/>);
  expect((screen.getByLabelText('首购支付时间') as HTMLInputElement).value).toContain('2025-01-02');
  const clear=document.querySelector('.ant-picker-clear')!;fireEvent.mouseDown(clear);fireEvent.click(clear);
  await waitFor(()=>expect(screen.getByLabelText('订单值').textContent).not.toContain('paid_at'));
 });
 it('101笔订单达到新增上限',()=>{ui(<History initial={{historical_orders:Array.from({length:101},()=>({status:'paid'}))}}/>);expect((screen.getByText('添加复购订单').closest('button') as HTMLButtonElement).disabled).toBe(true);},60_000);
});

describe('业务知识和个人话术',()=>{
 const script={knowledge_id:'k1',version_no:7,title:'确认需求',content:'请确认您需要的规格'};
 const personal='/business/knowledge?type=1&visibility=PERSONAL';
 it('按业务类别筛选话术，展示文件链接并将正文填入输入框',async()=>{
  mockApi.mockResolvedValue({items:[{...script,visibility:'ENTERPRISE',script_type_name:' 开场 ',stage_code:'LV1',file_url:'https://docs.example.com/a'},{knowledge_id:'k2',title:'查库存',content:'核对库存',visibility:'ENTERPRISE',script_type_name:null},{knowledge_id:'private',title:'私有',content:'不在企业类',visibility:'PERSONAL'}],total:3});
  const onUse=vi.fn();ui(<BusinessKnowledgeDrawer type={1} onUse={onUse} fallback={<p>示例</p>}/>);await screen.findByText('确认需求');
  expect(screen.queryByText('查库存')).toBeNull();fireEvent.click(button('填入消息框'));expect(onUse).toHaveBeenCalledWith(script.content);
  expect(screen.getByRole('link',{name:'查看资料文件'}).getAttribute('href')).toBe('https://docs.example.com/a');
  fireEvent.click(button('未分类'));expect(screen.getByText('查库存')).toBeTruthy();expect(screen.queryByText('确认需求')).toBeNull();
 });
 it('空列表显示回退资料；个人话术类别读取独立业务列表',async()=>{
  mockApi.mockResolvedValue({items:[],total:0});ui(<BusinessKnowledgeDrawer type={1} fallback={<p>本地占位</p>}/>);
  await screen.findByText('暂无话术建议');expect(screen.getByText('以下展示本地示例。')).toBeTruthy();fireEvent.click(button('个人话术'));await screen.findByText('暂无个人话术');
  expect(mockApi).toHaveBeenLastCalledWith(personal);
 });
 it('产品资料展示全部记录，无填入按钮；失败显示指定回退',async()=>{
  mockApi.mockResolvedValueOnce({items:[{knowledge_id:'r',title:'商品资料',content:'产品说明',visibility:'ENTERPRISE'}]}).mockRejectedValueOnce(new Error('资料不可用'));
  const first=ui(<BusinessKnowledgeDrawer type={2} fallback={<p>空资料</p>} fallbackMode="empty"/>);await screen.findByText('产品说明');expect(screen.queryByRole('button',{name:'填入消息框'})).toBeNull();first.unmount();
  ui(<BusinessKnowledgeDrawer type={2} fallback={<p>空资料</p>} fallbackMode="empty"/>);await screen.findByText('业务资料读取失败：资料不可用');expect(screen.getByText('空资料')).toBeTruthy();
 });
 it('新增保存到业务库、重读列表、使用和删除回执',async()=>{
  const added={...script,knowledge_id:'new',title:'新增标题',content:'新增正文'};
  mockApi.mockImplementation(async(path,body,_timeout,method)=>{if(path===personal)return {items:body?[]:records,total:records.length};if(method==='DELETE'){records=[];return {knowledge_id:'new',deleted:true};}records=[added];return {item:added};});
  let records:any[]=[];const onUse=vi.fn();ui(<PersonalScripts onUse={onUse}/>);await screen.findByText('暂无个人话术');fireEvent.click(button('新增话术'));
  expect((button('保存') as HTMLButtonElement).disabled).toBe(true);fireEvent.change(screen.getByLabelText('话术标题'),{target:{value:' 新增标题 '}});fireEvent.change(screen.getByLabelText('话术正文'),{target:{value:' 新增正文 '}});fireEvent.click(button('保存'));
  await screen.findByText('新增标题',{selector:'.ant-card-head-title'});expect(mockApi).toHaveBeenCalledWith('/business/knowledge',{title:'新增标题',content:'新增正文'});fireEvent.click(button('填入消息框'));expect(onUse).toHaveBeenCalledWith('新增正文');
  fireEvent.click(button('删除话术：新增标题'));fireEvent.click(await screen.findByRole('button',{name:/^删\s*除$/}));await screen.findByText('暂无个人话术');
  expect(mockApi).toHaveBeenCalledWith('/business/knowledge/new?version_no=7',undefined,20000,'DELETE');
 });
 it('保存失败保留编辑内容，关闭允许取消',async()=>{
  mockApi.mockResolvedValueOnce({items:[],total:0}).mockRejectedValueOnce(new Error('保存冲突'));ui(<PersonalScripts/>);await screen.findByText('暂无个人话术');fireEvent.click(button('新增话术'));
  fireEvent.change(screen.getByLabelText('话术标题'),{target:{value:'需要保留'}});fireEvent.change(screen.getByLabelText('话术正文'),{target:{value:'正文'}});fireEvent.click(button('保存'));await screen.findByText('保存冲突');expect(screen.getByDisplayValue('需要保留')).toBeTruthy();fireEvent.click(button('取消'));await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
 });
 it('业务接受新增但读不到列表时保留记录并说明回读缺失',async()=>{
  mockApi.mockResolvedValueOnce({items:[]}).mockResolvedValueOnce({item:script}).mockResolvedValueOnce({items:[]});ui(<PersonalScripts/>);await screen.findByText('暂无个人话术');fireEvent.click(button('新增话术'));fireEvent.change(screen.getByLabelText('话术标题'),{target:{value:script.title}});fireEvent.change(screen.getByLabelText('话术正文'),{target:{value:script.content}});fireEvent.click(button('保存'));
  await screen.findByText(script.title,{selector:'.ant-card-head-title'});await screen.findByText('业务库已接受新增话术，但列表暂未返回该记录。请稍后重新打开。');
 });
 it('迁移旧本机话术到业务库后删除本机副本',async()=>{
  localStorage.setItem('ai-sales-personal-scripts-v1',JSON.stringify([{id:'legacy',title:script.title,content:script.content},{id:3,title:'坏数据'}]));mockApi.mockResolvedValueOnce({items:[]}).mockResolvedValueOnce({item:script}).mockRejectedValueOnce(new Error('列表超时'));
  ui(<PersonalScripts onUse={()=>{}}/>);await waitFor(()=>expect((button('保存到业务库') as HTMLButtonElement).disabled).toBe(false));fireEvent.click(button('保存到业务库'));await waitFor(()=>expect(localStorage.getItem('ai-sales-personal-scripts-v1')).toBe('[]'));
  await screen.findByText('话术已保存到业务库，但列表暂时无法刷新。请稍后重新打开。');expect(screen.queryByRole('button',{name:'保存到业务库'})).toBeNull();
 });
 it('删除未确认时回读存在的记录并展示删除失败',async()=>{
  mockApi.mockResolvedValueOnce({items:[script]}).mockResolvedValueOnce({knowledge_id:'wrong',deleted:false}).mockResolvedValueOnce({items:[script]});ui(<PersonalScripts/>);await screen.findByText(script.title);fireEvent.click(button('删除话术：确认需求'));fireEvent.click(await screen.findByRole('button',{name:/^删\s*除$/}));await screen.findByText('业务库未确认删除结果');expect(screen.getByText(script.title)).toBeTruthy();
 });
 it('删除请求失败但回读已移除视为已删除',async()=>{
  mockApi.mockResolvedValueOnce({items:[script]}).mockRejectedValueOnce(new Error('超时')).mockResolvedValueOnce({items:[]});ui(<PersonalScripts/>);await screen.findByText(script.title);fireEvent.click(button('删除话术：确认需求'));fireEvent.click(await screen.findByRole('button',{name:/^删\s*除$/}));await screen.findByText('这条话术已从业务库移除。');expect(screen.queryByText(script.title)).toBeNull();
 });
 it('无效本地 JSON 不影响业务读取失败提示',async()=>{
  localStorage.setItem('ai-sales-personal-scripts-v1','{bad');mockApi.mockRejectedValue(new Error('读取失败'));ui(<PersonalScripts/>);await screen.findByText('读取失败');expect(screen.queryByText('暂无个人话术')).toBeNull();
 });
});

describe('销售辅助演示模块',()=>{
 const context={name:'小王',product:'商品',stage:'LV2',intent:'咨询',action:'核对规格',concerns:'经济顾虑'};
 it('快捷问题、文字输入、发送、Enter与Escape均调用真实交互回调',()=>{
  const onSend=vi.fn(),onClose=vi.fn(),onDraft=vi.fn();const view=ui(<SalesAssistant context={context} draft="" onDraft={onDraft} history={[]} onSend={onSend} onClose={onClose}/>);
  expect((button('发送给 AI 助手') as HTMLButtonElement).disabled).toBe(true);fireEvent.click(button(/客户有哪些顾虑/));expect(onSend).toHaveBeenLastCalledWith('客户有哪些顾虑，应该怎么回应？');
  fireEvent.change(screen.getByLabelText('向 AI 助手提问'),{target:{value:'价格'}});expect(onDraft).toHaveBeenCalledWith('价格');fireEvent.keyDown(screen.getByLabelText('向 AI 助手提问'),{key:'Enter'});expect(onSend).toHaveBeenLastCalledWith();
  fireEvent.keyDown(screen.getByRole('dialog'),{key:'Escape'});fireEvent.click(button('关闭 AI 助手'));expect(onClose).toHaveBeenCalledTimes(2);
  view.rerender(<AntApp><SalesAssistant context={context} draft="价格" onDraft={onDraft} history={[{question:'价格',answer:answerAI('价格',context)}]} onSend={onSend} onClose={onClose}/></AntApp>);expect(screen.getByRole('log').textContent).toContain('价格需要销售顾问核对业务系统');fireEvent.click(button('发送给 AI 助手'));expect(onSend).toHaveBeenCalledTimes(3);
 });
 it('本地助手只复述各分支上下文',()=>{expect(answerAI('优惠',context)).toContain('本页不提供价格数据');expect(answerAI('顾虑',context)).toContain('经济顾虑');expect(answerAI('你好',context)).toContain('小王处于LV2');});
 it('选择分类、搜索和使用模板，不匹配时显示空状态',()=>{
  const onCategory=vi.fn(),onQuery=vi.fn(),onUse=vi.fn();const view=ui(<ScriptLibrary scripts={buildScripts()} category="促成复购" query="" onCategory={onCategory} onQuery={onQuery} onUse={onUse}/>);
  expect(screen.getByText('确认补货需求')).toBeTruthy();fireEvent.click(within(screen.getByText('确认补货需求').closest('.ant-card') as HTMLElement).getByRole('button',{name:/使用/}));expect(onUse).toHaveBeenCalledWith(expect.stringContaining('补货计划'));fireEvent.click(button('异议处理'));expect(onCategory).toHaveBeenCalledWith('异议处理');fireEvent.change(screen.getByLabelText('搜索话术'),{target:{value:'不存在'}});expect(onQuery).toHaveBeenCalledWith('不存在');
  view.rerender(<AntApp><ScriptLibrary scripts={buildScripts()} category="促成复购" query="不存在" onCategory={onCategory} onQuery={onQuery} onUse={onUse}/></AntApp>);expect(screen.getByText('没有匹配的话术')).toBeTruthy();
 });
 it('产品示例说明业务资料与购买配送来源',()=>{ui(<ProductResources/>);expect(screen.getByText('商品资料查询示例')).toBeTruthy();expect(screen.getByText('购买与配送说明')).toBeTruthy();});
});

describe('业务指标、顾虑与积分明细',()=>{
 it('购买意向展示有效分数、逐项证据和更新时间，可关闭详情',async()=>{
  ui(<PurchaseIntent metric={{score:80,label:'明确购买',status:'ready',reason:'客户说明需求',components:[{key:'purchase',label:'购买表达',points:60,evidence:'我要买',occurred_at:'2025-01-01T01:00:00Z'},{key:'concern',label:'顾虑扣分',points:-10,evidence:''}],updated_at:'2025-01-01T02:00:00Z',rules_version:'v1'}}/>);
  fireEvent.click(button('购买意向度 80%，查看评分详情'));expect(screen.getByText('客户说明需求')).toBeTruthy();expect(screen.getByText('+60 分')).toBeTruthy();expect(screen.getByText('-10 分')).toBeTruthy();expect(screen.getByText('暂无有效证据')).toBeTruthy();fireEvent.click(button('关闭'));await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
 });
 it('购买意向空值为0，已核实成交显示100，超范围分数限幅',()=>{
  const view=ui(<PurchaseIntent/>);fireEvent.click(button('购买意向度 0%，查看评分详情'));expect(screen.getByText(/尚无有效购买相关证据/)).toBeTruthy();
  view.rerender(<AntApp><PurchaseIntent metric={{score:null,status:'paid',components:[]} as any}/></AntApp>);expect(button('购买意向度 100%，查看评分详情')).toBeTruthy();view.rerender(<AntApp><PurchaseIntent metric={{score:150,components:[]} as any}/></AntApp>);expect(button('购买意向度 100%，查看评分详情')).toBeTruthy();
 });
 it('复购预测显示平滑公式、样本、周期特征和演示来源',async()=>{
  const metric={percent:75,status:'demo',label:'临近复购',window_days:7,cycle_days:30,reason:'历史相似样本',missing:['签收记录'],source_kind:'synthetic',context_note:'仅供核对',features:{purchase_count:2,days_since_purchase:28,cycle_position:'near_cycle'},sample_count:10,repurchase_count:8,baseline_count:50,baseline_rate:.5,smoothing_k:2,match_level:'商品',formula:'(8 + 2×0.5)/12',source:'业务样本',data_as_of:'2025-01-01',dataset_version:'ds1',rules_version:'rules1',updated_at:'2025-01-02'};
  ui(<RepurchaseMetric metric={metric as any} productName="商品一"/>);fireEvent.click(button(/预计复购率 75%/));expect(screen.getByText('演示数据估计')).toBeTruthy();expect(screen.getByText('签收记录')).toBeTruthy();expect(screen.getByText('临近到期')).toBeTruthy();expect(screen.getByText(/基准复购率：50%/)).toBeTruthy();expect(screen.getByText(/本次计算：/)).toBeTruthy();fireEvent.click(button('关闭'));await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
 });
 it('未选择客户的预测保持缺项与待配置占位',()=>{
  ui(<RepurchaseMetric hasCustomer={false} metric={{percent:null,features:{purchase_count:null,days_since_purchase:null,cycle_position:null},baseline_rate:null} as any}/>);fireEvent.click(button(/暂无有效估计/));expect(screen.getByText('待选择客户')).toBeTruthy();expect(screen.getByText('预测窗口待配置')).toBeTruthy();expect(screen.getByText('选择客户后查看复购预测。')).toBeTruthy();
 });
 it('顾虑弹窗保留客户原话、历史证据时间并过滤重复和无效分类',()=>{
  const concern={concern_id:'E01',taxonomy_version:'skin-concerns-v1',topic:'价格偏高',status:'open',evidence:'有点贵',message_id:'m2',updated_at:'2025-01-02',history:[{status:'open',evidence:'有点贵',message_id:'m2'},{status:'open',evidence:'预算有限',message_id:'m1',occurred_at:'2025-01-01'},{evidence:'',updated_at:'bad'}]};
  ui(<CustomerConcerns concerns={[concern,{...concern,concern_id:'invalid',topic:'错误顾虑'}]}/>);fireEvent.click(button('价格偏高'));expect(screen.getByText('经济风险')).toBeTruthy();expect(screen.getByText('有点贵')).toBeTruthy();fireEvent.click(screen.getByText('历史依据（1）'));expect(screen.getByText('预算有限')).toBeTruthy();expect(screen.queryByText('错误顾虑')).toBeNull();fireEvent.click(button('关闭'));
 });
 it('解决顾虑显示已解决状态，无归档顾虑为待了解',()=>{
  const view=ui(<CustomerConcerns concerns={[{concern_id:'C01',taxonomy_version:'skin-concerns-v1',topic:'了解产品',status:'resolved'}]}/>);fireEvent.click(button('当前顾虑均已解决'));expect(screen.getByText('暂无原话依据')).toBeTruthy();expect(screen.getByText('已解决')).toBeTruthy();view.unmount();ui(<CustomerConcerns concerns={null}/>);expect(button('待了解')).toBeTruthy();
 });
 it('积分详情显示正式分数、待提交轨迹与已提交规则净变化',()=>{
  const trace={score_before:20,score_after:35,raw_query:'我要了解',rules_version:'rules1',score_breakdown:[{rule:'购买表达',amount:10,floor:30,evidence:'明确意图',order_id:'order1'}],round:{time_delta:-1,negative:2},pending:['待核实'],quota_before:{x:1},quota_after:{x:2}};
  ui(<ScoreDetails detail={{customer:{name:'王'},display:{score:35,opportunity_id:'opp1'},pending:{result:{trace:{score_before:35,score_after:40},request_id:'pending'}},state:{evaluations:{one:{status:'committed',trace,request_id:'request1',display:{opportunity_id:'opp1'}},skip:{status:'generated'}}}} as any}/>);fireEvent.click(button('计分详情'));expect(screen.getByText('正式分数：35 / 100')).toBeTruthy();expect(screen.getByText('尚未生效')).toBeTruthy();fireEvent.click(screen.getByText(/第 1 次提交/));expect(screen.getByText('（净变化 +15）')).toBeTruthy();expect(screen.getByText('规则授予 +10 分')).toBeTruthy();expect(screen.getByText('阶段保底 30 分')).toBeTruthy();expect(screen.getByText('明确意图')).toBeTruthy();expect(screen.getByText('订单：order1')).toBeTruthy();
 });
 it('无客户不能打开积分详情，未建立机会展示空记录',()=>{
  const view=ui(<ScoreDetails/>);expect((button('计分详情') as HTMLButtonElement).disabled).toBe(true);view.rerender(<AntApp><ScoreDetails detail={{customer:{name:'新客'},display:{},state:{}} as any}/></AntApp>);fireEvent.click(button('计分详情'));expect(screen.getByText('正式分数：尚未建立购买机会')).toBeTruthy();expect(screen.getByText('暂无已提交的计算记录')).toBeTruthy();
 });
});

describe('风险和情绪人工接管',()=>{
 for(const [name,Component,lock,eventId,release,label] of [
  ['风险',RiskHandoff,'risk_lock','risk_event_id','risk_release','解除风险并恢复自动接待'],
  ['情绪',EmotionHandoff,'emotion_lock','emotion_event_id','emotion_release','结束情绪接管并恢复自动接待'],
 ] as const){
  it(`${name}接管展示原话、计分和发送状态，人工回复成功关闭对话框`,async()=>{
   const onOperate=vi.fn().mockResolvedValue(true);ui(<Component state={{[lock]:{active:true}}} events={[{[eventId]:'e1',assessment:{decision:'detected',categories:['anger','severe_harm'],urgency:'urgent',target:'service',evidence:[{quote:'客户原话',message_id:'m1'}]},score_before:60,score_after:40,send_status:'suppressed',created_at:'2025-01-01'}]} disabled={false} onOperate={onOperate}/>);
   expect(screen.getByText('客户原话')).toBeTruthy();expect(screen.getByText(/60 → 40 分/)).toBeTruthy();fireEvent.click(button('人工回复'));expect((button('发送回复') as HTMLButtonElement).disabled).toBe(true);
   fireEvent.change(screen.getByLabelText('人工回复内容'),{target:{value:' 已安排人工联系 '}});fireEvent.click(button('发送回复'));await waitFor(()=>expect(onOperate).toHaveBeenCalledWith('human_reply',{query:'已安排人工联系'}));await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  });
  it(`${name}释放要求处理说明，失败保留说明以便重试`,async()=>{
   const onOperate=vi.fn().mockResolvedValueOnce(false).mockResolvedValueOnce(true);ui(<Component state={{[lock]:{active:true}}} events={{a:{[eventId]:'e1',assessment:{status:'error',evidence:[{image_id:'img'}]},scoring_status:'pending_verification',send_status:'failed'}}} disabled={false} onOperate={onOperate}/>);
   expect(screen.getByText('识别异常，待人工核查')).toBeTruthy();expect(screen.getByText('图片证据')).toBeTruthy();fireEvent.click(button(label));fireEvent.change(screen.getByLabelText(`${name}处理说明`),{target:{value:' 核查完成 '}});fireEvent.click(button('提交处理说明'));
   await waitFor(()=>expect(onOperate).toHaveBeenCalledWith(release,{reason:'核查完成'}));expect(screen.getByRole('dialog')).toBeTruthy();fireEvent.click(button('提交处理说明'));await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  });
  it(`${name}无事件时隐藏，历史事件保留但不提供操作，disabled阻止接管操作`,()=>{
   const view=ui(<Component state={{}} events={null} disabled={false} onOperate={async()=>true}/>);expect(screen.queryByText(`${name}接管`)).toBeNull();view.rerender(<AntApp><Component state={{}} events={[{[eventId]:'e',assessment:{},scoring_status:'not_applicable',send_status:'not_required'}]} disabled={false} onOperate={async()=>true}/></AntApp>);expect(screen.getByText(/未计分/)).toBeTruthy();expect(screen.queryByRole('button',{name:'人工回复'})).toBeNull();
   view.rerender(<AntApp><Component state={{[lock]:{active:true}}} events={[]} disabled onOperate={async()=>true}/></AntApp>);expect((button('人工回复') as HTMLButtonElement).disabled).toBe(true);
  });
 }
});

describe('工作流运行观测',()=>{
 const job={id:'j1',customer_id:'C1',type:'message',status:'completed',phase:'done',request_id:'R1',context_ref:'ctx1',created_at:'2025-01-01',updated_at:'2025-01-02',batch_message_ids:['m1','m2'],payload:{username:'客户称呼',query:'客户问题',event_type:'customer_message',_vision_files:['不显示']},receipt:{send_status:'succeeded'},run_ids:[{workflow:'main',id:'main-run'},{workflow:'commit',id:'commit-run'}]};
 const detail={customer:{id:'C1',name:'客户'},jobs:[{...job,id:'sales',type:'sales_reply'},job],pending_response:[{id:'pending'}]} as unknown as Detail;
 const data={customer_id:'C1',runs:[{context_ref:'ctx1',request_id:'R1',status:'committed',response_decision:{action:'business_reply',intent:'咨询',understood_meaning:'需要产品资料',reason:'明确需求'},input:{query:'客户问题'},analysis:{intent:'咨询'},profile_before:{preferred_name:null},profile_candidate:{preferred_name:'候选'},profile_after:{preferred_name:'小王'},score:30,stage:'LV2',reply:'已经核对',receipt:{saved:true}}],pending_response:[{id:'pending'}],pagination:{has_more:true,total_runs:3,limit:20}} as DebugData;
 it('折叠时不读取debug，展开后回读提交、档案变化与日志',async()=>{
  mockApi.mockResolvedValue(data);ui(<RunObservability detail={detail} config={{main_app_id:'main-app',commit_app_id:'commit-app'} as any}/>);expect(mockApi).not.toHaveBeenCalled();fireEvent.click(screen.getByText('业务记录与运行详情'));
  await screen.findByText('本次提交后的档案已回读');expect(mockApi).toHaveBeenCalledWith('/customers/C1/debug?limit=20');expect(screen.getByText('需要产品资料')).toBeTruthy();expect(screen.getAllByText('客户称呼',{selector:'strong'}).length).toBeGreaterThan(0);expect(screen.getByText('合并消息 2 条')).toBeTruthy();expect(screen.getByText('已经核对')).toBeTruthy();expect(screen.getByRole('link',{name:'接待流程日志'}).getAttribute('href')).toContain('main-app/logs');expect(screen.getByRole('link',{name:'提交流程日志'}).getAttribute('href')).toContain('commit-app/logs');
  fireEvent.click(screen.getByText('工作台业务输入 payload_json'));expect(screen.getByText(/"username": "客户称呼"/).textContent).not.toContain('_vision_files');fireEvent.click(button(/加载更早的工作流记录/));await waitFor(()=>expect(mockApi).toHaveBeenCalledWith('/customers/C1/debug?limit=70'));
 });
 it('候选档案未提交时显示候选标识；选择特定请求切换详情',async()=>{
  mockApi.mockResolvedValue({...data,runs:[{...data.runs[0],profile_before:{},profile_after:null,profile_candidate:{age:30}}],pagination:{has_more:false}});ui(<RunObservability detail={{...detail,jobs:[job,{...job,id:'j2',request_id:'R2',context_ref:'ctx2',type:'timer',status:'failed',error:'执行失败',payload:{event_type:'timer'},reply:'无模型回复',receipt:{send_status:'failed'}}]} as any}/>);
  fireEvent.click(screen.getByText('业务记录与运行详情'));await screen.findByText('执行失败');fireEvent.mouseDown(screen.getByLabelText('选择调试请求'));fireEvent.click(await screen.findByText(/客户消息 · 已完成/,{selector:'.ant-select-item-option-content'}));
  await screen.findByText('下列候选变化需以提交结果为准');expect(screen.getByText('年龄')).toBeTruthy();
 });
 it('没有客户或没有请求时显示引导，读取失败保留错误提示',async()=>{
  const view=ui(<RunObservability/>);expect(screen.getByText('请选择客户')).toBeTruthy();view.unmount();mockApi.mockRejectedValue(new Error('运行记录不可用'));ui(<RunObservability detail={{...detail,jobs:[]} as any}/>);fireEvent.click(screen.getByText('业务记录与运行详情'));await screen.findByText('运行记录不可用');expect(screen.getByText('发送消息或创建客户后，运行记录会显示在这里。')).toBeTruthy();
 });
});

describe('来源提示、目标商品及候选回复',()=>{
 const report:ChatflowPreviewReport={customer_id:'C1',business_conversation_id:'S1',request_id:'R1',analysis_revision:1,through_seq:1,dynamics:{analysis_status:'PREVIEW'}};
 it('提示默认关闭，开关持久化，字段弹层显示来源类型、原值与规则',async()=>{
  ui(<><HoverHintsToggle/><FieldOrigin path="customer.name" value={undefined} className="custom">客户名</FieldOrigin></>);expect(screen.getByText('客户名').getAttribute('tabindex')).toBeNull();fireEvent.click(button('开启全页悬浮提示'));expect(localStorage.getItem('ai-sales-hover-hints')).toBe('on');expect(screen.getByText('客户名').getAttribute('tabindex')).toBe('0');fireEvent.mouseEnter(screen.getByText('客户名'));
  await screen.findByText('来源字段名');expect(screen.getByText('undefined（字段未返回）')).toBeTruthy();expect(screen.getByText('字段类型').parentElement?.textContent).toContain('undefined');fireEvent.click(button('关闭全页悬浮提示'));expect(localStorage.getItem('ai-sales-hover-hints')).toBe('off');
 });
 it.each([[null,'null'],[[1,2],'array'],[{name:'王'},'object'],[false,'boolean']])('来源提示保留 %j 的类型与原值',async(value,type)=>{
  localStorage.setItem('ai-sales-hover-hints','on');ui(<FieldOrigin path="unmapped" value={value}>显示值</FieldOrigin>);fireEvent.focus(screen.getByText('显示值'));await screen.findByText('来源字段名');expect(screen.getByText('字段类型').parentElement?.textContent).toContain(type);expect(screen.getByText('直接展示来源字段；缺少值时使用页面占位提示。')).toBeTruthy();
 });
 it('提示存储不可用时开关仍可使用',()=>{
  vi.spyOn(Storage.prototype,'getItem').mockImplementation(()=>{throw new Error('disabled');});vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw new Error('disabled');});ui(<HoverHintsToggle/>);fireEvent.click(button('开启全页悬浮提示'));expect(button('关闭全页悬浮提示').getAttribute('aria-pressed')).toBe('true');
 });
 it('目标商品点击保留选中状态，空列表显示指定占位',()=>{
  const rows=[{key:'p1',name:'商品一',spec:'盒',usage:'已用3天'},{key:'p2',name:'商品二',spec:'瓶',usage:'未使用'}];const onOpen=vi.fn();const view=ui(<TargetProducts products={rows as any} onOpen={onOpen} selectedKey="p1"/>);fireEvent.click(button(/商品二/));expect(onOpen).toHaveBeenCalledWith(rows[1]);expect(button(/商品一/).getAttribute('aria-pressed')).toBe('true');view.rerender(<TargetProducts products={[]} onOpen={onOpen} emptyText="暂未配置"/>);expect(screen.getByText('暂未配置')).toBeTruthy();
 });
 it('多个目标可按卡片宽度滚动，到末尾禁用滑动按钮',()=>{
  const scrollBy=vi.fn();Object.defineProperty(HTMLElement.prototype,'scrollBy',{configurable:true,value:scrollBy});const rows=Array.from({length:3},(_,i)=>({key:String(i),name:`商品${i}`,spec:'盒',usage:''}));ui(<TargetProducts products={rows as any} onOpen={()=>{}}/>);const list=screen.getByLabelText('复购目标商品列表');Object.defineProperty(list,'scrollWidth',{configurable:true,value:900});Object.defineProperty(list,'clientWidth',{configurable:true,value:300});fireEvent.scroll(list);fireEvent.click(button('左滑目标商品列表'));expect(scrollBy).toHaveBeenCalledWith({left:8,behavior:'smooth'});list.scrollLeft=600;fireEvent.scroll(list);expect((button('左滑目标商品列表') as HTMLButtonElement).disabled).toBe(true);
 });
 it('PREVIEW保留意图评级、状态待确认、疾病来源和原话，READY回执仅在确认后显示保存',async()=>{
  const complete={...report,response_allowed:false,customer_profile:{disease_details:[null,{name:'湿疹',sources:['target','conversation','manual','business','unknown'],evidence:['客户原话']} ]},dynamics:{analysis_status:'PREVIEW',intent:'购买咨询',intent_rating:'high',intent_evidence:'想了解',sales_action_evidence:'需要资料',ai_action_suggestion:'介绍资料',purchase_intent_score:0,current_round_score:0,current_stage:'LV1',next_stage:'LV2',concern:{description:'经济顾虑',evidence:'预算有限'},customer_states:['新客'],customer_state_status:'PENDING_BUSINESS_RULES',sales_sop:{scene:'问诊',missing_fields:[],consultation_facts:{age:30},consultation_complete:true,package_presented:false},product_scores:[{name:'药品一',score:0}]}};
  const view=ui(<ChatflowCandidate report={complete}/>);expect(screen.getByText('预览 · 未保存')).toBeTruthy();expect(screen.getByText('高')).toBeTruthy();expect(screen.getByText('0%')).toBeTruthy();expect(screen.getByText('待业务规则确认')).toBeTruthy();expect(screen.getByText('无待补充字段')).toBeTruthy();expect(screen.getByText('目标药品关联')).toBeTruthy();expect(screen.getByText('AI 对话提取')).toBeTruthy();expect(screen.getByText('人工添加')).toBeTruthy();expect(screen.getByText('原业务来源')).toBeTruthy();expect(screen.getByText('来源待核查')).toBeTruthy();
  fireEvent.click(screen.getByText('分析依据'));expect(screen.getByText('顾虑：预算有限')).toBeTruthy();expect(screen.getByText(/暂停自动发送，请人工核对候选内容/)).toBeTruthy();view.rerender(<ChatflowCandidate report={{...complete,business_writeback:'confirmed',response_allowed:true,dynamics:{...complete.dynamics,analysis_status:'READY'}}}/>);expect(screen.getByText('业务已保存')).toBeTruthy();expect(screen.getByText('允许生成回复候选')).toBeTruthy();
 });
 it('空候选保持缺项和权限待核查提示',()=>{ui(<ChatflowCandidate report={report}/>);expect(screen.getByText('未知')).toBeTruthy();expect(screen.getByText('暂无可展示的候选话术。')).toBeTruthy();expect(screen.getByText('回复权限待核查')).toBeTruthy();expect(screen.getByText('问诊资料齐全：待补充')).toBeTruthy();});
 it('已发送话术显示真实送达和同步状态，不再标成未发送',()=>{
  const view=ui(<ChatflowCandidateReply report={report} deliveryStatus="synced"/>);
  expect(screen.getByLabelText('本轮话术（已发送 · 业务已同步）')).toBeTruthy();
  expect(screen.queryByText('未发送',{exact:true})).toBeNull();
  view.rerender(<ChatflowCandidateReply report={report} deliveryStatus="visible"/>);
  expect(screen.getByLabelText('本轮话术（已送达 · 业务待同步）')).toBeTruthy();
  view.rerender(<ChatflowCandidateReply report={report} deliveryStatus="partial"/>);
  expect(screen.getByText('部分已发送')).toBeTruthy();
 });
 it('候选按delivery delay顺序呈现，换请求取消旧延迟资料',async()=>{
  vi.useFakeTimers();const parts=[{part_id:'chat',type:'chat' as const,text:'第一条',delay_before_ms:100},{part_id:'content',type:'content' as const,title:'整块资料',body:'正文一\n\n正文二',delay_before_ms:200}];const view=ui(<ChatflowCandidateReply report={{...report,delivery_plan:parts}}/>);expect(screen.queryByText('第一条')).toBeNull();await act(async()=>vi.advanceTimersByTime(100));expect(screen.getByText('第一条')).toBeTruthy();expect(screen.queryByText('整块资料')).toBeNull();
  view.rerender(<ChatflowCandidateReply report={{...report,customer_id:'C2',request_id:'R2',delivery_plan:[{part_id:'new',type:'chat',text:'新客户回复'}]}}/>);await act(async()=>vi.advanceTimersByTime(500));expect(screen.getByText('新客户回复')).toBeTruthy();expect(screen.queryByText('第一条')).toBeNull();expect(screen.queryByText('整块资料')).toBeNull();
 });
 it('content正文整块保留，合法HTTP链接均可点击，购买码正文保留',()=>{
  ui(<DeliveredMessageContent content="旧归档" part={{part_id:'content',type:'content',title:'药品资料',body:'正文一\n\n正文二\nhttps://docs.example.com/a\nhttps://unknown.example.com/b\n#小程序://标邦云/code'}} approvedUrls={['https://docs.example.com/a']}/>);expect(screen.queryByText('药品资料')).toBeNull();expect(screen.getAllByRole('link').map(link=>link.getAttribute('href'))).toEqual(['https://docs.example.com/a','https://unknown.example.com/b']);expect(document.querySelector('.delivery-content-block')?.textContent).toContain('正文一\n\n正文二');expect(document.querySelector('.delivery-content-block')?.textContent).toContain('#小程序://标邦云/code');expect(screen.queryByText('旧归档')).toBeNull();expect(screen.queryByText('复制购买入口')).toBeNull();
 });
 it('打字状态使用说话人标签并展示默认客户与员工头像',()=>{ui(<><ConversationDraftBubble speaker="人工"/><CustomerAvatar/><StaffAvatar size={42}/></>);expect(screen.getByRole('status',{name:'人工正在输入'})).toBeTruthy();expect(screen.getByAltText('销售头像').getAttribute('src')).toBe(asset('avatars/sales.png'));});
});

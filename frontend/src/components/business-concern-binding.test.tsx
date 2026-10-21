import {beforeEach,afterEach,it,expect,vi} from 'vitest';
import {render,screen,fireEvent,act} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import {api} from '../api';
import BusinessPreview from './BusinessPreview';
import {HoverHintsProvider} from './HoverHints';
import {TestEventSource} from '../test-support/setup';
import {ANALYSIS_FALLBACK_TEXT} from './UpdatingText';

vi.mock('../api',async original=>({...await original<object>(),api:vi.fn()}));
vi.mock('./BusinessCustomerCreateModal',()=>({default:()=>null}));
const request=vi.mocked(api),identity={user_id:'4',enterprise_id:'2',connection_id:'concern-isolated'};
const concern={type:'安全',description:'担心服药出现不良反应',evidence:'这个药吃了会不会有不良反应的'};
type State={revision:number;latestSeq:number;latestKey:string;profileId:string;profileVersion:number;targetVersion:number;
 concern:typeof concern|null;concernCurrent:boolean;strictCurrent:boolean;savedAvailable:boolean;bindingLocation:'dynamics'|'panel'|'absent'};
let states:Record<string,State>;
const initial=(id:string):State=>({revision:8,latestSeq:14,latestKey:`customer-${id}-14`,profileId:`p${id}`,
 profileVersion:1,targetVersion:1,concern,concernCurrent:true,strictCurrent:false,savedAvailable:true,bindingLocation:'dynamics'});
const binding=(id:string,state:State)=>({status:'current',request_id:`saved-${id}`,profile_id:`p${id}`,
 conversation_id:`c${id}`,through_message_key:`customer-${id}-14`,through_message_seq:14,analysis_revision:state.revision});
function snapshot(id:string){
 const state=states[id],saved=binding(id,state),current=state.concernCurrent?saved:null;
 const target={repurchase_target_id:`t${id}`,name:'复购目标',version_no:state.targetVersion,core_product_id:'drug',cycle_product_id:'drug',
  products:[{product_id:'drug',name:'商品',specification:'25ml/瓶'}]};
 return {identity,messages:{customer_id:id,conversation_id:`c${id}`,reception_mode:'ai',control_version:5,business_control_version:5,
  last_message_seq:Math.max(15,state.latestSeq),latest_customer_message:{through_message_key:state.latestKey,through_message_seq:state.latestSeq},
  items:[{seq:14,message_id:`customer-${id}-14`,message_key:`customer-${id}-14`,role:'customer',content:concern.evidence,message_type:1},
   {seq:15,message_id:`ai-${id}-15`,message_key:`ai-${id}-15`,role:'ai',content:'已正式回复',message_type:1},
   ...(state.latestSeq>14?[{seq:state.latestSeq,message_id:state.latestKey,message_key:state.latestKey,role:'customer',content:'新的客户问题',message_type:1}]:[])],
  local_visible:[],has_more:false,next_before_seq:null},
 analysis:{customer_id:id,profile_id:state.profileId,conversation_id:`c${id}`,analysis_revision:state.revision,
  analyzed_through_seq:14,through_message_key:`customer-${id}-14`,pending:null,execution_owner:'harness',analysis_owner:'upstream',
  full_analysis:{persistence_status:'saved'},reply:{active:false}},
 panel:{source_kind:'business_api',sources:{dynamics:'business_api'},customer:{customer_id:id,display_name:id==='17'?'甲':'乙'},
  profile:{profile_id:state.profileId,version_no:state.profileVersion},target,orders:[],product_usage:[],customer_usage_max:{used_days:null,product_id:null},
  ...(state.bindingLocation==='panel'?{customer_concern_binding:current}:{}),
  dynamics:state.savedAvailable?{profile_id:state.profileId,analysis_status:'STALE',analysis_revision:state.revision,current_round_score:71,current_stage:'LV4',
   concern:state.concern,intent:'询问安全性',ai_action_suggestion:'核对说明书',purchase_intent_score:80,recommended_script:'已保存的建议回复',
   customer_analysis_binding:state.strictCurrent?saved:null,
   ...(state.bindingLocation==='dynamics'?{customer_concern_binding:current}:{}),
   sync_context:{profile_id:state.profileId,conversation_id:`c${id}`,through_message_key:`ai-${id}-15`,analysis_revision:state.revision}}:null,
  analysis_context:{repurchase_target_id:`t${id}`,target_snapshot_key:null}}};
}
const mount=()=>render(<ConfigProvider button={{autoInsertSpace:false}}><App><HoverHintsProvider><BusinessPreview strict/></HoverHintsProvider></App></ConfigProvider>);
const tick=async(ms=0)=>act(async()=>{await vi.advanceTimersByTimeAsync(ms);});
const refresh=async()=>{await act(async()=>TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17'}));await tick(250);};
const text=()=>document.querySelector('.customer-concerns')?.textContent;
beforeEach(()=>{
 vi.useFakeTimers();request.mockReset();sessionStorage.clear();localStorage.clear();TestEventSource.instances=[];
 states={'17':initial('17'),'18':{...initial('18'),concernCurrent:false}};
 window.history.replaceState(null,'','/#/workbench?customer_id=17');
 request.mockImplementation(async(path)=>{
  if(path==='/business/identity')return identity as any;
  if(path.startsWith('/business/customers?'))return {identity,customers:[{customer_id:'17',display_name:'甲'},{customer_id:'18',display_name:'乙'}],total:2} as any;
  if(path.includes('/analysis-preview'))return {identity,preview:null} as any;
  const match=path.match(/^\/business\/customers\/(17|18)\/snapshot\?/);
  if(match)return structuredClone(snapshot(match[1])) as any;
  return {} as any;
 });
});
afterEach(()=>vi.useRealTimers());

it.each(['dynamics','panel'] as const)('正式回复后 STALE 且严格绑定为空，仍显示已保存内容及 %s 顾虑绑定',async location=>{
 states['17'].bindingLocation=location;mount();await tick();
 expect(text()).toBe(concern.description);
 expect(screen.getByLabelText('购买意向度').querySelector('.metric-reading')?.textContent).toBe('80%');
 expect(screen.getByLabelText('建议回复').textContent).toBe('已保存的建议回复');
 expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
});
it('已保存分析将分值清空后，两张指标卡显示未评分并清除旧分值',async()=>{
 let score:number|null=80;
 const original=request.getMockImplementation()!;
 request.mockImplementation(async(...args)=>{
  const response:any=await original(...args);
  if(args[0].includes('/snapshot?'))response.panel.dynamics.purchase_intent_score=score;
  return response;
 });
 mount();await tick();
 expect(screen.getByLabelText('购买意向度').querySelector('.metric-reading')?.textContent).toBe('80%');
 score=null;states['17'].revision=9;await refresh();await tick(200);
 for(const name of ['购买意向度','预计复购率']){
  const metric=screen.getByLabelText(name);
  expect(metric.querySelector('.metric-reading')?.textContent).toBe('未评分');
  expect(metric.getAttribute('aria-busy')).toBe('false');
  expect(metric.className).toContain('metric-empty');
 }
 expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
});
it('客户有新消息时仍可只读查看最近已保存的顾虑',async()=>{
 states['17'].latestSeq=16;states['17'].latestKey='customer-17-16';mount();await tick();
 expect(screen.getByText('新的客户问题')).toBeTruthy();expect(text()).toBe(concern.description);
});
it('同一客户等待新分析时保留内容，重新打开后恢复已有分析',async()=>{
 const view=mount();await tick();expect(text()).toBe(concern.description);
 states['17'].latestSeq=16;states['17'].latestKey='customer-17-16';await refresh();
 expect(text()).toBe(concern.description);
 view.unmount();mount();await tick();expect(text()).toBe(concern.description);
});
it('最新分析明确清除顾虑后显示统一提示，不回显此前内容',async()=>{
 mount();await tick();expect(text()).toBe(concern.description);
 states['17'].concern=null;states['17'].revision=9;await refresh();await tick(200);
 expect(text()).toBe(ANALYSIS_FALLBACK_TEXT);expect(text()).not.toContain(concern.description);
});
it('切换客户不复用上一客户的顾虑，切回后恢复对应已确认结果',async()=>{
 states['18'].savedAvailable=false;
 mount();await tick();expect(text()).toBe(concern.description);
 fireEvent.click(screen.getByRole('button',{name:'查看乙的会话'}));await tick();
 expect(text()).toBe(ANALYSIS_FALLBACK_TEXT);
 fireEvent.click(screen.getByRole('button',{name:'查看甲的会话'}));await tick();
 expect(text()).toBe(concern.description);
});
it.each(['profile','target'] as const)('切换 %s 后不保留之前的顾虑内容',async boundary=>{
 mount();await tick();expect(text()).toBe(concern.description);
 if(boundary==='profile'){states['17'].profileId='new-profile';states['17'].profileVersion=2;}
 else {states['17'].targetVersion=2;states['17'].concernCurrent=false;}
 states['17'].savedAvailable=false;
 await refresh();expect(text()).toBe(ANALYSIS_FALLBACK_TEXT);
});
it('旧接口缺少顾虑绑定时，继续使用已确认的严格分析绑定',async()=>{
 states['17'].bindingLocation='absent';states['17'].strictCurrent=true;mount();await tick();
 expect(text()).toBe(concern.description);
});
it('没有可用分析时显示兜底文案，正常内容到达后替换提示',async()=>{
 states['17'].concernCurrent=false;states['17'].savedAvailable=false;mount();await tick();
 const fields=()=>Array.from(document.querySelectorAll('.intent-action-card p')).map(node=>node.textContent);
 expect(text()).toBe(ANALYSIS_FALLBACK_TEXT);
 expect(fields()).toEqual([ANALYSIS_FALLBACK_TEXT,ANALYSIS_FALLBACK_TEXT]);
 expect(screen.getByLabelText('建议回复').textContent).toBe(ANALYSIS_FALLBACK_TEXT);
 for(const name of ['购买意向度','预计复购率'])
  expect(screen.getByLabelText(name).querySelector('.metric-reading')?.textContent).toBe(ANALYSIS_FALLBACK_TEXT);
 expect(screen.queryByText('询问安全性')).toBeNull();
 expect(screen.queryByText('核对说明书')).toBeNull();
 states['17'].concernCurrent=true;states['17'].strictCurrent=true;states['17'].savedAvailable=true;await refresh();
 expect(text()).toBe(concern.description);
 expect(fields()).toEqual(['询问安全性','核对说明书']);
 expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
});
it.each(['null','blank','legacy'] as const)('正式分析返回 %s 空内容时统一提示，情绪显示平静',async kind=>{
 const original=request.getMockImplementation()!;
 request.mockImplementation(async(...args)=>{
  const response:any=await original(...args);
  if(args[0].includes('/snapshot?')){
   const empty=kind==='null'?null:kind==='blank'?'  ':'—';
   Object.assign(response.panel.dynamics,{concern:kind==='null'?null:{description:kind==='legacy'?'待了解':empty},
    intent:empty,ai_action_suggestion:kind==='legacy'?'当前诉求暂无可执行销售动作':empty,
    recommended_script:empty,purchase_intent_score:null});
  }
  return response;
 });
 mount();await tick();
 expect(text()).toBe(ANALYSIS_FALLBACK_TEXT);
 expect(Array.from(document.querySelectorAll('.intent-action-card p')).map(node=>node.textContent))
  .toEqual([ANALYSIS_FALLBACK_TEXT,ANALYSIS_FALLBACK_TEXT]);
 expect(screen.getByLabelText('建议回复').textContent).toBe(ANALYSIS_FALLBACK_TEXT);
 for(const name of ['购买意向度','预计复购率'])
  expect(screen.getByLabelText(name).querySelector('.metric-reading')?.textContent).toBe('未评分');
 expect(screen.getByLabelText('当前情绪：平静').querySelector('.emotion-result')?.textContent).toBe('平静');
 expect(request.mock.calls.every(([,body])=>body===undefined)).toBe(true);
});

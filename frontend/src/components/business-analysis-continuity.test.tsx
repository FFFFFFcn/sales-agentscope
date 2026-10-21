import {beforeEach,afterEach,it,expect,vi} from 'vitest';
import {render,screen,fireEvent,act} from '@testing-library/react';
import {App,ConfigProvider} from 'antd';
import {api} from '../api';
import type {AnalysisPreview} from '../analysis-preview';
import BusinessPreview from './BusinessPreview';
import {HoverHintsProvider} from './HoverHints';
import {TestEventSource} from '../test-support/setup';

vi.mock('../api',async original=>({...await original<object>(),api:vi.fn()}));
vi.mock('./BusinessCustomerCreateModal',()=>({default:()=>null}));
const request=vi.mocked(api),identity={user_id:'4',enterprise_id:'2',connection_id:'continuity-isolated'};
const fallback='实时分析中...';
const roundA={concern:{type:'安全',description:'A轮担心药物不良反应',evidence:'会不会有不良反应'},
 intent:'A轮询问用药安全性',ai_action_suggestion:'A轮先核对药品说明书',recommended_script:'A轮建议回复内容'};
const roundB={concern:{type:'其他',description:'B轮顾虑已转为用药间隔',evidence:'要隔多久服用'},
 intent:'B轮确认服药时间间隔',ai_action_suggestion:'B轮核对处方后说明间隔',recommended_script:'B轮建议回复内容'};
type SavedFields=typeof roundA;
type State={profileId:string;targetId:string;revision:number;controlVersion:number;latestSeq:number;analyzedSeq:number;
 pending:boolean;data:SavedFields|null;preview:AnalysisPreview|null;failSnapshot:boolean};
let states:Record<string,State>;
const initial=(id:string):State=>({profileId:`p${id}`,targetId:`t${id}`,revision:8,controlVersion:7,
 latestSeq:14,analyzedSeq:14,pending:false,data:structuredClone(roundA),preview:null,failSnapshot:false});
const key=(id:string,seq:number)=>`customer-${id}-${seq}`;
const targetKey=(id:string,state:State)=>`${id}:${state.targetId}:v1`;
function snapshot(id:string){
 const state=states[id],throughKey=key(id,state.analyzedSeq);
 const target={repurchase_target_id:state.targetId,name:'复购目标',version_no:1,core_product_id:'drug',cycle_product_id:'drug',
  products:[{product_id:'drug',name:'商品',specification:'25ml/瓶'}]};
 return {identity,messages:{customer_id:id,conversation_id:`c${id}`,reception_mode:'ai',control_version:state.controlVersion,
  business_control_version:state.controlVersion,last_message_seq:state.latestSeq===14?15:state.latestSeq,
  latest_customer_message:{through_message_key:key(id,state.latestSeq),through_message_seq:state.latestSeq},
  items:[{seq:14,message_id:key(id,14),message_key:key(id,14),role:'customer',content:'会不会有不良反应',message_type:1},
   {seq:15,message_id:`ai-${id}-15`,message_key:`ai-${id}-15`,role:'ai',content:'已确认的销售回复',message_type:1},
   ...(state.latestSeq>14?[{seq:state.latestSeq,message_id:key(id,state.latestSeq),message_key:key(id,state.latestSeq),role:'customer',content:'要隔多久服用',message_type:1}]:[])],
  local_visible:[],has_more:false,next_before_seq:null},
 analysis:{customer_id:id,profile_id:state.profileId,conversation_id:`c${id}`,analysis_revision:state.revision,
  analyzed_through_seq:state.analyzedSeq,through_message_key:throughKey,
  pending:state.pending?{request_id:'round-b',resolution:'pending'}:null,execution_owner:'harness',analysis_owner:'upstream',
  full_analysis:{request_id:state.pending?'round-b':'round-a',persistence_status:state.pending?'pending':state.data?'saved':'unavailable',
   through_seq:state.analyzedSeq,analysis_revision:state.revision},reply:{active:false}},
 panel:{source_kind:'business_api',sources:{dynamics:'business_api'},customer:{customer_id:id,display_name:id==='17'?'甲':'乙'},
  profile:{profile_id:state.profileId,version_no:1},target,orders:[],product_usage:[],customer_usage_max:{used_days:null,product_id:null},
  customer_concern_binding:null,
  dynamics:state.data?{profile_id:state.profileId,analysis_status:'STALE',analysis_revision:state.revision,
   current_round_score:71,current_stage:'LV4',customer_states:[],purchase_intent_score:80,...state.data,
   customer_analysis_binding:null,customer_concern_binding:null,
   sync_context:{profile_id:state.profileId,conversation_id:`c${id}`,through_message_key:`ai-${id}-15`,analysis_revision:state.revision}}:null,
  analysis_context:{repurchase_target_id:state.targetId,target_snapshot_key:targetKey(id,state)}}};
}
function partialPreview(id:string,analysis:AnalysisPreview['analysis']):AnalysisPreview{
 const state=states[id];
 return {binding:{customer_id:id,profile_id:state.profileId,profile_version:1,conversation_id:`c${id}`,request_id:'round-b',
  through_message_key:key(id,state.latestSeq),through_message_seq:state.latestSeq,target_id:state.targetId,target_snapshot_key:targetKey(id,state),
  control_version:state.controlVersion,business_control_version:state.controlVersion,analysis_revision:state.revision},
  analysis,persistence_status:'pending',ready_at:'2026-10-19T06:00:00Z',preview_revision:1};
}
const mount=()=>render(<ConfigProvider button={{autoInsertSpace:false}}><App><HoverHintsProvider><BusinessPreview strict/></HoverHintsProvider></App></ConfigProvider>);
const tick=async(ms=0)=>act(async()=>{await vi.advanceTimersByTimeAsync(ms);});
const notify=async(kind='message')=>act(async()=>{TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17',kind});});
const refresh=async()=>{await notify();await tick(250);};
function fields(){
 return {concern:document.querySelector('.customer-concerns')?.textContent,
  intent:document.querySelector('.intent-action-card > div:first-of-type p')?.textContent,
  action:document.querySelector('.intent-action-card > div:last-of-type p')?.textContent,
  recommendation:screen.getByLabelText('建议回复').textContent};
}
const expected=(data:SavedFields)=>({concern:data.concern.description,intent:data.intent,
 action:data.ai_action_suggestion,recommendation:data.recommended_script});
const expectNoPlaceholder=()=>{
 for(const text of Object.values(fields())){
  expect(text).not.toContain(fallback);expect(text).not.toMatch(/本轮分析中|正在思考中|待恢复分析|核对中/);
 }
};
beforeEach(()=>{
 vi.useFakeTimers();request.mockReset();sessionStorage.clear();localStorage.clear();TestEventSource.instances=[];
 states={'17':initial('17'),'18':{...initial('18'),revision:0,analyzedSeq:0,data:null}};
 window.history.replaceState(null,'','/#/workbench?customer_id=17');
 request.mockImplementation(async path=>{
  if(path==='/business/identity')return identity as any;
  if(path.startsWith('/business/customers?'))return {identity,customers:[{customer_id:'17',display_name:'甲'},{customer_id:'18',display_name:'乙'}],total:2} as any;
  const id=path.match(/^\/business\/customers\/(17|18)\//)?.[1];
  if(id&&path.includes('/analysis-preview'))return {identity,preview:structuredClone(states[id].preview)} as any;
  if(id&&path.includes('/snapshot?')){
   if(states[id].failSnapshot)throw new Error('测试用读取失败');
   return structuredClone(snapshot(id)) as any;
  }
  return {} as any;
 });
});
afterEach(()=>{
 expect(request.mock.calls.every(([,body,,method])=>body===undefined&&method===undefined)).toBe(true);
 vi.useRealTimers();
});

it('首次载入已保存 STALE 内容，即使严格绑定为空和接待版本变化也显示完整 A 轮',async()=>{
 mount();await tick();expect(fields()).toEqual(expected(roundA));expectNoPlaceholder();
 states['17'].controlVersion=8;await refresh();expect(fields()).toEqual(expected(roundA));expectNoPlaceholder();
});
it('新消息与 pending 保留 A，B 字段分批到达时分别动画替换，不插入分析占位',async()=>{
 mount();await tick();expect(fields()).toEqual(expected(roundA));
 states['17'].latestSeq=16;states['17'].pending=true;await refresh();
 expect(fields()).toEqual(expected(roundA));expectNoPlaceholder();
 states['17'].preview=partialPreview('17',{intent:roundB.intent});await notify('analysis_ready');await tick();
 expect(document.querySelector('.intent-action-card > div:first-of-type p')?.getAttribute('aria-busy')).toBe('true');
 expect(fields().concern).toBe(roundA.concern.description);expect(fields().action).toBe(roundA.ai_action_suggestion);
 expect(fields().recommendation).toBe(roundA.recommended_script);expectNoPlaceholder();
 await tick(800);expect(fields().intent).toBe(roundB.intent);expectNoPlaceholder();
 states['17'].preview=null;states['17'].pending=false;states['17'].revision=9;states['17'].analyzedSeq=16;states['17'].data=structuredClone(roundB);
 await notify('analysis');await tick(250);expectNoPlaceholder();
 await tick(800);expect(fields()).toEqual(expected(roundB));expectNoPlaceholder();
});
it('刷新、重新挂载或切回同一客户时恢复已保存内容，不借用另一客户的数据',async()=>{
 const view=mount();await tick();expect(fields()).toEqual(expected(roundA));
 fireEvent.click(screen.getByRole('button',{name:'刷新状态'}));await tick();expect(fields()).toEqual(expected(roundA));
 view.unmount();mount();await tick();expect(fields()).toEqual(expected(roundA));expectNoPlaceholder();
 fireEvent.click(screen.getByRole('button',{name:'查看乙的会话'}));await tick();
 expect(Object.values(fields()).join('')).not.toContain('A轮');
 fireEvent.click(screen.getByRole('button',{name:'查看甲的会话'}));await tick();expect(fields()).toEqual(expected(roundA));expectNoPlaceholder();
});
it('初始没有已保存结果时使用实时分析中占位',async()=>{
 states['17'].data=null;states['17'].revision=0;states['17'].analyzedSeq=0;mount();await tick();
 expect(fields()).toEqual({concern:fallback,intent:fallback,action:fallback,recommendation:fallback});
});
it('接口读取失败时保留当前已展示的 A 轮内容',async()=>{
 mount();await tick();expect(fields()).toEqual(expected(roundA));
 states['17'].failSnapshot=true;await refresh();expect(fields()).toEqual(expected(roundA));expectNoPlaceholder();
});
it.each(['profile','product'] as const)('切换同一客户的 %s 后不保留其他上下文的 A 轮内容',async boundary=>{
 mount();await tick();expect(fields()).toEqual(expected(roundA));
 if(boundary==='profile')states['17'].profileId='p17-new';else states['17'].targetId='t17-new';
 states['17'].data=null;states['17'].revision=9;await refresh();
 expect(fields()).toEqual({concern:fallback,intent:fallback,action:fallback,recommendation:fallback});
});

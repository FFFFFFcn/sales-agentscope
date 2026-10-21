import {useCallback,useEffect,useRef,useState} from 'react';
import {subscribeActivity} from './activity-events';
import {api} from './api';

export type HarnessEventRow={seq:number;id:string;created_at:string;observed_at:string;source:'harness'|'host'|'python';type:string;
 request_id:string;customer_id:string;conversation_id:string;reply_id?:string|null;block_id?:string|null;
 tool_call_id?:string|null;agent_source?:string|null;payload:Record<string,unknown>};
export type HarnessRequestSummary={request_id:string;created_at:string;completed_at:string|null;phase:string;through_seq:number;event_count:number};
export type HarnessEventsPage={available?:boolean;reason?:string;customer_id:string;conversation_id:string;items:HarnessEventRow[];requests:HarnessRequestSummary[];
 next_after_seq:number;has_more:boolean;total:number;history_available_from:string|null;request_id?:string|null};
const names:Record<string,string>={
 DISEASE_SAVE_COMPLETED:'疾病已保存',DISEASE_SAVE_FAILED:'疾病保存失败',
 AGENT_START:'Agent 开始',AGENT_END:'Agent 结束',AGENT_RESULT:'Agent 结果',MODEL_CALL_START:'模型调用开始',MODEL_CALL_END:'模型调用结束',
 TEXT_BLOCK_START:'文本块开始',TEXT_BLOCK_DELTA:'文本增量',TEXT_BLOCK_END:'文本块结束',TOOL_CALL_START:'工具调用开始',TOOL_CALL_DELTA:'工具参数增量',
 TOOL_CALL_END:'工具调用结束',TOOL_RESULT_START:'工具结果开始',TOOL_RESULT_TEXT_DELTA:'工具结果文本增量',TOOL_RESULT_DATA_DELTA:'工具结果数据增量',
 TOOL_RESULT_END:'工具结果结束',THINKING_BLOCK_START:'思考块开始',THINKING_BLOCK_DELTA:'思考块增量',THINKING_BLOCK_END:'思考块结束',
 EMOTION_STARTED:'情绪分析开始',EMOTION_COMPLETED:'情绪分析完成',EMOTION_BUSINESS_SAVED:'情绪已回写',EMOTION_WRITEBACK_FAILED:'情绪回写失败',
 BASIC_INFO_STARTED:'基础信息提取开始',BASIC_INFO_COMPLETED:'基础信息提取完成',BASIC_INFO_FAILED:'基础信息提取失败',BASIC_INFO_WRITEBACK_BLOCKED:'基础信息回写受限',
 PYTHON_AGENT_STARTED:'Python Agent 开始',PYTHON_AGENT_COMPLETED:'Python Agent 结束',PYTHON_AGENT_FAILED:'Python Agent 失败',
 SOP_STEP_STARTED:'SOP 步骤开始',SOP_STEP_COMPLETED:'SOP 步骤结束',SOP_STEP_FAILED:'SOP 步骤失败',
 PYTHON_INTAKE_STARTED:'接待信息采集开始',PYTHON_INTAKE_COMPLETED:'接待信息采集完成',PYTHON_INTAKE_FAILED:'接待信息采集失败',
 PYTHON_RECEPTION_STARTED:'接待回复开始',PYTHON_RECEPTION_COMPLETED:'接待回复完成',PYTHON_RECEPTION_FAILED:'接待回复失败',
 ANALYSIS_FROZEN:'分析快照已冻结',FULL_ANALYSIS_SAVE_STARTED:'开始保存分析结果',FULL_ANALYSIS_BUSINESS_SAVED:'分析结果已回写',BUSINESS_REPLY_SYNC_STARTED:'开始同步回复',BUSINESS_REPLY_SYNCED:'回复已同步客户',
 CONCERN_STARTED:'顾虑与意图分析开始',CONCERN_COMPLETED:'顾虑与意图分析完成',CONCERN_FAILED:'顾虑与意图分析失败',CONCERN_READY_FOR_AGGREGATION:'顾虑与意图待汇总',
 CONCERN_BUSINESS_SAVED:'顾虑与意图已回写',CONCERN_LOCAL_SAVED:'顾虑与意图已保存本地',
 PURCHASE_INTENT_STARTED:'购买意向分析开始',PURCHASE_INTENT_COMPLETED:'购买意向分析完成',PURCHASE_INTENT_FAILED:'购买意向分析失败',
 ROUND_SCORE_STARTED:'轮次评分开始',ROUND_SCORE_COMPLETED:'轮次评分完成',ROUND_SCORE_FAILED:'轮次评分失败',ROUND_SCORE_WRITEBACK_BLOCKED:'轮次评分回写受限',
 WELCOME_BUSINESS_SYNCED:'欢迎语已同步',RECEPTION_DELIVERY_PENDING:'接待回执待核对',
 CUSTOM:'自定义事件',REQUEST_ACCEPTED:'请求已接收',RUN_STARTED:'运行开始',REPLY_PERSISTED:'回复已保存',RUN_FAILED:'运行失败',
 RUN_CANCELLED:'运行已取消',SERVER_INTERRUPTED:'服务运行中断',
 REPLY_GENERATED:'回复已生成',REPLY_SUGGESTED:'销售建议已更新',RUN_SUPERSEDED:'新消息接续',REPLY_FAILED:'回复失败',
};
export const harnessEventName=(type:string)=>names[type]||type;
export const isDeltaEvent=(type:string)=>type.endsWith('_DELTA');
export function mergeHarnessEvents(previous:HarnessEventRow[],incoming:HarnessEventRow[]){
 const rows=new Map(previous.map(row=>[row.seq,row]));
 incoming.forEach(row=>rows.set(row.seq,row));
 return chronologicalEvents([...rows.values()]);
}
/** Historical imports keep their real execution time. Unknown timestamps retain their collection slot. */
export function chronologicalEvents(items:HarnessEventRow[]){
 const collected=[...items].sort((a,b)=>a.seq-b.seq);
 const timed=collected.filter(row=>Number.isFinite(Date.parse(row.created_at))).sort((a,b)=>Date.parse(a.created_at)-Date.parse(b.created_at)||a.seq-b.seq);
 let next=0;
 return collected.map(row=>Number.isFinite(Date.parse(row.created_at))?timed[next++]:row);
}
/** Compare adjacent collected events before any display filtering. */
export function eventIntervals(items:HarnessEventRow[]){
 const previous=new Map<string,HarnessEventRow>();
 const intervals=new Map<number,string>();
 for(const row of chronologicalEvents(items)){
  const scope=JSON.stringify([row.customer_id,row.conversation_id,row.request_id]);
  const prior=previous.get(scope);
  if(prior){
   const milliseconds=Date.parse(row.created_at)-Date.parse(prior.created_at);
   intervals.set(row.seq,Number.isFinite(milliseconds)&&milliseconds>=0?
    `距上一事件 ${Number((milliseconds/1000).toFixed(3))} 秒`:'距上一事件未知');
  }
  previous.set(scope,row);
 }
 return intervals;
}
/** Whole request latency ends only when the reply is visible, not when generation ends. */
export function replyElapsed(request:HarnessRequestSummary|undefined,items:HarnessEventRow[],now=Date.now()){
 if(!request)return null;
 const start=Date.parse(request.created_at);
 const rows=items.filter(row=>row.request_id===request.request_id);
 // Manual saves have no reply lifecycle. Their recorded duration ends at the operation result.
 const disease=rows.length>0&&rows.every(row=>['DISEASE_SAVE_COMPLETED','DISEASE_SAVE_FAILED'].includes(row.type))?rows.at(-1):undefined;
 if(disease){
  const milliseconds=disease.payload.duration_ms;
  const seconds=typeof milliseconds==='number'&&Number.isFinite(milliseconds)&&milliseconds>=0?(milliseconds/1000).toFixed(1):null;
  return {state:disease.type==='DISEASE_SAVE_FAILED'?'failed':'complete',seconds,operation:'disease'} as const;
 }
 const stopped=[...rows].reverse().find(row=>['RUN_FAILED','REPLY_FAILED','RUN_CANCELLED','RUN_SUPERSEDED','SERVER_INTERRUPTED'].includes(row.type));
 const state=['visible','completed','suggested'].includes(request.phase)?'complete':['review','failed'].includes(request.phase)||['RUN_FAILED','REPLY_FAILED','SERVER_INTERRUPTED'].includes(stopped?.type||'')?'failed':
  ['cancelled','superseded'].includes(request.phase)||['RUN_CANCELLED','RUN_SUPERSEDED'].includes(stopped?.type||'')?'cancelled':'running';
 const end=state==='running'?now:Date.parse(request.completed_at||stopped?.created_at||'');
 const seconds=Number.isFinite(start)&&Number.isFinite(end)&&end>=start?((end-start)/1000).toFixed(1):null;
 return {state,seconds} as const;
}
// The server applies the same allowlist. Keep raw credentials and reasoning bodies out of this diagnostic view.
const payloadKeys=new Set(['delta','tool_name','state','model_name','usage','result_text','message_id','error_code','summary','payload_bytes','text_chars','delta_chars','character_count','encoded_character_count','truncated','media_type','generate_reason','name','error_type','through_seq','reason_code','node_id','parent_event_id','node_kind','duration_ms','sop_id','imported']);
export function safeEventPayload(row:HarnessEventRow){
 const diseaseOperation=['DISEASE_SAVE_COMPLETED','DISEASE_SAVE_FAILED'].includes(row.type);
 return Object.fromEntries(Object.entries(row.payload).filter(([key])=>(payloadKeys.has(key)||diseaseOperation&&['error','http_status','readback_confirmed'].includes(key))&&!(row.type.startsWith('THINKING_BLOCK_')&&key==='delta')));
}
const blank={available:true,reason:'',items:[] as HarnessEventRow[],requests:[] as HarnessRequestSummary[],total:0,history_available_from:null as string|null,loading:false,error:'',loaded:false};
export function useHarnessEvents(open:boolean,customerId:string,conversationId:string|undefined,requestId:string){
 const scope=JSON.stringify([open,customerId,conversationId,requestId]);
 const [state,setState]=useState({...blank,scope:''});
 const epoch=useRef(0);
 const refreshRef=useRef<()=>void>(()=>{});
 const refresh=useCallback(()=>refreshRef.current(),[]);
 useEffect(()=>{
  const token=++epoch.current;
  let busy=false,stopped=false,queued=false;
  let eventTimer:ReturnType<typeof setTimeout>|undefined;
  const valid=()=>!stopped&&token===epoch.current;
  setState({...blank,scope});
  if(!open||!customerId||!conversationId){refreshRef.current=()=>{};return;}
  async function read(){
   if(!valid())return;if(busy){queued=true;return;}
   busy=true;
   setState(old=>({...old,loading:true}));
   try{
    let rows:HarnessEventRow[]=[],cursor:number|undefined,pinned=requestId;
    let first:HarnessEventsPage|undefined;
    while(valid()){
     const query=new URLSearchParams({conversation_id:conversationId!,limit:'200'});
     if(pinned)query.set('request_id',pinned);
     if(cursor!==undefined)query.set('after_seq',String(cursor));
     const page=await api<HarnessEventsPage>(`/business/customers/${encodeURIComponent(customerId)}/events?${query}`);
     if(!valid())return;
     if(page.customer_id!==customerId||page.conversation_id!==conversationId)throw new Error('事件返回的会话与当前客户不一致。');
     if(!first){first=page;pinned=pinned||page.request_id||page.items[0]?.request_id||page.requests[0]?.request_id||'';}
     rows=mergeHarnessEvents(rows,page.items.filter(row=>row.customer_id===customerId&&row.conversation_id===conversationId&&(!pinned||row.request_id===pinned)));
     if(page.available===false)stopped=true;
     if(!page.has_more)break;
     if(!Number.isFinite(page.next_after_seq)||page.next_after_seq<=(cursor??0))throw new Error('事件分页未能继续读取，请刷新日志。');
     cursor=page.next_after_seq;
    }
    if(token===epoch.current&&first)setState({scope,available:first.available!==false,reason:first.reason||'',items:rows,requests:first.requests,total:first.total,history_available_from:first.history_available_from,loading:false,error:'',loaded:true});
   }catch(error){if(valid())setState(old=>({...old,loading:false,error:error instanceof Error?error.message:'事件日志读取失败。'}));}
   finally{busy=false;if(queued&&valid()){queued=false;void read();}}
  }
  refreshRef.current=()=>{void read();};
  void read();
  const unsubscribe=subscribeActivity((id,kind)=>{
   if((id===null||id===customerId&&['event_log','message','reply','reply_status','analysis'].includes(kind||''))&&eventTimer===undefined)
    eventTimer=setTimeout(()=>{eventTimer=undefined;void read();},100);
  },undefined,{reconcileOnInitialConnection:false,fallbackIntervalMs:false});
  const timer=setInterval(()=>{if(!document.hidden)void read();},2000);
  return()=>{stopped=true;epoch.current++;refreshRef.current=()=>{};unsubscribe();clearInterval(timer);if(eventTimer!==undefined)clearTimeout(eventTimer);};
 },[open,customerId,conversationId,requestId,scope]);
 return {...(state.scope===scope?state:blank),refresh};
}

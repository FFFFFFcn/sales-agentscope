import {chronologicalEvents,type HarnessEventRow,type HarnessRequestSummary} from './harness-events';

export type FlowStatus='complete'|'running'|'failed'|'blocked'|'cancelled'|'unknown'|'awaiting'|'skipped'|'no_changes';
export type FlowChild={id:string;label:string;kind:'agent'|'sop_step';events:HarnessEventRow[];status:FlowStatus;duration:string|null};
export type EventFlowNode={id:string;label:string;events:HarnessEventRow[];status:FlowStatus;duration:string|null;children:FlowChild[];level:number;column:number;x:number;y:number;width:number;height:number};
export type EventFlow={nodes:EventFlowNode[];edges:{from:string;to:string}[];unassigned:HarnessEventRow[];width:number;height:number};
const labels:Record<string,string>={REQUEST_ACCEPTED:'接收请求',RUN_STARTED:'开始运行',EMOTION:'情绪分析',BASIC_INFO:'基础信息提取',
 DISEASE_SAVE_COMPLETED:'疾病保存成功',DISEASE_SAVE_FAILED:'疾病保存失败',
 PYTHON_INTAKE:'接待信息采集',EMOTION_BUSINESS_SAVED:'情绪回写',EMOTION_WRITEBACK_FAILED:'情绪回写',ANALYSIS_FROZEN:'冻结分析快照',
 CONCERN:'顾虑与意图分析',PURCHASE_INTENT:'购买意向分析',ROUND_SCORE:'轮次评分',PYTHON_RECEPTION:'接待回复',
 REPLY_PERSISTED:'保存回复',FULL_ANALYSIS_BUSINESS_SAVED:'分析结果回写',BUSINESS_REPLY_SYNCED:'回复同步客户',
 WELCOME_BUSINESS_SYNCED:'欢迎语同步',RECEPTION_DELIVERY_PENDING:'接待回执待核对',RUN_FAILED:'运行失败',RUN_CANCELLED:'运行取消',SERVER_INTERRUPTED:'服务中断',
 REPLY_GENERATED:'回复已生成',REPLY_SUGGESTED:'销售建议已更新',RUN_SUPERSEDED:'新消息接续',REPLY_FAILED:'回复失败'};
function kind(row:HarnessEventRow){
 if(row.source!=='host')return null;
 if(row.type==='FULL_ANALYSIS_SAVE_STARTED')return 'FULL_ANALYSIS_BUSINESS_SAVED';
 if(row.type==='BUSINESS_REPLY_SYNC_STARTED')return 'BUSINESS_REPLY_SYNCED';
 if(labels[row.type])return row.type;
 return ['PYTHON_INTAKE','PYTHON_RECEPTION','BASIC_INFO','PURCHASE_INTENT','ROUND_SCORE','CONCERN','EMOTION'].find(prefix=>row.type.startsWith(prefix+'_'))||row.type;
}
export const flowStatusLabels:Record<FlowStatus,string>={complete:'已完成',running:'处理中',failed:'失败',blocked:'回写受限',cancelled:'已取消',unknown:'未记录结束',awaiting:'待客户回复',skipped:'已跳过',no_changes:'无需回写'};
function state(rows:HarnessEventRow[],request?:HarnessRequestSummary):FlowStatus{
 const last=rows.at(-1)!;
 if(last.source==='python'){
  const explicit=typeof last.payload.state==='string'?last.payload.state.toLowerCase():'';
  if(last.type.endsWith('_FAILED')||explicit==='failed')return 'failed';
  if(explicit==='awaiting')return 'awaiting';
  if(explicit==='skipped')return 'skipped';
  if(explicit==='cancelled')return 'cancelled';
  if(last.type.endsWith('_COMPLETED')&&explicit==='completed')return 'complete';
  if(last.type.endsWith('_COMPLETED'))return 'unknown';
  return request&&['visible','suggested','failed','superseded','review','cancelled'].includes(request.phase)?'unknown':'running';
 }
 if(rows.some(row=>row.type.endsWith('_FAILED')||row.type==='SERVER_INTERRUPTED'))return 'failed';
 if(last.type.endsWith('_BLOCKED')||last.type==='RECEPTION_DELIVERY_PENDING')return 'blocked';
 if(last.type.endsWith('_CANCELLED')||last.type==='RUN_SUPERSEDED')return 'cancelled';
 if(last.type==='REPLY_GENERATED'||last.type==='REPLY_SUGGESTED')return 'complete';
 if(last.type==='BASIC_INFO_COMPLETED'&&last.payload.persistence_status==='no_changes')return 'no_changes';
 if(rows.some(row=>row.type.endsWith('_COMPLETED')||row.type.endsWith('_SAVED')||row.type.endsWith('_SYNCED')||row.type.endsWith('_PERSISTED')||['REQUEST_ACCEPTED','RUN_STARTED','ANALYSIS_FROZEN'].includes(row.type)))return 'complete';
 if(rows.some(row=>row.type.endsWith('_STARTED'))){
  if(request?.phase==='cancelled'||request?.phase==='superseded')return 'cancelled';
  return request&&['visible','suggested','failed','review'].includes(request.phase)?'unknown':'running';
 }
 return 'unknown';
}
function duration(rows:HarnessEventRow[]){
 const start=rows.find(row=>row.type.endsWith('_STARTED'));
 const end=[...rows].reverse().find(row=>row.type.endsWith('_COMPLETED')||row.type.endsWith('_FAILED')||row.type.endsWith('_CANCELLED')||row.type.endsWith('_SAVED')||row.type.endsWith('_SYNCED'));
 const recorded=end?.payload.duration_ms;
 if(end&&typeof recorded==='number'&&Number.isFinite(recorded)&&recorded>=0)return recorded>0&&recorded<1?`${Number(recorded.toFixed(3))||'<0.001'} 毫秒`:`${Number((recorded/1000).toFixed(3))} 秒`;
 if(!start||!end||start===end)return null;
 const ms=Date.parse(end.created_at)-Date.parse(start.created_at);
 return Number.isFinite(ms)&&ms>=0?`${Number((ms/1000).toFixed(3))} 秒`:null;
}
const directReplyWorkflow='full-sales-analysis-v5-direct-sop-reply';
/** Prefer recorded dependencies. Historical full-analysis runs use their known workflow, never event timing. */
function dependencyEdges(nodes:EventFlowNode[],rows:HarnessEventRow[]):EventFlow['edges']{
 const directReply=rows.some(row=>row.type==='RUN_STARTED'&&row.payload.workflow_version===directReplyWorkflow);
 const replyContext=rows.some(row=>row.type==='RUN_STARTED'&&row.payload.workflow_version==='full-sales-analysis-v7-reply-context');
 const fullAnalysis=rows.some(row=>row.type==='ANALYSIS_FROZEN'||String(row.payload.workflow_version||'').startsWith('full-sales-analysis-'));
 const dependencies:Record<string,string[]>={
  RUN_STARTED:['REQUEST_ACCEPTED'],EMOTION:['RUN_STARTED'],BASIC_INFO:['RUN_STARTED'],PYTHON_INTAKE:['RUN_STARTED'],
  EMOTION_BUSINESS_SAVED:['EMOTION','BASIC_INFO'],EMOTION_WRITEBACK_FAILED:['EMOTION','BASIC_INFO'],
  ANALYSIS_FROZEN:['EMOTION_BUSINESS_SAVED'],PURCHASE_INTENT:['ANALYSIS_FROZEN'],CONCERN:['ANALYSIS_FROZEN'],ROUND_SCORE:['ANALYSIS_FROZEN'],
  PYTHON_RECEPTION:replyContext?['PYTHON_INTAKE','EMOTION','BASIC_INFO','PURCHASE_INTENT','CONCERN','ROUND_SCORE']:
   directReply?['PYTHON_INTAKE']:fullAnalysis?['PYTHON_INTAKE','PURCHASE_INTENT','CONCERN','ROUND_SCORE']:[],
  REPLY_GENERATED:['PYTHON_RECEPTION'],REPLY_SUGGESTED:['REPLY_GENERATED'],
  FULL_ANALYSIS_BUSINESS_SAVED:['PYTHON_RECEPTION','PURCHASE_INTENT','CONCERN','ROUND_SCORE'],
  BUSINESS_REPLY_SYNCED:replyContext?['REPLY_GENERATED']:fullAnalysis?['FULL_ANALYSIS_BUSINESS_SAVED']:['REPLY_PERSISTED'],
  RECEPTION_DELIVERY_PENDING:replyContext?['BUSINESS_REPLY_SYNCED']:fullAnalysis?['FULL_ANALYSIS_BUSINESS_SAVED']:['REPLY_PERSISTED']
 };
 const edges:EventFlow['edges']=[],eventNodes=new Map(nodes.flatMap(node=>node.events.map(event=>[event.id,node] as const)));
 const reaches=(from:string,to:string,seen=new Set<string>()):boolean=>{
  if(from===to)return true;if(seen.has(from))return false;seen.add(from);
  return edges.some(edge=>edge.from===from&&reaches(edge.to,to,seen));
 };
 for(const node of nodes){
  const explicit=node.events.find(event=>Array.isArray(event.payload.depends_on_event_ids));
  const parents=explicit?(explicit.payload.depends_on_event_ids as unknown[]).flatMap(id=>typeof id==='string'&&eventNodes.has(id)?[eventNodes.get(id)!]:[]):
   (dependencies[kind(node.events[0])!]||[]).flatMap(type=>{
    const previous=nodes.filter(candidate=>candidate!==node&&kind(candidate.events[0])===type&&candidate.events[0].seq<node.events[0].seq).at(-1);
    return previous?[previous]:[];
   });
  for(const parent of parents){
   if(parent===node||edges.some(edge=>edge.from===parent.id&&edge.to===node.id)||reaches(node.id,parent.id))continue;
   edges.push({from:parent.id,to:node.id});
  }
 }
 return edges;
}
/** SDK events without attribution stay unassigned. */
export function buildEventFlow(items:HarnessEventRow[],request?:HarnessRequestSummary,collapsed:ReadonlySet<string>=new Set()):EventFlow{
 const first=items.find(row=>!request||row.request_id===request.request_id);
 const rows=chronologicalEvents(items.filter(row=>row.customer_id===first?.customer_id&&row.conversation_id===first?.conversation_id&&row.request_id===first?.request_id));
 const groups=new Map<string,HarnessEventRow[]>(),unassigned:HarnessEventRow[]=[];
 for(const row of rows){
  if(row.source==='python')continue;
  const key=kind(row);if(!key){unassigned.push(row);continue;}
  // Preserve separate attempts if a lifecycle starts again in this request.
  const prior=[...groups].reverse().find(([id])=>id.startsWith(key+':'));
  const id=!prior||row.type.endsWith('_STARTED')?`${key}:${row.seq}`:prior[0];
  groups.set(id,[...(groups.get(id)||[]),row]);
 }
 const nodes:EventFlowNode[]=[...groups].map(([id,events])=>({id,label:labels[kind(events[0])!]||events[0].type,events,status:state(events,request),duration:duration(events),children:[],level:0,column:0,x:0,y:0,width:200,height:80}));
 const childGroups=new Map<string,{parent:EventFlowNode;events:HarnessEventRow[]}>();
 for(const row of rows.filter(row=>row.source==='python')){
  const {node_id,parent_event_id,node_kind}=row.payload;
  const parent=typeof parent_event_id==='string'?nodes.find(node=>node.events.some(event=>event.id===parent_event_id&&['PYTHON_INTAKE_STARTED','PYTHON_RECEPTION_STARTED'].includes(event.type))):undefined;
  if(!parent||typeof node_id!=='string'||!node_id||!['agent','sop_step'].includes(String(node_kind))||
   !['PYTHON_AGENT_STARTED','PYTHON_AGENT_COMPLETED','PYTHON_AGENT_FAILED','SOP_STEP_STARTED','SOP_STEP_COMPLETED','SOP_STEP_FAILED'].includes(row.type)){
   unassigned.push(row);continue;
  }
  const key=JSON.stringify([parent.id,node_id,node_kind]);
  const group=childGroups.get(key)||{parent,events:[]};group.events.push(row);childGroups.set(key,group);
 }
 const childNames:Record<string,string>={reception_analysis:'接待分析 Agent',reception_reply:'接待回复 Agent',reception_reply_review:'回复审查 Agent',reception_reply_review_model:'审查模型',welcome_receipt:'欢迎语回执确认',six_field_intake:'六项信息采集'};
 for(const [key,{parent,events}] of childGroups){
  const payload=events[0].payload,name=String(payload.name||payload.node_id);
  parent.children.push({id:`python:${key}`,label:payload.node_kind==='sop_step'?`SOP · ${childNames[name]||name}`:childNames[name]||name,kind:payload.node_kind as 'agent'|'sop_step',events,status:state(events,request),duration:duration(events)});
 }
 const edges=dependencyEdges(nodes,rows),positioned=new Set<string>();
 while(positioned.size<nodes.length){
  const ready=nodes.filter(node=>!positioned.has(node.id)&&edges.filter(edge=>edge.to===node.id).every(edge=>positioned.has(edge.from)));
  if(!ready.length)break;
  for(const node of ready){
   node.level=Math.max(0,...edges.filter(edge=>edge.to===node.id).map(edge=>nodes.find(parent=>parent.id===edge.from)!.level+1));
   positioned.add(node.id);
  }
 }
 const levels=Array.from({length:Math.max(-1,...nodes.map(node=>node.level))+1},(_,level)=>nodes.filter(node=>node.level===level));
 const directReply=rows.some(row=>row.type==='RUN_STARTED'&&row.payload.workflow_version===directReplyWorkflow);
 const cardWidth=directReply?180:nodes.some(node=>node.children.length)?240:200,spacing=cardWidth+24;
 // Reserve a separate reception lane so its long edge cannot share the analysis fan-out.
 const lanes:Record<string,number>={EMOTION:0,BASIC_INFO:1,PYTHON_INTAKE:3,PYTHON_RECEPTION:3,
  EMOTION_BUSINESS_SAVED:.5,EMOTION_WRITEBACK_FAILED:.5,ANALYSIS_FROZEN:1,
  PURCHASE_INTENT:0,CONCERN:1,ROUND_SCORE:2};
 const width=Math.max(directReply?4*spacing+32:280,...levels.map(level=>level.length*spacing+32));
 let y=20;
 for(const level of levels){
  const parentCenters=new Map(level.flatMap(node=>{
   const parents=edges.filter(edge=>edge.to===node.id).map(edge=>nodes.find(parent=>parent.id===edge.from)!);
   return parents.length?[[node.id,parents.reduce((sum,parent)=>sum+parent.x+parent.width/2,0)/parents.length] as const]:[];
  }));
  // Keep unattached nodes in place; align each known branch with its already positioned parents.
  const connected=level.filter(node=>parentCenters.has(node.id)).sort((a,b)=>parentCenters.get(a.id)!-parentCenters.get(b.id)!);
  let connectedIndex=0;
  level.forEach((node,index)=>{if(parentCenters.has(node.id))level[index]=connected[connectedIndex++];});
  level.forEach((node,column)=>{node.column=column;node.width=cardWidth;node.height=80+(node.children.length?32+(!collapsed.has(node.id)?node.children.length*108+12:0):0);node.x=directReply&&kind(node.events[0])! in lanes?16+lanes[kind(node.events[0])!]*spacing:(width-level.length*spacing)/2+column*spacing+12;node.y=y;});
  y+=Math.max(...level.map(node=>node.height))+36;
 }
 return {nodes,edges,unassigned:chronologicalEvents(unassigned),width,height:levels.length?y-8:8};
}

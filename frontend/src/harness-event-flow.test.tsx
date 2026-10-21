import {fireEvent,render,screen} from '@testing-library/react';
import {describe,expect,it} from 'vitest';
import {buildEventFlow} from './harness-event-flow';
import type {HarnessEventRow,HarnessRequestSummary} from './harness-events';
import HarnessEventFlow from './components/HarnessEventFlow';
const event=(seq:number,type:string,source:'host'|'harness'|'python'='host'):HarnessEventRow=>({seq,id:`e${seq}`,type,source,created_at:new Date(Date.parse('2026-10-15T00:00:00Z')+seq*100).toISOString(),observed_at:'',request_id:'r1',customer_id:'a',conversation_id:'c',payload:{}});
const request:HarnessRequestSummary={request_id:'r1',created_at:'2026-10-15T00:00:00Z',completed_at:null,phase:'processing',through_seq:1,event_count:10};
describe('事件执行依赖',()=>{
 it('保存和同步的开始事件先显示运行中，真实结束到达后合并并计算耗时',()=>{
  const started=[event(1,'FULL_ANALYSIS_SAVE_STARTED'),event(3,'BUSINESS_REPLY_SYNC_STARTED')];
  const running=buildEventFlow(started,request);
  expect(running.nodes.map(node=>node.status)).toEqual(['running','running']);
  const finished=buildEventFlow([started[0],event(2,'FULL_ANALYSIS_BUSINESS_SAVED'),started[1],event(4,'BUSINESS_REPLY_SYNCED')],request);
  expect(finished.nodes.map(node=>[node.label,node.status,node.duration])).toEqual([
   ['分析结果回写','complete','0.1 秒'],['回复同步客户','complete','0.1 秒']]);
 });
 const rows=[event(1,'REQUEST_ACCEPTED'),event(2,'RUN_STARTED'),event(3,'EMOTION_STARTED'),event(4,'BASIC_INFO_STARTED'),event(5,'PYTHON_INTAKE_STARTED'),
  event(6,'MODEL_CALL_START','harness'),event(7,'TEXT_BLOCK_DELTA','harness'),event(8,'EMOTION_COMPLETED'),event(9,'BASIC_INFO_COMPLETED'),
  event(10,'BASIC_INFO_WRITEBACK_BLOCKED'),event(11,'EMOTION_BUSINESS_SAVED'),event(12,'PYTHON_INTAKE_COMPLETED'),event(13,'BUSINESS_REPLY_SYNCED')];
 it('按已知依赖保留分流、汇合和未归属的底层事件，不用时间补全缺失依赖',()=>{
  const flow=buildEventFlow([...rows].reverse(),request),find=(name:string)=>flow.nodes.find(row=>row.label===name)!;
  const emotion=find('情绪分析'),basic=find('基础信息提取'),intake=find('接待信息采集'),saved=find('情绪回写'),delivery=find('回复同步客户');
  expect(emotion.level).toBe(basic.level);expect(basic.level).toBe(intake.level);
  expect(new Set([emotion.column,basic.column,intake.column]).size).toBe(3);
  expect(flow.edges).toContainEqual({from:emotion.id,to:saved.id});
  expect(flow.edges).toContainEqual({from:basic.id,to:saved.id});
  expect(flow.edges).not.toContainEqual({from:intake.id,to:saved.id});
  expect(flow.edges.filter(edge=>edge.to===delivery.id)).toEqual([]);
  expect(emotion.duration).toBe('0.5 秒');expect(basic.status).toBe('blocked');expect(basic.duration).toBe('0.5 秒');
  expect(flow.unassigned.map(row=>row.seq)).toEqual([6,7]);
 });
 it('旧请求保留分析汇合，新请求从采集直接进入回复，完整回写仍等待两条分支',()=>{
  const chain=[event(1,'REQUEST_ACCEPTED'),event(2,'RUN_STARTED'),event(3,'PYTHON_INTAKE_STARTED'),event(4,'EMOTION_STARTED'),
   event(5,'BASIC_INFO_STARTED'),event(6,'PYTHON_INTAKE_COMPLETED'),event(7,'BASIC_INFO_COMPLETED'),event(8,'EMOTION_COMPLETED'),
   event(9,'EMOTION_BUSINESS_SAVED'),event(10,'ANALYSIS_FROZEN'),event(11,'PURCHASE_INTENT_STARTED'),event(12,'CONCERN_STARTED'),
   event(13,'ROUND_SCORE_STARTED'),event(14,'PURCHASE_INTENT_COMPLETED'),event(15,'CONCERN_COMPLETED'),event(16,'ROUND_SCORE_COMPLETED'),
   event(17,'PYTHON_RECEPTION_STARTED'),event(18,'PYTHON_RECEPTION_COMPLETED'),event(19,'FULL_ANALYSIS_BUSINESS_SAVED'),event(20,'BUSINESS_REPLY_SYNCED')];
  const assertDependencies=(flow:ReturnType<typeof buildEventFlow>,direct:boolean)=>{
   const find=(type:string)=>flow.nodes.find(node=>node.events[0].type===type)!;
   const incoming=(type:string)=>flow.edges.filter(edge=>edge.to===find(type).id).map(edge=>flow.nodes.find(node=>node.id===edge.from)!.events[0].type).sort();
   expect(incoming('PYTHON_RECEPTION_STARTED')).toEqual((direct?['PYTHON_INTAKE_STARTED']:['PYTHON_INTAKE_STARTED','PURCHASE_INTENT_STARTED','CONCERN_STARTED','ROUND_SCORE_STARTED']).sort());
   expect(incoming('EMOTION_BUSINESS_SAVED')).toEqual(['BASIC_INFO_STARTED','EMOTION_STARTED']);
   expect(incoming('FULL_ANALYSIS_BUSINESS_SAVED')).toEqual(['CONCERN_STARTED','PURCHASE_INTENT_STARTED','PYTHON_RECEPTION_STARTED','ROUND_SCORE_STARTED']);
   expect(incoming('BUSINESS_REPLY_SYNCED')).toEqual(['FULL_ANALYSIS_BUSINESS_SAVED']);
   if(direct)expect(find('PYTHON_RECEPTION_STARTED').level).toBe(find('PYTHON_INTAKE_STARTED').level+1);
  };
  assertDependencies(buildEventFlow(chain,request),false);
  assertDependencies(buildEventFlow(chain.map(row=>row.type==='RUN_STARTED'?{...row,payload:{workflow_version:'full-sales-analysis-v5-direct-sop-reply'}}:row),request),true);
 });
 it('新回复链路先读取全部因子，发送与分析保存没有先后依赖',()=>{
  const chain=[event(1,'RUN_STARTED'),event(2,'EMOTION_COMPLETED'),event(3,'BASIC_INFO_COMPLETED'),event(4,'PYTHON_INTAKE_COMPLETED'),
   event(5,'PURCHASE_INTENT_COMPLETED'),event(6,'CONCERN_COMPLETED'),event(7,'ROUND_SCORE_COMPLETED'),event(8,'PYTHON_RECEPTION_COMPLETED'),
   event(9,'REPLY_GENERATED'),event(10,'FULL_ANALYSIS_SAVE_STARTED'),event(11,'BUSINESS_REPLY_SYNC_STARTED'),event(12,'BUSINESS_REPLY_SYNCED'),event(13,'REPLY_SUGGESTED')];
  chain[0].payload={workflow_version:'full-sales-analysis-v7-reply-context'};
  const flow=buildEventFlow(chain,request),find=(type:string)=>flow.nodes.find(node=>node.events.some(row=>row.type===type))!;
  const incoming=(type:string)=>flow.edges.filter(edge=>edge.to===find(type).id).map(edge=>flow.nodes.find(node=>node.id===edge.from)!.events[0].type).sort();
  expect(incoming('PYTHON_RECEPTION_COMPLETED')).toEqual(['EMOTION_COMPLETED','BASIC_INFO_COMPLETED','PYTHON_INTAKE_COMPLETED','PURCHASE_INTENT_COMPLETED','CONCERN_COMPLETED','ROUND_SCORE_COMPLETED'].sort());
  expect(incoming('BUSINESS_REPLY_SYNC_STARTED')).toEqual(['REPLY_GENERATED']);
  expect(find('REPLY_GENERATED').status).toBe('complete');expect(find('REPLY_SUGGESTED').status).toBe('complete');
  expect(flow.edges.some(edge=>edge.from===find('FULL_ANALYSIS_SAVE_STARTED').id&&edge.to===find('BUSINESS_REPLY_SYNC_STARTED').id)).toBe(false);
 });
 it('展开与收起时回复使用独立通道，不进入三个分析节点的分叉区域',()=>{
  const rows=[event(1,'REQUEST_ACCEPTED'),{...event(2,'RUN_STARTED'),payload:{workflow_version:'full-sales-analysis-v5-direct-sop-reply'}},
   event(3,'PYTHON_INTAKE_STARTED'),event(4,'EMOTION_STARTED'),event(5,'BASIC_INFO_STARTED'),event(6,'PYTHON_INTAKE_COMPLETED'),
   event(7,'PYTHON_RECEPTION_STARTED'),event(8,'PYTHON_RECEPTION_COMPLETED'),event(9,'EMOTION_COMPLETED'),event(10,'BASIC_INFO_COMPLETED'),
   event(11,'EMOTION_BUSINESS_SAVED'),event(12,'ANALYSIS_FROZEN'),event(13,'PURCHASE_INTENT_STARTED'),event(14,'CONCERN_STARTED'),
   event(15,'ROUND_SCORE_STARTED'),event(16,'PURCHASE_INTENT_COMPLETED'),event(17,'CONCERN_COMPLETED'),event(18,'ROUND_SCORE_COMPLETED'),
   event(19,'FULL_ANALYSIS_BUSINESS_SAVED'),event(20,'BUSINESS_REPLY_SYNCED'),
   {...event(21,'PYTHON_AGENT_COMPLETED','python'),payload:{node_id:'intake',parent_event_id:'e3',node_kind:'agent',name:'reception_analysis',state:'completed'}},
   {...event(22,'PYTHON_AGENT_COMPLETED','python'),payload:{node_id:'reply',parent_event_id:'e7',node_kind:'agent',name:'reception_reply',state:'completed'}}];
  for(const collapsed of [new Set<string>(),new Set(['PYTHON_INTAKE:3','PYTHON_RECEPTION:7'])]){
   const flow=buildEventFlow(rows,request,collapsed),find=(label:string)=>flow.nodes.find(node=>node.label===label)!;
   const reply=find('接待回复'),intake=find('接待信息采集'),analysts=['购买意向分析','顾虑与意图分析','轮次评分'].map(find);
   expect(reply.x).toBe(intake.x);
   expect(reply.x).toBeGreaterThan(Math.max(...analysts.map(node=>node.x+node.width)));
   expect(flow.edges.filter(edge=>edge.from===reply.id).map(edge=>edge.to)).toEqual([find('分析结果回写').id]);
   expect(analysts.every(node=>flow.edges.filter(edge=>edge.to===node.id).every(edge=>edge.from===find('冻结分析快照').id))).toBe(true);
  }
 });
 it('显式依赖优先，保留空依赖；不按时序连接未知节点或跨到将来的重试',()=>{
  const flow=buildEventFlow([event(1,'RUN_STARTED'),event(2,'PYTHON_INTAKE_STARTED'),event(3,'PYTHON_INTAKE_COMPLETED'),
   {...event(4,'PYTHON_RECEPTION_STARTED'),payload:{depends_on_event_ids:['e3','missing',null]}},event(5,'UNKNOWN_HOST_EVENT'),
   {...event(6,'EMOTION_STARTED'),payload:{depends_on_event_ids:[]}},event(7,'PYTHON_INTAKE_STARTED'),event(8,'PYTHON_INTAKE_COMPLETED')],request);
  expect(flow.edges).toContainEqual({from:'PYTHON_INTAKE:2',to:'PYTHON_RECEPTION:4'});
  expect(flow.edges.some(edge=>edge.from==='PYTHON_INTAKE:7'&&edge.to==='PYTHON_RECEPTION:4')).toBe(false);
  expect(flow.edges.some(edge=>edge.to==='UNKNOWN_HOST_EVENT:5'||edge.from==='UNKNOWN_HOST_EVENT:5'||edge.to==='EMOTION:6')).toBe(false);
 });
 it('回复先开始时仍与采集保持同侧，避免时序造成分支交叉',()=>{
  const flow=buildEventFlow([event(1,'REQUEST_ACCEPTED'),{...event(2,'RUN_STARTED'),payload:{workflow_version:'full-sales-analysis-v5-direct-sop-reply'}},
   event(3,'EMOTION_STARTED'),event(4,'BASIC_INFO_STARTED'),event(5,'PYTHON_INTAKE_STARTED'),event(6,'PYTHON_INTAKE_COMPLETED'),
   event(7,'PYTHON_RECEPTION_STARTED'),event(8,'EMOTION_COMPLETED'),event(9,'BASIC_INFO_COMPLETED'),event(10,'EMOTION_BUSINESS_SAVED')],request);
  const reply=flow.nodes.find(node=>node.label==='接待回复')!,saved=flow.nodes.find(node=>node.label==='情绪回写')!;
  expect(reply.level).toBe(saved.level);
  expect(reply.x).toBeGreaterThan(saved.x);
  expect(flow.nodes.filter(node=>node.level===2).map(node=>node.label)).toEqual(['情绪分析','基础信息提取','接待信息采集']);
 });
 it('不跨客户或请求分组，不把缺失结束、失败或受限写成成功',()=>{
  const flow=buildEventFlow([event(1,'EMOTION_STARTED'),{...event(2,'EMOTION_COMPLETED'),request_id:'other'},
   {...event(3,'EMOTION_COMPLETED'),customer_id:'b'},event(4,'CONCERN_STARTED'),event(5,'CONCERN_FAILED')],{...request,phase:'visible'});
  expect(flow.nodes).toHaveLength(2);
  expect(flow.nodes[0]).toMatchObject({status:'unknown',duration:null});
  expect(flow.nodes[1].status).toBe('failed');
 });
 it('空候选显示无需回写，历史回写受限继续保留',()=>{
  const rows=[event(1,'BASIC_INFO_STARTED'),{...event(2,'BASIC_INFO_COMPLETED'),payload:{persistence_status:'no_changes'}}];
  expect(buildEventFlow(rows,request).nodes[0].status).toBe('no_changes');
  expect(buildEventFlow([...rows,event(3,'BASIC_INFO_WRITEBACK_BLOCKED')],request).nodes[0].status).toBe('blocked');
  render(<HarnessEventFlow items={rows} request={request} showDeltas={false}/>);
  expect(screen.getByText('无需回写')).toBeTruthy();
  expect(screen.queryByText('回写受限')).toBeNull();
 });
 it('保留同一节点的重复尝试，并处理取消和无效时间',()=>{
  const flow=buildEventFlow([event(1,'EMOTION_STARTED'),event(2,'EMOTION_COMPLETED'),event(3,'EMOTION_STARTED'),
   {...event(4,'EMOTION_COMPLETED'),created_at:'invalid'},event(5,'BASIC_INFO_STARTED')],{...request,phase:'cancelled'});
  expect(flow.nodes).toHaveLength(3);expect(flow.nodes[1].duration).toBeNull();expect(flow.nodes[2].status).toBe('cancelled');
  expect(buildEventFlow([],request).nodes).toEqual([]);
 });
 it('节点支持展开原事件、保留相邻间隔；底层增量仍受筛选控制',()=>{
  const {rerender}=render(<HarnessEventFlow items={rows} request={request} showDeltas={false}/>);
  fireEvent.click(screen.getByRole('button',{name:/基础信息提取/}));
  expect(screen.getByRole('region',{name:'节点事件详情'}).textContent).toContain('BASIC_INFO_WRITEBACK_BLOCKED');
  expect(screen.getAllByText('距上一事件 0.1 秒')).toHaveLength(3);
  fireEvent.click(screen.getByRole('button',{name:'返回流程'}));
  fireEvent.click(screen.getByRole('button',{name:/底层事件/}));
  expect(screen.getByText('MODEL_CALL_START')).toBeTruthy();expect(screen.queryByText('TEXT_BLOCK_DELTA')).toBeNull();
  rerender(<HarnessEventFlow items={rows} request={request} showDeltas/>);
  expect(screen.getByText('TEXT_BLOCK_DELTA')).toBeTruthy();
 });
});

describe('Python 内部节点',()=>{
 const python=(seq:number,type:string,nodeId:string,parentId:string,name:string,state:string,ms?:number):HarnessEventRow=>({
  ...event(seq,type,'python'),created_at:event(seq-100,type).created_at,payload:{node_id:nodeId,parent_event_id:parentId,
   node_kind:type.startsWith('SOP_')?'sop_step':'agent',name,state,...(ms===undefined?{}:{duration_ms:ms})}});
 const parent=event(2,'PYTHON_INTAKE_STARTED');
 const rows=[event(1,'RUN_STARTED'),parent,event(8,'PYTHON_INTAKE_COMPLETED'),{...event(9,'BUSINESS_REPLY_SYNCED'),payload:{depends_on_event_ids:['e8']}},
  python(103,'PYTHON_AGENT_STARTED','agent1',parent.id,'reception_analysis','running'),
  python(105,'PYTHON_AGENT_COMPLETED','agent1',parent.id,'reception_analysis','completed',250),
  python(106,'SOP_STEP_STARTED','step1',parent.id,'six_field_intake','running'),
  python(107,'SOP_STEP_COMPLETED','step1',parent.id,'six_field_intake','awaiting',125)];
 it('按真实时间读取历史回填，只归属精确父事件，不扩大顶层执行范围',()=>{
  const flow=buildEventFlow([...rows,python(110,'PYTHON_AGENT_FAILED','orphan','missing','reception_reply','failed')],{...request,phase:'visible'});
  const intake=flow.nodes.find(node=>node.label==='接待信息采集')!;
  expect(flow.nodes).toHaveLength(3);
  expect(intake.children).toHaveLength(2);
  expect(intake.children[0]).toMatchObject({label:'接待分析 Agent',status:'complete',duration:'0.25 秒'});
  expect(intake.children[1]).toMatchObject({label:'SOP · 六项信息采集',status:'awaiting',duration:'0.125 秒'});
  expect(flow.unassigned.map(row=>row.seq)).toEqual([110]);
  const delivery=flow.nodes.find(node=>node.label==='回复同步客户')!;
  expect(delivery.y).toBeGreaterThan(intake.y+intake.height);
  expect(flow.edges).toContainEqual({from:intake.id,to:delivery.id});
  const collapsed=buildEventFlow(rows,request,new Set([intake.id]));
  expect(collapsed.nodes.find(node=>node.id===intake.id)!.height).toBeLessThan(intake.height);
 });
 it('保留小于一毫秒的真实耗时，不舍入成零秒',()=>{
  const flow=buildEventFlow([parent,python(103,'SOP_STEP_STARTED','tiny',parent.id,'six_field_intake','running'),
   python(104,'SOP_STEP_COMPLETED','tiny',parent.id,'six_field_intake','awaiting',0.027)],request);
  expect(flow.nodes[0].children[0].duration).toBe('0.027 毫秒');
 });
 it('审查和模型仅在真实开始后出现，分别显示状态和耗时',()=>{
  const reply=event(2,'PYTHON_RECEPTION_STARTED');
  const review=python(103,'PYTHON_AGENT_STARTED','review',reply.id,'reception_reply_review','running');
  const model=python(104,'PYTHON_AGENT_STARTED','review-model',reply.id,'reception_reply_review_model','running');
  expect(buildEventFlow([reply],request).nodes[0].children).toEqual([]);
  const running=buildEventFlow([reply,review,model],request);
  expect(running.nodes).toHaveLength(1);
  expect(running.nodes[0].children.map(node=>({label:node.label,status:node.status,duration:node.duration}))).toEqual([
   {label:'回复审查 Agent',status:'running',duration:null},{label:'审查模型',status:'running',duration:null}]);
  const finished=[reply,review,model,
   python(105,'PYTHON_AGENT_COMPLETED','review-model',reply.id,'reception_reply_review_model','completed',200),
   python(106,'PYTHON_AGENT_COMPLETED','review',reply.id,'reception_reply_review','completed',400)];
  const flow=buildEventFlow(finished,request);
  expect(flow.nodes[0].children.map(node=>[node.label,node.status,node.duration])).toEqual([
   ['回复审查 Agent','complete','0.4 秒'],['审查模型','complete','0.2 秒']]);
  render(<HarnessEventFlow items={finished} request={request} showDeltas={false}/>);
  const group=screen.getByRole('group',{name:'接待回复内部节点'});
  expect(group.textContent).toContain('回复审查 Agent');expect(group.textContent).toContain('审查模型');
  fireEvent.click(screen.getByRole('button',{name:/Python Agent 回复审查 Agent/}));
  const detail=screen.getByRole('region',{name:'节点事件详情'});
  expect(detail.textContent).toContain('PYTHON_AGENT_COMPLETED');
  expect(detail.textContent).toContain('completed');
 });
 it('审查失败保持真实失败，后续回复同步可以独立完成',()=>{
  const reply=event(2,'PYTHON_RECEPTION_STARTED');
  const flow=buildEventFlow([reply,event(9,'PYTHON_RECEPTION_COMPLETED'),event(10,'BUSINESS_REPLY_SYNCED'),
   python(103,'PYTHON_AGENT_STARTED','review',reply.id,'reception_reply_review','running'),
   python(104,'PYTHON_AGENT_STARTED','review-model',reply.id,'reception_reply_review_model','running'),
   python(105,'PYTHON_AGENT_FAILED','review-model',reply.id,'reception_reply_review_model','failed',100),
   python(106,'PYTHON_AGENT_FAILED','review',reply.id,'reception_reply_review','failed',200)],{...request,phase:'visible'});
  expect(flow.nodes.find(node=>node.label==='接待回复')!.children.map(node=>node.status)).toEqual(['failed','failed']);
  expect(flow.nodes.find(node=>node.label==='回复同步客户')!.status).toBe('complete');
  expect(flow.unassigned).toEqual([]);
 });
 it('显示真实失败；仅有开始或结束状态缺失时不推断成功',()=>{
  const flow=buildEventFlow([parent,event(8,'PYTHON_INTAKE_COMPLETED'),
   python(103,'PYTHON_AGENT_STARTED','a',parent.id,'reception_analysis','running'),
   python(104,'PYTHON_AGENT_FAILED','a',parent.id,'reception_analysis','failed',100),
   python(105,'SOP_STEP_STARTED','s',parent.id,'ask','running'),
   python(106,'SOP_STEP_COMPLETED','unknown',parent.id,'unknown','')],{...request,phase:'visible'});
  expect(flow.nodes[0].children.map(node=>node.status)).toEqual(['failed','unknown','unknown']);
  expect(flow.nodes[0].children[1].duration).toBeNull();
 });
 it('默认展开，可收起且子节点点击保留 Python 原事件和状态详情',()=>{
  render(<HarnessEventFlow items={rows} request={{...request,phase:'visible'}} showDeltas={false}/>);
  const group=screen.getByRole('group',{name:'接待信息采集内部节点'});
  expect(group.textContent).toContain('待客户回复');
  expect(group.textContent).toContain('0.125 秒');
  fireEvent.click(screen.getByRole('button',{name:/Python Agent 接待分析 Agent/}));
  expect(screen.getByRole('region',{name:'节点事件详情'}).textContent).toContain('PYTHON_AGENT_COMPLETED');
  expect(screen.getAllByText('Python 事件')).toHaveLength(2);
  fireEvent.click(screen.getByRole('button',{name:'返回流程'}));
  fireEvent.click(screen.getByRole('button',{name:'收起接待信息采集内部节点'}));
  expect(screen.queryByRole('group',{name:'接待信息采集内部节点'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'展开接待信息采集内部节点'}));
  expect(screen.getByRole('group',{name:'接待信息采集内部节点'})).toBeTruthy();
 });
});

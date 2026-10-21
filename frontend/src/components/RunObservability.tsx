import {useEffect,useRef,useState} from 'react';
import {Button,Select,Tag} from 'antd';
import {api,type Config,type DebugData,type DebugRun,type Detail} from '../api';
import {useErrorMessage} from '../useErrorMessage';

const statuses:Record<string,string>={committed:'已提交',already_committed:'已提交',pending:'待提交',generated:'已生成',send_failed:'发送失败',waiting_for_customer:'等待补充',completed:'已完成',failed:'失败',unknown:'待核实',running:'处理中',collecting:'合并等待',queued:'排队中',batched:'已合并',response_ready:'待发送',uncommitted:'未提交',missing:'未记录',registered:'已登记',awaiting_receipt:'等待提交回执',pending_commit:'待提交'};
const actions:Record<string,string>={wait:'等待补充',social_reply:'简短回应',business_reply:'业务处理'};
const events:Record<string,string>={customer_message:'客户消息',first_reception:'首次接待',reception_changed:'接待切换',order_paid:'支付',order_refund:'退款',timer:'计时事件'};
const fields:Record<string,string>={preferred_name:'客户称呼',gender:'性别',age:'年龄',phone:'电话',diseases:'疾病'};
const json=(v:unknown)=>JSON.stringify(v??null,null,2);
const at=(v?:string)=>v?new Date(v).toLocaleString('zh-CN',{hour12:false}):'时间未记录';

function Status({status}:{status?:string}){return <Tag color={['committed','already_committed','completed'].includes(status||'')?'green':['failed','send_failed'].includes(status||'')?'red':'orange'}>{statuses[status||'']||status||'未记录'}</Tag>;}
function Raw({title,data}:{title:string;data:any}){return <details className="debug-raw"><summary>{title}</summary><pre>{json(data)}</pre></details>;}
function Block({title,children}:{title:string;children:React.ReactNode}){return <section className="debug-block"><h4>{title}</h4>{children}</section>;}
function ProfileChanges({run}:{run:DebugRun}){
 const before=run.profile_before||{};
 const candidate=run.profile_candidate;
 const after=run.profile_after;
 const proposed=after!==null&&after!==undefined?after:candidate;
 const keys=[...new Set([...Object.keys(before),...Object.keys(proposed||{})])].filter(key=>json(before[key])!==json(proposed?.[key]));
 return <>
  <p className="debug-meta">{after!==null&&after!==undefined?'本次提交后的档案已回读':'下列候选变化需以提交结果为准'}</p>
  {keys.length?keys.map(key=><div className="debug-change" key={key}><strong>{fields[key]||key}</strong><pre>{json(before[key])} → {json(proposed?.[key])}</pre></div>):<p className="debug-muted">未记录档案变化</p>}
  <Raw title="档案前后快照" data={{before,candidate,committed:after}}/>
 </>;
}

export default function RunObservability({detail,config}:{detail?:Detail;config?:Config}){
 const customerId=detail?.customer.id;
 const [data,setData]=useState<DebugData>();
 const [error,setError]=useState('');
 useErrorMessage(error);
 const [busy,setBusy]=useState(false);
 const [selected,setSelected]=useState('latest');
const [limit,setLimit]=useState(20);
 /** 运行详情默认折叠：折叠时不拉取 /debug（该接口按全量请求记录聚合，单次数秒），展开后才读取并轮询。 */
 const [open,setOpen]=useState(false);
 const currentId=useRef(customerId);
 currentId.current=customerId;
 useEffect(()=>{setData(undefined);setError('');setSelected('latest');setBusy(false);},[customerId]);
 useEffect(()=>{
  if(!customerId||!open) return;
  let stopped=false;
  async function refresh(){
   try{const result=await api<DebugData>(`/customers/${encodeURIComponent(customerId!)}/debug?limit=${limit}`);if(!stopped)setData(result);}
   catch(e:any){if(!stopped)setError(e.message);}
  }
  void refresh();
  // /debug 在 mock 侧是重查询（按全量请求记录聚合），展开后也按更长的间隔刷新。
  const interval=setInterval(refresh,15000);
  return()=>{stopped=true;clearInterval(interval);};
 },[customerId,limit,open]);
 async function older(){
  if(!data?.pagination.has_more||!customerId) return;
  setBusy(true);
  const next=Math.min(200,limit+50);
  try{const result=await api<DebugData>(`/customers/${encodeURIComponent(customerId)}/debug?limit=${next}`);if(currentId.current===customerId)setData(result);}
  catch(e:any){if(currentId.current===customerId)setError(e.message);}
  finally{if(currentId.current===customerId){setLimit(next);setBusy(false);}}
 }
 const live=data?.customer_id===customerId?data:undefined;
 // 销售回复是本地记录，没有 Dify 运行，不进入运行观测的选择列表。
 const jobs=detail?.jobs.filter(job=>job.status!=='batched'&&job.type!=='sales_reply')||[];
 const job=selected==='latest'?jobs.at(-1):jobs.find(item=>item.id===selected);
 useErrorMessage(job?.error||'');
 const run=live?.runs.find(item=>item.context_ref===job?.context_ref||item.request_id===job?.request_id);
 function runView(){
  const decision=run?.response_decision;
  const result=job?.result;
  const request:Record<string,any>|undefined=job?.payload?Object.fromEntries(Object.entries(job.payload).filter(([key])=>key!=='_vision_files')):undefined;
  return <>
   <Select aria-label="选择调试请求" className="debug-select" value={selected} onChange={setSelected} options={[{value:'latest',label:'最新请求（自动跟随）'},...jobs.slice().reverse().map(item=>({value:item.id,label:`${at(item.created_at)} · ${events[item.payload?.event_type]||item.type} · ${statuses[item.status]||item.status}`}))]}/>
   {job?<>
    <div className="debug-stats"><Status status={job.status}/><span>{events[job.payload?.event_type]||job.type}</span><span>合并消息 {job.batch_message_ids?.length??(job.type==='message'?1:0)} 条</span></div>
    <p className="debug-id">请求：{job.request_id||'尚未分配'}<br/>上下文：{job.context_ref||'尚未登记'}<br/>创建：{at(job.created_at)}<br/>更新：{at(job.updated_at)}</p>
    <Block title="传入 Dify"><p>接待称呼：<strong>{request?.username||'尚未记录'}</strong></p><div className="debug-text">{request?.query||job.batch_query||job.input?.query||'系统事件 / 无文字输入'}</div><Raw title="工作台业务输入 payload_json" data={request}/>{run&&<Raw title="Dify 登记的本轮输入" data={run.input}/>}</Block>
    <Block title="本轮响应判断"><p><strong>{actions[decision?.action]||'尚未读取到响应判断'}</strong>{decision?.intent?` · ${decision.intent}`:''}</p>{decision?.understood_meaning&&<p>{decision.understood_meaning}</p>}{decision?.reason&&<p>{decision.reason}</p>}<Raw title="判断证据与图片观察" data={decision}/></Block>
    <Block title="档案与业务分析">{run?<><ProfileChanges run={run}/><Raw title="语义分析结果与引用证据" data={run.analysis}/><Raw title="计分、规则命中与阶段路径" data={{score:run.score,stage:run.stage,route:run.route,trace:run.trace}}/></>:<p className="debug-muted">{live?'本页尚未读取到该次工作流记录。':'正在读取工作流记录…'}</p>}</Block>
    <Block title="回复、发送与提交"><p>业务提交：<Status status={run?.status||result?.status}/></p><p>模拟发送：{job.receipt?.send_status==='succeeded'?'成功':job.receipt?.send_status==='failed'?'失败':job.receipt?.send_status||'未发送或未记录'}</p><div className="debug-text">{run?.reply||job.reply||'本轮无回复文本'}</div><Raw title="发送回执与提交结果" data={{send_receipt:job.receipt,commit_receipt:run?.receipt}}/></Block>
    <Block title="运行追踪">{job.run_ids?.map(id=><p className="debug-id" key={id.id}><a href={`http://localhost:8080/app/${id.workflow==='main'?config?.main_app_id:config?.commit_app_id}/logs`} target="_blank" rel="noreferrer">{id.workflow==='main'?'接待流程日志':'提交流程日志'}</a><br/>{id.id}</p>)}<p className="debug-meta">节点耗时、模型用量与工具调用详情可用运行 ID 在 Dify 日志中查看。</p></Block>
   </>:<p className="debug-muted">发送消息或创建客户后，运行记录会显示在这里。</p>}
   {live?.pagination.has_more&&<Button size="small" onClick={older} loading={busy}>加载更早的工作流记录（已读取 {live.runs.length} / {live.pagination.total_runs}）</Button>}
   <Block title="当前待理解消息"><Raw title={`${live?.pending_response.length??detail?.pending_response?.length??0} 条待理解消息`} data={live?.pending_response??detail?.pending_response??[]}/></Block>
  </>;
 }
 return <details className="state-diagnostics" onToggle={event=>setOpen(event.currentTarget.open)}>
  <summary>业务记录与运行详情</summary>
  <div className="debug-dock">
   {!customerId?<p className="debug-muted">请选择客户</p>:<div className="debug-scroll">{runView()}</div>}
  </div>
 </details>;
}

import {useState} from 'react';
import {Button,Collapse,Modal,Tag} from 'antd';
import type {Detail} from '../api';

const number=(v:unknown)=>typeof v==='number'&&Number.isFinite(v)?v:undefined;
const signed=(v:number)=>`${v>0?'+':''}${v}`;
const json=(v:unknown)=>JSON.stringify(v??{},null,2);
function Trace({record}:{record:any}){
 const t=record.trace||{};
 const before=number(t.score_before);
 const after=number(t.score_after);
 return <div className="score-trace">
  <div className="score-equation">{before??'—'} → {after??'—'} 分 <strong>{before!==undefined&&after!==undefined?`（净变化 ${signed(after-before)}）`:''}</strong></div>
  <p className="muted">净变化以工具最终结果为准，包含阶段保底、封顶、扣分、退款重算及取整，不等同于规则分简单相加。</p>
  <dl><dt>客户原话</dt><dd>{t.raw_query||'系统事件，无客户原话'}</dd><dt>购买机会</dt><dd>{record.display?.opportunity_id||'未创建'}</dd><dt>规则版本</dt><dd>{t.rules_version||'未记录'}</dd><dt>请求 ID</dt><dd>{record.request_id}</dd></dl>
  <h4>规则计算结果</h4>
  {t.score_breakdown?.length?t.score_breakdown.map((e:any,i:number)=><div className="score-rule" key={i}><strong>{e.rule||'规则事件'}</strong>{number(e.amount)!==undefined&&<span>规则授予 {signed(e.amount)} 分</span>}{number(e.floor)!==undefined&&<span>阶段保底 {e.floor} 分</span>}<p>{e.evidence||e.reason||e.result||'业务系统事件'}</p>{e.order_id&&<small>订单：{e.order_id}</small>}</div>):<p className="muted">本轮无规则加分记录</p>}
  {t.round&&<p>计时变分：{signed(t.round.time_delta??0)} 分；行为扣分：{t.round.negative??0} 分</p>}
  <h4>额度变化</h4><pre>{json({before:t.quota_before,after:t.quota_after})}</pre>
  <h4>未计分与待核实</h4>{!t.skipped_events?.length&&!t.rejected_candidates?.length&&!t.pending?.length?<p className="muted">无</p>:<pre>{json({未计分:t.skipped_events||[],被拒候选:t.rejected_candidates||[],待核实:t.pending||[]})}</pre>}
  <details><summary>完整工具计算记录（JSON）</summary><pre>{json(t)}</pre></details>
 </div>;
}
export default function ScoreDetails({detail}:{detail?:Detail}){
 const [open,setOpen]=useState(false);
 const committed=Object.entries(detail?.state?.evaluations||{}).filter(([,r]:any)=>r.status==='committed').reverse() as [string,any][];
 const pending=detail?.pending?.result;
 const last=pending?.trace?pending:undefined;
 const score=number(detail?.display?.score);
 return <>
  <div className="score-debug-entry"><span>当前分数 <strong>{score??'—'}</strong>{score!==undefined?' / 100':''}</span><Button size="small" onClick={()=>setOpen(true)} disabled={!detail}>计分详情</Button></div>
  <Modal title={`${detail?.customer.name||'客户'} · 分数计算详情`} open={open} onCancel={()=>setOpen(false)} footer={null} width={780}>
   <div className="score-debug-summary"><strong>正式分数：{score??'尚未建立购买机会'}{score!==undefined?' / 100':''}</strong><p className="muted">当前机会：{detail?.display?.opportunity_id||'未创建'}。下方保留各机会的历史计算快照，最新记录在前。</p></div>
   {last&&<div className="score-pending"><h4>待提交结果 <Tag color="orange">尚未生效</Tag></h4><Trace record={{...last,display:last}}/></div>}
   {committed.length?<Collapse items={committed.map(([id,r],i)=>({key:id,label:<span>第 {committed.length-i} 次提交 · {r.trace?.score_before??'—'} → {r.trace?.score_after??'—'} 分 <Tag color="green">已提交</Tag></span>,children:<Trace record={r}/>}))}/>:<p className="muted">暂无已提交的计算记录</p>}
  </Modal>
 </>;
}

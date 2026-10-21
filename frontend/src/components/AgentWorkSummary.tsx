import {useId,useLayoutEffect,useRef,type ReactNode} from 'react';
import {Button,theme} from 'antd';
import {DownOutlined,UpOutlined} from '@ant-design/icons';
import {decisionStatusLabels,workRuntimeSteps,runtimeStepStatusLabels,type WorkSummary,type WorkSummaryEvidence,type WorkDecision} from '../work-summary';
import type {RuntimeProgress} from '../runtime-progress';

type Props={summary:WorkSummary|null;runtime?:RuntimeProgress|null;hasCustomerTurn:boolean;loading?:boolean;processing?:boolean;readError?:boolean;
 actions?:ReactNode;expanded?:boolean;onToggleExpanded?:()=>void;onRefresh?:()=>void;onLocateEvidence?:(evidence:WorkSummaryEvidence)=>void;canLocateEvidence?:(evidence:WorkSummaryEvidence)=>boolean};
const timeFormat=new Intl.DateTimeFormat('zh-CN',{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});

export default function AgentWorkSummary({summary,runtime,hasCustomerTurn,loading,processing,readError,actions,expanded=false,onToggleExpanded,onRefresh,onLocateEvidence,canLocateEvidence}:Props){
 const {token}=theme.useToken();
 const contentId=useId();
 const contentRef=useRef<HTMLDivElement>(null);
 useLayoutEffect(()=>{if(contentRef.current)contentRef.current.scrollTop=0;},[runtime?.binding.request_id||summary?.binding.request_id]);
 const steps=workRuntimeSteps(runtime||summary);
 const locate=(evidence:WorkSummaryEvidence)=>canLocateEvidence?.(evidence)&&onLocateEvidence
  ?<Button type="link" size="small" onClick={()=>onLocateEvidence(evidence)}>定位消息</Button>:null;
 const empty=readError?'运行动态读取失败':loading?'正在读取运行动态…':!hasCustomerTurn?'等待客户消息':processing?'正在分析本轮消息…':'本轮暂无分析记录';
 const hasDecisions=Boolean(summary?.decisions.length);
 const decision=(row:WorkDecision)=>summary?<div className="work-summary-row" key={row.id}><dt>{row.label}</dt><dd>
     <p className="work-summary-conclusion">{row.conclusion||decisionStatusLabels[row.status]}{row.conclusion&&row.status!=='completed'&&<span className={`work-summary-decision-status is-${row.status}`}>{decisionStatusLabels[row.status]}</span>}</p>
     {row.evidence.filter(evidence=>evidence.quote.trim()&&!summary.customer_message.includes(evidence.quote.trim())).map((evidence,index)=><p className="work-summary-basis" key={index}><span className="work-summary-caption">客户原话</span><span className="work-summary-quote">{evidence.quote}</span>{locate(evidence)}</p>)}
     {row.rule&&<p className="work-summary-basis"><span className="work-summary-caption">判断依据</span>{row.rule}</p>}
     {row.change&&<p className="work-summary-basis"><span className="work-summary-caption">本轮变化</span>{row.change}</p>}
    </dd></div>:null;
 return <section className="agent-work-summary" aria-label="AI运行动态" data-summary-request={runtime?.binding.request_id||summary?.binding.request_id}>
  <div className="agent-work-summary-header">
   <strong>AI运行动态</strong>
   <div className="agent-work-summary-actions">
    {readError&&onRefresh&&<Button type="link" size="small" onClick={onRefresh}>刷新动态</Button>}
    {actions}
    {onToggleExpanded&&<Button className="work-summary-expand" type="text" size="small" autoInsertSpace={false}
     styles={{root:{background:'transparent',color:token.colorTextSecondary,border:0,boxShadow:'none',transition:'none'}}}
     aria-label={expanded?'收起':'向上展开'} aria-expanded={expanded} aria-controls={contentId} onClick={onToggleExpanded}>
     <span className="work-summary-expand-icon" aria-hidden="true" style={{background:token.colorFillSecondary,color:token.colorText,borderRadius:token.borderRadiusSM}}>{expanded?<DownOutlined/>:<UpOutlined/>}</span>
     <span className="work-summary-expand-label">{expanded?'收起':'展开'}</span>
    </Button>}
   </div>
  </div>
  <ol className="work-runtime-steps" aria-label="本轮运行进度">
   {steps.map((step,index)=><li key={step.id} className={`work-runtime-step is-${step.status}`} data-stage={step.id} data-status={step.status}
    aria-label={`${step.label}：${runtimeStepStatusLabels[step.status]}`}
    aria-current={step.status==='running'?'step':undefined}>
    <span className="work-runtime-step-icon" aria-hidden="true">{step.status==='completed'?'✓':step.status==='failed'?'!':step.status==='stopped'?'−':index+1}</span>
    <div className="work-runtime-step-info"><strong>{step.label}</strong><span className="work-runtime-step-meta">
     {step.status!=='completed'&&<span>{runtimeStepStatusLabels[step.status]}</span>}{step.at&&<time dateTime={step.at}>{timeFormat.format(new Date(step.at))}</time>}
    </span></div>
    {index<steps.length-1&&<span className="work-runtime-step-connector" aria-hidden="true"/>}
   </li>)}
  </ol>
  <div id={contentId} ref={contentRef} className={`agent-work-summary-content${summary?'':' is-empty'}`} role="region" aria-label="本轮分析内容" tabIndex={0}>
   {summary?<dl className="work-summary-chain">
    <div className="work-summary-row is-customer"><dt>客户表达</dt><dd><span className="work-summary-quote">{summary.customer_message}</span>{locate({quote:summary.customer_message,message_key:summary.binding.through_message_key})}</dd></div>
    {summary.intent&&<div className="work-summary-row"><dt>当前意图</dt><dd>{summary.intent}</dd></div>}
    {!hasDecisions&&summary.summary.trim()&&<div className="work-summary-row"><dt>本轮判断</dt><dd>{summary.summary}</dd></div>}
    {summary.decisions.filter(row=>['purchase_intent','round_score'].includes(row.id)).map(decision)}
    {summary.reception&&<div className="work-summary-row"><dt>接待识别</dt><dd><p className="work-summary-conclusion">{summary.reception.conclusion}</p>
     {summary.reception.details.map((detail,index)=><p className="work-summary-basis" key={index}>{detail}</p>)}
     {summary.reception.evidence.filter(evidence=>evidence.quote.trim()&&!summary.customer_message.includes(evidence.quote.trim())).map((evidence,index)=><p className="work-summary-basis" key={index}><span className="work-summary-caption">客户原话</span><span className="work-summary-quote">{evidence.quote}</span>{locate(evidence)}</p>)}
    </dd></div>}
    {summary.action_suggestion&&<div className="work-summary-row is-suggestion"><dt>分析建议</dt><dd>{summary.action_suggestion}</dd></div>}
    {summary.reply_text&&<div className="work-summary-row is-reply"><dt>{summary.delivery_status==='confirmed'?'实际回复':'拟回复'}</dt><dd>{summary.reply_text}</dd></div>}
    {summary.decisions.filter(row=>!['purchase_intent','round_score'].includes(row.id)).map(decision)}
   </dl>:<p role="status" aria-live="polite">{empty}</p>}
  </div>
 </section>;
}

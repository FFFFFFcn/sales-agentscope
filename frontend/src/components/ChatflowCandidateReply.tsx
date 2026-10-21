import {useEffect,useState} from 'react';
import {candidateDeliveryParts,type CandidateDeliveryStatus,type ChatflowPreviewReport,type DeliveryPart} from '../chatflow-preview';
import DeliveredMessageContent from './DeliveredMessageContent';

export default function ChatflowCandidateReply({report,deliveryStatus='unsent'}:{report:ChatflowPreviewReport;deliveryStatus?:CandidateDeliveryStatus}){
 const parts=candidateDeliveryParts(report);
 const identity=`${report.customer_id}:${report.request_id}:${report.analysis_revision}`;
 const signature=JSON.stringify(parts);
 const [display,setDisplay]=useState<{identity:string;signature:string;parts:DeliveryPart[]}>({identity:'',signature:'',parts:[]});
 useEffect(()=>{
  let cancelled=false;
  let timer:number|undefined;
  const queue=JSON.parse(signature) as DeliveryPart[];
  setDisplay({identity,signature,parts:[]});
  function show(index:number){
   if(cancelled||index>=queue.length)return;
   timer=window.setTimeout(()=>{
    if(cancelled)return;
    setDisplay(current=>current.identity===identity&&current.signature===signature?
     {...current,parts:[...current.parts,queue[index]]}:current);
    show(index+1);
   },queue[index].delay_before_ms||0);
  }
  show(0);
  return()=>{cancelled=true;if(timer!==undefined)window.clearTimeout(timer);};
 },[identity,signature]);
 const visible=display.identity===identity&&display.signature===signature?display.parts:[];
 const title=deliveryStatus==='unsent'?'候选话术':'本轮话术';
 const status={unsent:'未发送',partial:'部分已发送',visible:'已送达 · 业务待同步',synced:'已发送 · 业务已同步'}[deliveryStatus];
 return <div className="candidate-reply" aria-label={`${title}（${status}）`} data-customer-id={report.customer_id} data-request-id={report.request_id}>
  <h4>{title} <span>{status}</span></h4>
  {deliveryStatus==='unsent'&&report.response_allowed===false&&<p className="candidate-reply-control">本轮暂停自动发送，请人工核对候选内容。</p>}
  {visible.map(part=><div className={`candidate-reply-part candidate-reply-${part.type}`} key={part.part_id} data-part-id={part.part_id}>
   <DeliveredMessageContent content={null} part={part} approvedUrls={[]}/>
  </div>)}
  {parts.length===0&&<p>暂无可展示的候选话术。</p>}
 </div>;
}

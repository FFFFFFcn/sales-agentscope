import {useState} from 'react';
import {Button,Checkbox,Empty,Modal,Segmented,Select,Tag,Timeline} from 'antd';
import type {ChatflowProgress} from '../activity-events';
import type {BusinessReplyProgress} from '../business-reply-state';
import type {CandidateDeliveryStatus,ChatflowPreviewReport} from '../chatflow-preview';
import {eventIntervals,isDeltaEvent,replyElapsed,useHarnessEvents} from '../harness-events';
import HarnessEventEntry,{logTime} from './HarnessEventEntry';
import HarnessEventFlow from './HarnessEventFlow';
import './harness-event-log.css';

type Props={open:boolean;onClose:()=>void;customerId:string;customerName?:string;conversationId?:string;
 receptionMode?:'ai'|'human';analysisStatus:string;readError?:string;
 reply?:BusinessReplyProgress['reply'];targetChatflow?:BusinessReplyProgress['target_chatflow'];
 events:(ChatflowProgress&{receivedAt:string})[];report:ChatflowPreviewReport|null;deliveryStatus?:CandidateDeliveryStatus};

export default function SystemOperationLogModal(props:Props){
 // A scoped child resets filters when a different customer or conversation is selected.
 return <Modal title={`事件日志${props.customerName?` · ${props.customerName}`:''}`} open={props.open}
  onCancel={props.onClose} footer={null} width={900} destroyOnHidden className="harness-event-modal" styles={{body:{maxHeight:'72vh',overflow:'hidden'}}}>
  <EventLog key={`${props.customerId}:${props.conversationId||''}:${props.open}`} {...props}/>
 </Modal>;
}
function EventLog(props:Props){
 const [requestId,setRequestId]=useState('');
 const [showDeltas,setShowDeltas]=useState(false);
 const [view,setView]=useState('flow');
 const data=useHarnessEvents(props.open,props.customerId,props.conversationId,requestId);
 const visible=data.items.filter(row=>showDeltas||!isDeltaEvent(row.type));
 const hidden=data.items.length-visible.length;
 const intervals=eventIntervals(data.items);
 const activeRequestId=requestId||data.items[0]?.request_id||data.requests[0]?.request_id;
 const activeRequest=data.requests.find(row=>row.request_id===activeRequestId);
 const elapsed=replyElapsed(activeRequest,data.items);
 const diseaseElapsed=elapsed&&'operation' in elapsed&&elapsed.operation==='disease';
 const elapsedLabel=diseaseElapsed?'疾病保存耗时':activeRequest?.phase==='suggested'?'建议生成耗时':'回复整体耗时';
 if(!props.customerId)return <Empty description="请选择客户查看事件"/>;
 if(!props.conversationId)return <p role="status">正在读取客户会话…</p>;
 if(!data.available)return <Empty description={data.reason||'暂无操作日志'}/>;
 return <div className="harness-event-log">
  <div className="harness-event-scope"><Tag>客户 {props.customerId}</Tag><Tag>会话 {props.conversationId}</Tag></div>
  <div className="harness-event-toolbar">
   <label htmlFor="harness-event-request">请求</label>
   <Select id="harness-event-request" aria-label="选择请求" value={requestId} onChange={setRequestId}
    options={[{value:'',label:'最新请求'},...data.requests.map(row=>({value:row.request_id,label:`${logTime(row.created_at)} · ${row.request_id}`}))]}
    className="harness-event-request-select"/>
   <Checkbox checked={showDeltas} onChange={event=>setShowDeltas(event.target.checked)}>显示增量事件</Checkbox>
   <Button onClick={data.refresh} loading={data.loading}>刷新</Button>
  </div>
  {data.loaded&&elapsed&&<div className="harness-reply-elapsed" role="status" aria-label={elapsedLabel}>
   <strong>{requestId?'本次':'最新'}{elapsedLabel}</strong>
   <span>{diseaseElapsed?`${elapsed.state==='failed'?'保存失败':'保存完成'}${elapsed.seconds===null?'':` · 耗时 ${elapsed.seconds} 秒`}`:elapsed.state==='complete'?(elapsed.seconds===null?'时间记录不完整':`${elapsed.seconds} 秒`):
    `${elapsed.state==='running'?'处理中':elapsed.state==='failed'?'回复失败':'已取消'}${elapsed.seconds===null?'':` · 已耗时 ${elapsed.seconds} 秒`}`}</span>
   <small>{diseaseElapsed?'疾病保存及业务回读':activeRequest?.phase==='suggested'?'请求接收 → 销售建议生成':'请求接收 → 回复同步完成'}</small>
  </div>}
  {activeRequestId&&<div className="harness-active-request">请求编号 <code>{activeRequestId}</code></div>}
  {data.error&&<div role="alert" className="harness-event-error">事件日志读取失败：{data.error}</div>}
  {data.loaded&&<p className="harness-event-count">已读取 {data.items.length} 条{data.total>data.items.length?` / 共 ${data.total} 条`:''} · 显示 {visible.length} 条{hidden>0?` · 已隐藏 ${hidden} 条增量事件`:''}</p>}
  {data.loading&&!data.loaded&&<p role="status">正在读取事件…</p>}
  {!data.error&&data.loaded&&!data.items.length&&<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="该请求暂无已采集的事件"/>}
  {!data.error&&data.loaded&&!data.history_available_from&&<p className="harness-event-count">启用采集后的事件可回读。</p>}
  {data.items.length>0&&!visible.length&&<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="当前筛选下没有事件"/>}
  {data.items.length>0&&<Segmented className="harness-event-view" aria-label="日志视图" value={view} onChange={setView}
   options={[{label:'流程分支',value:'flow'},{label:'事件列表',value:'list'}]}/>}
  <div className={`harness-event-scroll${view==='flow'?' is-flow':''}`} role="region" aria-label={view==='flow'?'事件流程':'事件列表'} tabIndex={0}>
   {data.items.length>0&&(view==='flow'?<HarnessEventFlow key={activeRequestId} items={data.items} request={activeRequest} showDeltas={showDeltas}/>:<Timeline className="harness-event-list" items={visible.map(row=>({key:row.seq,
    color:['RUN_FAILED','SERVER_INTERRUPTED'].includes(row.type)?'red':row.type==='BUSINESS_REPLY_SYNCED'?'green':row.source==='harness'?'blue':'gray',
    content:<HarnessEventEntry row={row} interval={intervals.get(row.seq)}/>
   }))}/>)}
  </div>
 </div>;
}

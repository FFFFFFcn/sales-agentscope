import {Collapse,Tag} from 'antd';
import {harnessEventName,safeEventPayload,type HarnessEventRow} from '../harness-events';
export const logTime=(value:string)=>new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false});
export default function HarnessEventEntry({row,interval}:{row:HarnessEventRow;interval?:string}){
 return <article className="harness-event-entry">
  <div className="harness-event-heading"><span className="harness-event-seq">#{row.seq}</span><strong>{harnessEventName(row.type)}</strong>
   <Tag color={row.source==='harness'?'blue':row.source==='python'?'purple':'default'}>{row.source==='harness'?'Harness 事件':row.source==='python'?'Python 事件':'应用事件'}</Tag>
   {interval&&<span className="harness-event-interval">{interval}</span>}
   <time dateTime={row.created_at}>{logTime(row.created_at)}</time></div>
  <code className="harness-event-type">{row.type}</code>
  <div className="harness-event-ids">
   {typeof row.payload.tool_name==='string'&&<span>工具 <code>{row.payload.tool_name}</code></span>}
   {typeof row.payload.model_name==='string'&&<span>模型 <code>{row.payload.model_name}</code></span>}
   {typeof row.payload.state==='string'&&<span>结果 <code>{row.payload.state}</code></span>}
  </div>
  <Collapse ghost size="small" className="harness-event-details" items={[{key:'details',label:'事件详情',children:<pre>{JSON.stringify({seq:row.seq,id:row.id,created_at:row.created_at,observed_at:row.observed_at,source:row.source,type:row.type,
   request_id:row.request_id,customer_id:row.customer_id,conversation_id:row.conversation_id,reply_id:row.reply_id,block_id:row.block_id,
   tool_call_id:row.tool_call_id,agent_source:row.agent_source,payload:safeEventPayload(row)},null,2)}</pre>}]}/>
 </article>;
}

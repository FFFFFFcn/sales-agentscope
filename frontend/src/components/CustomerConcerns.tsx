import {useState} from 'react';
import {Button,Collapse,Modal} from 'antd';

type ConcernEvidence = {status?:'open'|'resolved';evidence?:string;message_id?:string;updated_at?:string;occurred_at?:string};
export type CustomerConcern = ConcernEvidence & {
 concern_id:string;taxonomy_version:string;category:string;topic:string;status:'open'|'resolved';history?:ConcernEvidence[];
};
const categories=[['C','认知风险'],['T','信任风险'],['S','安全风险'],['E','经济风险'],['H','习惯风险'],['F','效果风险']] as const;

export function isCurrentConcern(value:unknown):value is CustomerConcern {
 if(!value||typeof value!=='object') return false;
 const concern=value as CustomerConcern;
 return concern.taxonomy_version==='skin-concerns-v1'
  &&/^[CTSEHF]0[1-3]$/.test(concern.concern_id)
  &&typeof concern.topic==='string'&&!!concern.topic.trim()
  &&['open','resolved'].includes(concern.status);
}
export function openConcerns(concerns:unknown):CustomerConcern[] {
 return (Array.isArray(concerns)?concerns:[]).filter(isCurrentConcern).filter(item=>item.status==='open');
}
function evidenceTime(item:ConcernEvidence){
 const raw=item.updated_at||item.occurred_at;
 if(!raw) return null;
 const parsed=new Date(raw);
 return Number.isNaN(parsed.getTime())?null:<time dateTime={raw}>{parsed.toLocaleString('zh-CN')}</time>;
}

export default function CustomerConcerns({concerns}:{concerns?:unknown}){
 const [selectedId,setSelectedId]=useState<string>();
 const current=(Array.isArray(concerns)?concerns:[]).filter(isCurrentConcern);
 const open=current.filter(item=>item.status==='open');
 const resolved=current.filter(item=>item.status==='resolved');
 const selected=current.find(item=>item.concern_id===selectedId);
 const history=selected&&Array.isArray(selected.history)?selected.history.filter(item=>
  item&&typeof item.evidence==='string'&&!!item.evidence.trim()
  &&!(item.evidence===selected.evidence&&item.message_id===selected.message_id&&item.status===selected.status)
 ).slice().reverse():[];

 function groups(items:CustomerConcern[]){
  return categories.map(([prefix])=>{
   const group=items.filter(item=>item.concern_id.startsWith(prefix)).sort((a,b)=>a.concern_id.localeCompare(b.concern_id));
   return group.length?<div className="concern-group" key={prefix}>
    <div className="concern-tags">{group.map(item=><Button
     key={item.concern_id} size="small" className={`concern-tag ${item.status}`}
     aria-haspopup="dialog" aria-label={`${item.topic}，${item.status==='resolved'?'已解决':'未解决'}，查看原话依据`}
     onClick={()=>setSelectedId(item.concern_id)}
    >{item.topic}</Button>)}</div>
   </div>:null;
  });
 }
 function evidence(item:ConcernEvidence,label:string){
  return <div className="concern-evidence-item">
   <div className="concern-evidence-heading"><strong>{label}</strong><span>{item.status==='resolved'?'已解决':'未解决'}</span></div>
   <blockquote>{item.evidence||'暂无原话依据'}</blockquote>
   <div className="concern-evidence-meta">{evidenceTime(item)}{item.message_id&&<span>消息：{item.message_id}</span>}</div>
  </div>;
 }
 return <><button className="customer-concerns" onClick={()=>setSelectedId(open[0]?.concern_id||current[0]?.concern_id)}>
  {open.length?open.map(item=>item.topic).join('、'):resolved.length?'当前顾虑均已解决':'待了解'}
 </button>
 <Modal title="客户顾虑依据" open={!!selected} onCancel={()=>setSelectedId(undefined)}
  footer={<Button onClick={()=>setSelectedId(undefined)}>关闭</Button>} destroyOnHidden>
  {selected?<div className="concern-evidence">
   <p className="concern-evidence-topic"><span>{categories.find(([prefix])=>selected.concern_id.startsWith(prefix))?.[1]}</span><strong>{selected.topic}</strong></p>
   {evidence(selected,'最近原话')}
   {!!history.length&&<Collapse ghost items={[{key:'history',label:`历史依据（${history.length}）`,children:history.map((item,index)=><div key={`${item.message_id||''}-${index}`}>{evidence(item,'客户原话')}</div>)}]}/>}
  </div>:<div className="concern-evidence">
   {current.length?<Collapse ghost defaultActiveKey={['resolved']} items={[{key:'resolved',label:`已解决（${resolved.length}）`,children:groups(resolved)}]}/>:<p className="muted">客户尚未表达可归档的顾虑。</p>}
  </div>}
 </Modal>
 </>;
}

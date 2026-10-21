import {useState} from 'react';
import {Button,Modal,Tag} from 'antd';
import {buildEventFlow,flowStatusLabels,type FlowStatus} from '../harness-event-flow';
import {eventIntervals,isDeltaEvent,type HarnessEventRow,type HarnessRequestSummary} from '../harness-events';
import HarnessEventEntry from './HarnessEventEntry';
const colors:Record<FlowStatus,string>={complete:'success',running:'processing',failed:'error',blocked:'warning',cancelled:'default',unknown:'default',awaiting:'warning',skipped:'default',no_changes:'default'};
export default function HarnessEventFlow({items,request,showDeltas}:{items:HarnessEventRow[];request?:HarnessRequestSummary;showDeltas:boolean}){
 const [collapsed,setCollapsed]=useState<Set<string>>(()=>new Set());
 const flow=buildEventFlow(items,request,collapsed);
 const [selected,setSelected]=useState('');
 const node=[...flow.nodes,...flow.nodes.flatMap(node=>node.children)].find(node=>node.id===selected);
 const rows=(selected==='unassigned'?flow.unassigned:node?.events||[]).filter(row=>showDeltas||!isDeltaEvent(row.type));
 const intervals=eventIntervals(items);
 return <div className="harness-flow">
  <div className="harness-flow-caption"><span>连线表示执行依赖；未记录依赖的节点单独展示。</span><span>选择节点查看明细</span></div>
  <div className="harness-flow-canvas" role="region" aria-label="节点流转图" tabIndex={0}>
   {flow.nodes.length>0&&<div className="harness-flow-diagram" style={{width:flow.width,height:flow.height}}>
    <svg className="harness-flow-edges" width={flow.width} height={flow.height} aria-hidden="true">
     {flow.edges.map(edge=>{
      const from=flow.nodes.find(node=>node.id===edge.from)!,to=flow.nodes.find(node=>node.id===edge.to)!;
      const x1=from.x+from.width/2,y1=from.y+from.height,x2=to.x+to.width/2,y2=to.y;
      // Long edges stay in their lane until the actual destination join.
      const middle=to.y-18;
      return <g key={`${edge.from}-${edge.to}`}><path d={`M${x1},${y1} V${middle} H${x2} V${y2-5}`}/><path d={`M${x2-3},${y2-9} L${x2},${y2-5} L${x2+3},${y2-9}`}/></g>;
     })}
    </svg>
    {flow.nodes.map(parent=><div key={parent.id} className={`harness-flow-node is-${parent.status}${selected===parent.id?' is-selected':''}`}
     style={{left:parent.x,top:parent.y,width:parent.width,height:parent.height}}>
     <button type="button" className="harness-flow-node-main" aria-pressed={selected===parent.id} onClick={()=>setSelected(parent.id)}>
      <span className="harness-flow-node-title">{parent.label}<span className="harness-flow-node-seq">#{parent.events[0].seq}</span></span>
      <span className="harness-flow-node-meta"><Tag color={colors[parent.status]}>{flowStatusLabels[parent.status]}</Tag><span>{parent.duration||`${parent.events.length} 条事件`}</span></span>
     </button>
     {parent.children.length>0&&<>
      <Button type="text" size="small" className="harness-flow-expand" aria-expanded={!collapsed.has(parent.id)}
       aria-label={`${collapsed.has(parent.id)?'展开':'收起'}${parent.label}内部节点`}
       onClick={()=>setCollapsed(previous=>{const next=new Set(previous);if(next.has(parent.id))next.delete(parent.id);else next.add(parent.id);return next;})}>
       {collapsed.has(parent.id)?'展开':'收起'}内部节点 · {parent.children.length}
      </Button>
      {!collapsed.has(parent.id)&&<div className="harness-flow-children" role="group" aria-label={`${parent.label}内部节点`}>
       {parent.children.map(child=><button key={child.id} type="button" className={`harness-flow-child is-${child.status}`}
        aria-pressed={selected===child.id} onClick={()=>setSelected(child.id)}>
        <span className="harness-flow-child-kind">{child.kind==='agent'?'Python Agent':'SOP 步骤'}</span>
        <span className="harness-flow-node-title">{child.label}</span>
        <span className="harness-flow-node-meta"><Tag color={colors[child.status]}>{flowStatusLabels[child.status]}</Tag><span>{child.duration||'耗时未记录'}</span></span>
       </button>)}
      </div>}
     </>}
    </div>)}
   </div>}
  </div>
  {flow.unassigned.length>0&&<Button className="harness-flow-unassigned" type="dashed" block onClick={()=>setSelected('unassigned')} aria-pressed={selected==='unassigned'}>底层事件 · {flow.unassigned.length} 条（未标注节点归属）</Button>}
  <Modal title={`${node?.label||'底层事件'} · 事件详情`} open={!!selected&&(!!node||selected==='unassigned')}
   onCancel={()=>setSelected('')} footer={<Button onClick={()=>setSelected('')}>返回流程</Button>} width={720} destroyOnHidden
   className="harness-event-modal harness-flow-detail-modal" styles={{body:{maxHeight:'60vh',overflow:'auto'}}}>
   <section aria-label="节点事件详情">
    {rows.length?rows.map(row=><HarnessEventEntry key={row.seq} row={row} interval={intervals.get(row.seq)}/>):<p>当前筛选下没有事件</p>}
   </section>
  </Modal>
 </div>;
}

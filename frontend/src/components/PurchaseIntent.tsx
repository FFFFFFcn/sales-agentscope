import {useState} from 'react';
import {Button,Modal} from 'antd';
import type {PurchaseIntentData} from '../api';
import {metricTier} from '../view-model';

/** Metric block keeps the Sketch panel layout; the reading opens the scoring detail. */
export default function PurchaseIntent({metric}:{metric?:PurchaseIntentData}){
 const [open,setOpen]=useState(false);
 const scored=typeof metric?.score==='number'&&Number.isFinite(metric.score);
 const percent=scored?Math.max(0,Math.min(100,metric!.score!)):metric?.status==='paid'?100:0;
 const label=`${percent}%`;
 const tier=metricTier(percent)||'low';
 return <>
  <button type="button" className={`metric metric-${tier} metric-action`} aria-label={`购买意向度 ${label}，查看评分详情`} aria-haspopup="dialog" onClick={()=>setOpen(true)}>
   <span className="metric-icon" aria-hidden="true"><img src={`${import.meta.env.BASE_URL}sales-panel/purchase.png`} alt=""/></span>
   <span className="metric-title">购买意向度</span>
   <span className="metric-reading"><strong>{label}</strong></span>
  </button>
  <Modal title="购买意向度详情" open={open} onCancel={()=>setOpen(false)} footer={<Button onClick={()=>setOpen(false)}>关闭</Button>} destroyOnHidden>
   <div className="purchase-intent-details">
    <p className="purchase-intent-summary"><strong>{label}</strong><span>{metric?.label||'待了解'} · {percent} / 100 分</span></p>
    <p>{metric?.reason||'尚无有效购买相关证据，客户表达需求后更新。'}</p>
    {!!metric?.components.length&&<dl className="purchase-intent-components">{metric.components.map((item,index)=><div key={`${item.key}-${index}`}>
     <dt><strong>{item.label}</strong><span>{item.points>0?'+':''}{item.points} 分</span></dt>
     <dd>{item.evidence||'暂无有效证据'}{item.occurred_at&&<time dateTime={item.occurred_at}>{new Date(item.occurred_at).toLocaleString('zh-CN')}</time>}</dd>
    </div>)}</dl>}
    <div className="purchase-intent-rules"><p>购买意向评分：80 分展示为 80%。</p><p>购买表达 0–60、决策明确 0–20、时间明确 0–20、未解决顾虑最多扣 20。</p><p>按客户、商品和当前购买机会评分，总分限制在 0–100 分。</p><p>暂缓、放弃、暂停评估或暂无有效证据时显示 0%；已核实成交显示 100%。</p></div>
    {metric?.updated_at&&<p className="muted">更新时间：{new Date(metric.updated_at).toLocaleString('zh-CN')}</p>}
   </div>
  </Modal>
 </>;
}

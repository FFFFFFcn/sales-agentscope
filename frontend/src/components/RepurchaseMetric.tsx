import {useState} from 'react';
import {Button,Modal} from 'antd';
import type {RepurchaseMetricData} from '../api';
import {repurchaseTier,repurchaseValue} from '../view-model';

const dateLabel=(value:string)=>new Date(value).toLocaleString('zh-CN');
const positionNames:Record<string,string>={early:'尚未到期',due:'临近到期',overdue:'已经逾期',before_cycle:'尚未到期',near_cycle:'临近到期',after_cycle:'已经逾期'};
export default function RepurchaseMetric({metric,productName,hasCustomer=true}:{metric?:RepurchaseMetricData;productName?:string;hasCustomer?:boolean}){
 const [open,setOpen]=useState(false);
 const calculated=typeof metric?.percent==='number'&&Number.isFinite(metric.percent);
 const label=repurchaseValue(metric);
 const features=metric?.features;
 const synthetic=metric?.source_kind==='synthetic'||metric?.status==='demo';
 const tier=repurchaseTier(metric);
 const windowText=metric?.window_days?`未来 ${metric.window_days} 天再次购买`:'预测窗口待配置';
 const statusText=metric?.label||(hasCustomer?'数据不足':'待选择客户');
 return <>
  <button type="button" className={`metric metric-action ${tier?`metric-${tier}`:'metric-empty'}`} aria-label={`预计复购率 ${calculated?`${label}${synthetic?'（演示数据）':''}`:'暂无有效估计'}，查看计算详情`} aria-haspopup="dialog" onClick={()=>setOpen(true)}>
   <span className="metric-icon" aria-hidden="true"><img src={`${import.meta.env.BASE_URL}sales-panel/repurchase.png`} alt=""/></span>
   <span className="metric-title">预计复购率</span>
   <span className="metric-reading"><strong>{label}</strong>{calculated&&synthetic&&<small className="metric-demo">{'演示'}</small>}</span>
  </button>
  <Modal title="预计复购率详情" open={open} onCancel={()=>setOpen(false)} footer={<Button onClick={()=>setOpen(false)}>关闭</Button>} destroyOnHidden>
   <div className="purchase-intent-details">
    <p className="purchase-intent-summary"><strong>{label}</strong><span>{windowText}</span></p>
    <p><strong>{statusText}</strong>{calculated?` · ${metric!.percent} / 100 分`:''}</p>
    {synthetic&&<p><strong>演示数据估计</strong></p>}
    {metric?.context_note&&<p>{metric.context_note}</p>}
    <p>目标商品：{productName||'当前目标商品'}；按当前客户与该商品计算。</p>
    <p>{metric?.reason||(hasCustomer?'尚未取得复购预测数据。':'选择客户后查看复购预测。')}</p>
    {!!metric?.missing?.length&&<div className="purchase-intent-rules"><strong>待补齐信息</strong><ul>{metric.missing.map((item,index)=><li key={index}>{item}</li>)}</ul></div>}
    {features&&<dl className="purchase-intent-components">
     <div><dt><strong>有效购买次数</strong><span>{features.purchase_count??'未知'}</span></dt></div>
     <div><dt><strong>距上次购买</strong><span>{features.days_since_purchase==null?'未知':`${features.days_since_purchase} 天`}</span></dt></div>
     <div><dt><strong>预计补货周期</strong><span>{metric?.cycle_days==null?'待配置':`${metric.cycle_days} 天`}</span></dt></div>
     <div><dt><strong>周期位置</strong><span>{features.cycle_position?(positionNames[features.cycle_position]||features.cycle_position):'未知'}</span></dt></div>
    </dl>}
    {metric&&<div className="purchase-intent-rules">
     <p>相似历史样本：{metric.sample_count} 人；窗口内复购：{metric.repurchase_count} 人。</p>
     <p>基准样本：{metric.baseline_count} 人；基准复购率：{metric.baseline_rate==null?'数据不足':`${Number((metric.baseline_rate*100).toFixed(2))}%`}。</p>
     <p>平滑参数 k：{metric.smoothing_k??'待配置'}；匹配范围：{metric.match_level||'暂无可用样本'}。</p>
     <p>计算规则：（相似样本复购人数 + k × 基准复购率）÷（相似样本人数 + k）。</p>
     {metric.formula&&<p style={{overflowWrap:'anywhere'}}>本次计算：{metric.formula}</p>}
    </div>}
    {metric&&<div className="muted" style={{overflowWrap:'anywhere'}}>
     <p>数据来源：{metric.source||'尚未接入'}</p>
     <p>数据截止：{metric.data_as_of?dateLabel(metric.data_as_of):'暂无'}</p>
     <p>数据版本：{metric.dataset_version||'暂无'}</p>
     <p>计算版本：{metric.rules_version||'暂无'}</p>
     {metric.updated_at&&<p>更新时间：{dateLabel(metric.updated_at)}</p>}
    </div>}
   </div>
  </Modal>
 </>;
}

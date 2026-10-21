import {Button,DatePicker,Select} from 'antd';
import dayjs from 'dayjs';
import type {CustomerCreateDraft,CreateOrder} from '../customer-create-form';
export default function CustomerCreateOrderFields({value,onChange,disabled}:{value:CustomerCreateDraft;onChange:(value:CustomerCreateDraft)=>void;disabled:boolean}){
 const update=(index:number,patch:Partial<CreateOrder>)=>onChange({...value,repurchase_orders:value.repurchase_orders.map((row,i)=>i===index?{...row,...patch}:row)});
 const date=(label:string,value:string|undefined,change:(value:string|undefined)=>void,required=false)=><div className="form-field"><label>{label}{required?' *':''}</label><DatePicker disabled={disabled} aria-label={label} aria-required={required} showTime format="YYYY-MM-DD HH:mm:ss" value={value?dayjs(value):null} onChange={next=>change(next?.toISOString())}/></div>;
 return <>
  <h4>首购订单</h4>
  <div className="customer-create-grid">
   {date('首购支付时间',value.first_paid_at,first_paid_at=>onChange({...value,first_paid_at}),true)}
   {date('首购收货时间',value.first_received_at,first_received_at=>onChange({...value,first_received_at}),true)}
  </div>
  {value.repurchase_orders.map((row,index)=><section key={index} className="customer-create-order">
   <div className="customer-create-order-heading"><h4>复购订单 {index+1}</h4><Button disabled={disabled} type="text" danger onClick={()=>onChange({...value,repurchase_orders:value.repurchase_orders.filter((_,i)=>i!==index)})}>删除订单 {index+1}</Button></div>
   <div className="customer-create-grid">
    {date(`复购 ${index+1} 支付时间`,row.paid_at,paid_at=>update(index,{paid_at}),true)}
    {date(`复购 ${index+1} 收货时间`,row.received_at,received_at=>update(index,{received_at}))}
   </div>
   <div className="form-field"><label>订单状态</label><Select disabled={disabled} aria-label={`复购 ${index+1} 订单状态`} value={row.status} onChange={status=>update(index,{status})} options={[{value:'VALID_PAID',label:'有效已支付'},{value:'REFUNDED_INVALID',label:'已退款／失效'}]}/></div>
  </section>)}
  <Button disabled={disabled||value.repurchase_orders.length>=100} onClick={()=>onChange({...value,repurchase_orders:[...value.repurchase_orders,{status:'VALID_PAID'}]})}>添加复购订单</Button>
 </>;
}

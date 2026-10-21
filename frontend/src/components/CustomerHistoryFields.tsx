import {Button,DatePicker,Select} from 'antd';
import dayjs from 'dayjs';
import 'dayjs/locale/zh-cn';
dayjs.locale('zh-cn');

export type HistoryInput={historical_orders:{paid_at?:string;signed_at?:string;status:string}[]};
export const emptyHistory=():HistoryInput=>({historical_orders:[{status:'paid'}]});

export default function CustomerHistoryFields({value,onChange}:{value:HistoryInput;onChange:(v:HistoryInput)=>void}){
 const update=(index:number,field:string,next:string|undefined)=>onChange({...value,historical_orders:value.historical_orders.map((row,i)=>i===index?{...row,[field]:next}:row)});
 return <div>
  {value.historical_orders.map((row,index)=><div key={index} className="form-field history-order">
   <label>{index===0?'首购订单':'复购订单 '+index} · 支付时间</label>
   <DatePicker aria-required="true" aria-label={index===0?'首购支付时间':`复购 ${index} 支付时间`} style={{width:'100%',marginBottom:8}} showTime format="YYYY-MM-DD HH:mm:ss" value={row.paid_at?dayjs(row.paid_at):null} onChange={d=>update(index,'paid_at',d?.toISOString())}/>
   <label>签收时间</label>
   <DatePicker aria-required={row.status==='paid'} aria-label={index===0?'首购订单签收时间':`复购 ${index} 订单签收时间`} style={{width:'100%',marginBottom:8}} showTime format="YYYY-MM-DD HH:mm:ss" value={row.signed_at?dayjs(row.signed_at):null} onChange={d=>update(index,'signed_at',d?.toISOString())}/>
   <Select aria-label={`订单 ${index+1} 状态`} style={{width:160}} disabled={index===0} value={row.status} onChange={v=>update(index,'status',v)} options={[{value:'paid',label:'有效已支付'},{value:'refunded',label:'已退款／失效'}]}/>
   {index>0&&<Button type="text" danger onClick={()=>onChange({...value,historical_orders:value.historical_orders.filter((_,i)=>i!==index)})}>删除</Button>}
  </div>)}
  <Button disabled={value.historical_orders.length>=101} onClick={()=>onChange({...value,historical_orders:[...value.historical_orders,{status:'paid'}]})}>添加复购订单</Button>
  <p className="form-hint">订单编号自动生成。签收时间用于计算当前周期可用天数；已退款／失效订单不计入有效购买，签收时间可不填。</p>
 </div>;
}

type Order={order_id?:string|null;order_status?:string|null;paid_at?:string|null;received_at?:string|null;
 products:{product_id?:string|null}[]};
type Target={products:{product_id:string}[]};
export type TargetOrderUsage={days:number|null;label:string;orderId:string|null;receivedAt:string|null};

/** Order facts come from the business API; elapsed 24-hour periods round upward. */
export function targetOrderUsage(target:Target|null|undefined,orders:Order[]|null|undefined,now=Date.now()):TargetOrderUsage{
 const result=(label:string,order?:Order,days:number|null=null):TargetOrderUsage=>({days,label,
  orderId:order?.order_id??null,receivedAt:order?.received_at??null});
 if(!target?.products.length)return result('暂无复购目标');
 if(!Array.isArray(orders))return result('订单信息待读取');
 if(!orders.length)return result('未下单');
 const ids=new Set(target.products.map(product=>product.product_id));
 const matching=orders.filter(order=>!['REFUNDED','REFUNDED_INVALID','CANCELLED','CANCELED'].includes((order.order_status||'').toUpperCase())&&
  order.products.some(product=>product.product_id&&ids.has(product.product_id)));
 if(!matching.length)return result('暂无匹配订单');
 // An undated matching order prevents determining which order is newest.
 if(!Number.isFinite(now)||matching.some(order=>!order.paid_at||!Number.isFinite(Date.parse(order.paid_at))))return result('订单时间待核实');
 const latest=[...matching].sort((a,b)=>Date.parse(b.paid_at!)-Date.parse(a.paid_at!))[0];
 if(Date.parse(latest.paid_at!)>now)return result('订单时间待核实',latest);
 if(!latest.received_at)return result('收货时间待了解',latest);
 const received=Date.parse(latest.received_at);
 if(!Number.isFinite(received)||received>now)return result('收货时间待核实',latest);
 const days=Math.ceil((now-received)/86_400_000);
 return result(`已使用 ${days} 天`,latest,days);
}

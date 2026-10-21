import type {CustomerCreateOptions} from './api';
export type CreateOrder={paid_at?:string;received_at?:string;status:'VALID_PAID'|'REFUNDED_INVALID'};
export type CustomerCreateDraft={nickname:string;scenario:'new'|'repurchase'|'outside_cycle';user_source:string;
 repurchase_target_id:string;product_id:string;first_paid_at?:string;first_received_at?:string;repurchase_orders:CreateOrder[]};
export function emptyCreateDraft():CustomerCreateDraft{return {nickname:'',scenario:'new',user_source:'',repurchase_target_id:'',product_id:'',repurchase_orders:[]};}
export function restoreCreateDraft(body:Record<string,unknown>|null):CustomerCreateDraft{
 const draft=emptyCreateDraft();if(!body)return draft;
 const target=body.target_product as Record<string,unknown>|undefined;
 return {...draft,nickname:String(body.nickname??body.username??''),scenario:(body.scenario||'new') as CustomerCreateDraft['scenario'],
  user_source:String(body.user_source??''),repurchase_target_id:String(body.repurchase_target_id||target?.repurchase_target_id||''),product_id:String(body.product_id||target?.product_id||''),
  first_paid_at:target?.first_paid_at as string|undefined,first_received_at:target?.first_received_at as string|undefined,
  repurchase_orders:Array.isArray(body.repurchase_orders)?body.repurchase_orders as CreateOrder[]:[]};
}
export function buildCustomerCreateBody(draft:CustomerCreateDraft,options:CustomerCreateOptions|undefined,requestId:string,now=Date.now()){
 const nickname=draft.nickname.trim(),source=draft.user_source.trim();
 if(!nickname||/[\r\n]/.test(nickname)||Array.from(nickname).length>128)throw new Error('请填写单行客户昵称（最多 128 个字符）');
 if(!source||Array.from(source).length>32)throw new Error('请填写用户来源（最多 32 个字符）');
 if(options&&!options.sources.some(row=>row.value===source))throw new Error('请选择有效的用户来源');
 if(!['new','repurchase','outside_cycle'].includes(draft.scenario))throw new Error('请选择进线场景');
 const body:Record<string,unknown>={request_id:requestId,username:nickname,nickname,scenario:draft.scenario,user_source:source};
 const target=options?.targets.find(row=>row.repurchase_target_id===draft.repurchase_target_id);
 const product=target?.products.find(row=>row.product_id===draft.product_id);
 if(!target||!product)throw new Error('请选择有效的目标商品');
 if(draft.scenario==='new')return {...body,repurchase_target_id:target.repurchase_target_id,product_id:product.product_id};
 const validate=(paid?:string,received?:string,first=false)=>{
  if(!paid||!Number.isFinite(Date.parse(paid))||first&&(!received||!Number.isFinite(Date.parse(received))))throw new Error(first?'请填写首购支付时间和收货时间':'请填写复购支付时间');
  if(Date.parse(paid)>now||received&&Date.parse(received)>now)throw new Error('订单时间不能晚于当前时间');
  if(received&&(!Number.isFinite(Date.parse(received))||Date.parse(received)<Date.parse(paid)))throw new Error('收货时间不能早于支付时间');
 };
 validate(draft.first_paid_at,draft.first_received_at,true);
 if(draft.repurchase_orders.length>100)throw new Error('最多添加 100 笔复购订单');
 for(const order of draft.repurchase_orders){
  if(!['VALID_PAID','REFUNDED_INVALID'].includes(order.status))throw new Error('请选择有效的订单状态');
  validate(order.paid_at,order.received_at);
  if(Date.parse(order.paid_at!)<Date.parse(draft.first_paid_at!))throw new Error('复购支付时间不能早于首购支付时间');
 }
 return {...body,repurchase_target_id:target.repurchase_target_id,product_id:product.product_id,
  target_product:{repurchase_target_id:target.repurchase_target_id,product_id:product.product_id,name:product.name,first_paid_at:draft.first_paid_at,first_received_at:draft.first_received_at},
  repurchase_orders:draft.repurchase_orders.map(row=>({...row,received_at:row.received_at||null}))};
}

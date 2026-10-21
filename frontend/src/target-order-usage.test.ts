import {expect,it} from 'vitest';
import {targetOrderUsage} from './target-order-usage';
const now=Date.parse('2026-10-14T04:00:00Z');
const target={products:[{product_id:'a'},{product_id:'b'}]};
const order=(id:string,paid:string,received:string|null,product='a')=>({order_id:id,order_status:'paid',paid_at:paid,received_at:received,products:[{product_id:product}]});
it('匹配目标商品，选择最新支付订单并向上取整，不取商品最长使用天数',()=>{
 const result=targetOrderUsage(target,[order('old','2026-10-01T00:00:00Z','2026-10-02T00:00:00Z'),
  order('latest','2026-10-12T00:00:00Z','2026-10-13T03:00:00Z','b'),
  order('other','2026-10-14T01:00:00Z','2026-10-14T02:00:00Z','other')],now);
 expect(result).toMatchObject({orderId:'latest',days:2,label:'已使用 2 天'});
});
it('不足一天为一天，整一天不多加，刚收货为零',()=>{
 for(const [received,days] of [['2026-10-14T03:59:59Z',1],['2026-10-13T04:00:00Z',1],['2026-10-14T04:00:00Z',0]] as const)
  expect(targetOrderUsage(target,[order('a','2026-10-12T00:00:00Z',received)],now).days).toBe(days);
});
it('最新订单未收货时不回退旧订单',()=>{
 expect(targetOrderUsage(target,[order('old','2026-10-01T00:00:00Z','2026-10-02T00:00:00Z'),
  order('new','2026-10-12T00:00:00Z',null)],now)).toMatchObject({orderId:'new',days:null,label:'收货时间待了解'});
});
it('退款订单和无关商品不计入，缺失与异常数据不编造天数',()=>{
 expect(targetOrderUsage(target,[{...order('refund','2026-10-12T00:00:00Z','2026-10-13T00:00:00Z'),order_status:'REFUNDED'}],now).label).toBe('暂无匹配订单');
 expect(targetOrderUsage(target,[],now).label).toBe('未下单');
 expect(targetOrderUsage(target,null,now).label).toBe('订单信息待读取');
 expect(targetOrderUsage(null,[],now).label).toBe('暂无复购目标');
 expect(targetOrderUsage(target,[order('x','invalid',null)],now).label).toBe('订单时间待核实');
 expect(targetOrderUsage(target,[order('x','2026-10-12T00:00:00Z','2026-10-15T00:00:00Z')],now).label).toBe('收货时间待核实');
});

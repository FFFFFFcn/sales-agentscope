import {describe,expect,it} from 'vitest';
import type {Config,Detail} from './api';
import {
 actionSuggestion,ageText,date,filterCustomers,genderText,initialScoreOf,intentText,metricTier,previewOf,
 productRows,progressOf,purchaseIdentityOf,repurchaseTier,repurchaseValue,
 stageIndexFromScore,stageIndexOf,usedDaysFrom,
} from './view-model';

const config:Config={batch_wait_seconds:4,main_app_id:'main',commit_app_id:'commit',model:'deepseek-flash',
 product:{id:'mock-product-a',name:'地奈德软膏',spec:'每盒10袋',cycle_days:14},
 scenarios:[{id:'new',name:'首次咨询',description:''}]};
const detail=(overrides:Partial<Detail>={}):Detail=>({
 customer:{id:'wb-1',name:'小林',username:'小林',scenario:'new',created_at:'2026-09-21T10:00:00+08:00',clock:'2026-09-21T10:00:00+08:00',reception:'ai'},
 state:{products:{'mock-product-a':{current_opportunity_id:'op-1',opportunities:{'op-1':{initial_score:61}}}}},
 history:[],messages:[],jobs:[],pending:null,display:{},orders:[],
 ...overrides,
});

describe('阶段与进度映射',()=>{
 it('Lv1–Lv5 对应五阶段文案',()=>{
  expect(stageIndexOf('Lv1')).toBe(0);
  expect(stageIndexOf('Lv4')).toBe(3);
  expect(stageIndexOf('Lv5')).toBe(4);
  expect(stageIndexOf(undefined)).toBe(-1);
  expect(stageIndexOf('Lv9')).toBe(-1);
 });
 it('进度取 progress_percent，其次取 score，缺失为 0',()=>{
  expect(progressOf({progress_percent:61,score:61})).toBe(61);
  expect(progressOf({score:81})).toBe(81);
  expect(progressOf({score:140})).toBe(100);
  expect(progressOf(undefined)).toBe(0);
 });
 it('初始层级来自当前机会的 initial_score',()=>{
  expect(initialScoreOf(detail(),config)).toBe(61);
  expect(stageIndexFromScore(initialScoreOf(detail(),config))).toBe(3);
  expect(stageIndexFromScore(undefined)).toBe(-1);
 });
 it('关注期（0 分）也算初始层级，只有缺值才是 -1',()=>{
  const fresh=detail();
  (fresh.state!.products['mock-product-a'].opportunities['op-1'] as any).initial_score=0;
  expect(initialScoreOf(fresh,config)).toBe(0);
  expect(stageIndexFromScore(0)).toBe(0);
  expect(stageIndexFromScore(undefined)).toBe(-1);
 });
 it.each([[20.5,0],[21,1],[40.5,1],[41,2],[59.5,2],[60.5,2],[61,3],[80.5,3],[81,4]])
 ('轮次分数 %s 按精确门槛显示等级 %s，不先四舍五入',(score,index)=>{
  expect(stageIndexFromScore(score)).toBe(index);
 });
});

describe('指标分档',()=>{
 it('购买意向度与复购率沿用 40 / 70 阈值',()=>{
  expect(metricTier(30)).toBe('low');
  expect(metricTier(58)).toBe('medium');
  expect(metricTier(80)).toBe('high');
  expect(metricTier(null)).toBeUndefined();
 });
 it('复购率没有有效估计时显示占位符',()=>{
  expect(repurchaseValue({percent:72})).toBe('72%');
  expect(repurchaseValue({percent:null})).toBe('-');
  expect(repurchaseValue(undefined)).toBe('-');
  expect(repurchaseTier({percent:72})).toBe('high');
  expect(repurchaseTier({percent:null})).toBeUndefined();
 });
});

describe('档案与意图展示',()=>{
 it('缺失字段显示未知而不是 0 值',()=>{
  expect(genderText({})).toBe('未知');
  expect(ageText({age:''})).toBe('未知');
  expect(ageText({age:35})).toBe('35 岁');
 });
 it('意图与动作建议有兜底文案',()=>{
  expect(intentText({need:'repurchase'})).toBe('再次购买');
  expect(intentText('unknown_key')).toBe('unknown_key');
  expect(actionSuggestion(undefined)).toBe('暂无建议');
  expect(actionSuggestion({suggestion:'核对库存'})).toBe('核对库存');
 });
 it('购买身份来自已提交订单数',()=>{
  expect(purchaseIdentityOf({purchase_identity:{kind:'first',repurchase_count:0}})).toBe('私域首购');
  expect(purchaseIdentityOf({purchase_identity:{kind:'repeat',repurchase_count:2}})).toBe('私域复购（2次）');
  expect(purchaseIdentityOf({})).toBeNull();
 });
});

describe('复购目标商品',()=>{
 it('单商品时只显示目标商品行并带使用窗口',()=>{
  const rows=productRows(detail({display:{product_usage:{used_days:4.6,remaining_days:9,window:{code:'early',name:'提前介入期'}}}}),config);
  expect(rows).toHaveLength(1);
  expect(rows[0]).toMatchObject({name:'地奈德软膏',spec:'每盒10袋',usage:'已使用 4 天',window:'预计可用 9 天',windowCode:'early'});
 });
 it('多笔有效订单时按订单归集出错行',()=>{
  const rows=productRows(detail({orders:[{id:'o1',opportunity_id:'op-1',status:'paid'},{id:'o2',opportunity_id:'op-1',status:'paid'},{id:'o3',opportunity_id:'op-1',status:'refunded'}]}),config);
  expect(rows).toHaveLength(2);
  expect(rows[1]).toMatchObject({name:'历史有效订单 2 笔'});
 });
 it('有签收时间时按自然日计算，不再用后端满 24 小时的 used_days',()=>{
  const received=new Date(Date.now()-2*86_400_000).toISOString();
  const rows=productRows(detail({display:{product_usage:{received_at:received,used_days:0.4,remaining_days:9,window:{code:'early',name:'提前介入期'}}}}),config);
  expect(rows[0]).toMatchObject({usage:'已使用 2 天'});
 });
 it('没有客户数据时返回空列表而不是报错',()=>{
  expect(productRows(undefined,config)).toEqual([]);
  expect(productRows(detail(),undefined)).toEqual([]);
 });
});

describe('客户列表筛选',()=>{
 const customers=[
  {id:'wb-1',username:'小林',stage:'Lv4',reception:'ai' as const,created_at:'2026-09-21T10:00:00+08:00'},
  {id:'wb-2',username:'张女士',stage:'Lv2',reception:'human' as const,created_at:'2026-08-01T10:00:00+08:00'},
 ];
 const now=new Date('2026-09-21T12:00:00+08:00').getTime();
 it('按微信名、阶段、接待状态与添加时间筛选',()=>{
  expect(filterCustomers(customers,{query:'小林',now})).toHaveLength(1);
  expect(filterCustomers(customers,{query:'wb-2',now})).toHaveLength(0);
  expect(filterCustomers(customers,{stage:'Lv2',now})[0].id).toBe('wb-2');
  expect(filterCustomers(customers,{reception:'human',now})[0].id).toBe('wb-2');
  expect(filterCustomers(customers,{days:7,now})[0].id).toBe('wb-1');
  expect(filterCustomers(customers,{now})).toHaveLength(2);
 });
 it('本地演示装饰字段不参与筛选',()=>{
  const decorated=[{...customers[0],unread:5},{...customers[1],unread:0}];
  expect(filterCustomers(decorated,{now}).map(item=>item.id)).toEqual(['wb-1','wb-2']);
  expect(previewOf({})).toBe('等待开始会话');
  expect(previewOf({last_message:{content:'',role:'user'}})).toBe('[图片]');
 });
});

describe('日期展示',()=>{
 it('按 yyyy-mm-dd 输出，缺值仍为待了解',()=>{
  expect(date('2026-09-22T06:26:05.202092+00:00')).toBe('2026-09-22');
  expect(date('2026-01-05T12:00:00+08:00')).toBe('2026-01-05');
  expect(date(undefined)).toBe('待了解');
 });
});

describe('已使用天数',()=>{
 it('按自然日计算今天日期与签收时间的差值',()=>{
  const now=new Date('2026-09-22T10:00:00+08:00');
  expect(usedDaysFrom('2026-09-21T17:09:00+08:00',now)).toBe(1);
  expect(usedDaysFrom('2026-09-05T10:00:00+08:00',now)).toBe(17);
 });
 it('同一天为 0 天，跨日按日期而不是满 24 小时进位',()=>{
  expect(usedDaysFrom('2026-09-22T23:30:00+08:00',new Date('2026-09-22T09:00:00+08:00'))).toBe(0);
  expect(usedDaysFrom('2026-09-21T23:30:00+08:00',new Date('2026-09-22T00:30:00+08:00'))).toBe(1);
 });
 it('缺少或非法签收时间时为 null',()=>{
  expect(usedDaysFrom(null)).toBe(null);
  expect(usedDaysFrom(undefined)).toBe(null);
  expect(usedDaysFrom('not-a-date')).toBe(null);
 });
});

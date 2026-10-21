import {expect,it} from 'vitest';
import {buildCustomerCreateBody,emptyCreateDraft,restoreCreateDraft,type CustomerCreateDraft} from './customer-create-form';
const options={sources:[{value:'其他',label:'其他'},{value:'赛灵引流',label:'赛灵引流'}],targets:[{repurchase_target_id:'T',name:'目标',products:[{product_id:'P',name:'商品',specification:'盒'}],diseases:[]}]};
const now=Date.parse('2026-10-14T00:00:00Z');
const draft=():CustomerCreateDraft=>({...emptyCreateDraft(),nickname:' 小王 ',scenario:'repurchase',user_source:'赛灵引流',repurchase_target_id:'T',product_id:'P',first_paid_at:'2026-10-01T00:00:00Z',first_received_at:'2026-10-02T00:00:00Z',repurchase_orders:[{paid_at:'2026-10-10T00:00:00Z',received_at:'2026-10-11T00:00:00Z',status:'VALID_PAID'},{paid_at:'2026-10-12T00:00:00Z',status:'REFUNDED_INVALID'}]});
it('历史客户提交目标商品、首购时间和多笔复购的严格接口字段',()=>{
 const body=buildCustomerCreateBody(draft(),options,'request',now);
 expect(body).toMatchObject({username:'小王',nickname:'小王',scenario:'repurchase',user_source:'赛灵引流',repurchase_target_id:'T',product_id:'P',
 target_product:{repurchase_target_id:'T',product_id:'P',name:'商品',first_paid_at:'2026-10-01T00:00:00Z',first_received_at:'2026-10-02T00:00:00Z'},
 repurchase_orders:[{paid_at:'2026-10-10T00:00:00Z',received_at:'2026-10-11T00:00:00Z',status:'VALID_PAID'},{paid_at:'2026-10-12T00:00:00Z',received_at:null,status:'REFUNDED_INVALID'}]});
});
it('首次咨询不携带切换场景前的历史订单',()=>{
 expect(buildCustomerCreateBody({...draft(),scenario:'new'},options,'r',now)).toEqual({request_id:'r',username:'小王',nickname:'小王',scenario:'new',user_source:'赛灵引流',repurchase_target_id:'T',product_id:'P'});
});
it('无效目标、缺失日期、时间倒置或未来时间不能提交',()=>{
 for(const patch of [{repurchase_target_id:'other'},{first_paid_at:undefined},{first_received_at:undefined},{first_received_at:'2026-09-30T00:00:00Z'},{first_received_at:'2099-01-01T00:00:00Z'},
 {repurchase_orders:[{paid_at:'2026-09-30T00:00:00Z',status:'VALID_PAID' as const}]}])expect(()=>buildCustomerCreateBody({...draft(),...patch},options,'r',now)).toThrow();
});
it('恢复已保存的扩展订单草稿，兼容原只有username的请求',()=>{
 const original=buildCustomerCreateBody(draft(),options,'r',now);
 expect(restoreCreateDraft(original)).toMatchObject({nickname:'小王',repurchase_target_id:'T',product_id:'P',first_received_at:'2026-10-02T00:00:00Z'});
 expect(restoreCreateDraft({username:'旧客户'}).nickname).toBe('旧客户');
});

it('首次咨询也校验目标商品，不要求订单日期',()=>{
 const value={...emptyCreateDraft(),nickname:'新客户',user_source:'其他',repurchase_target_id:'T',product_id:'P'};
 expect(buildCustomerCreateBody(value,options,'new',now)).toMatchObject({repurchase_target_id:'T',product_id:'P'});
 expect(()=>buildCustomerCreateBody({...value,product_id:'missing'},options,'new',now)).toThrow('请选择有效的目标商品');
 expect(()=>buildCustomerCreateBody(value,undefined,'new',now)).toThrow();
});

it('配置短信来源后，将选项值直接写入创建 JSON',()=>{
 expect(emptyCreateDraft().user_source).toBe('');
 const value={...draft(),scenario:'new' as const,user_source:'短信'};
 const configuredOptions={...options,sources:[{value:'短信',label:'短信'}]};
 expect(buildCustomerCreateBody(value,configuredOptions,'r',now)).toMatchObject({user_source:'短信'});
 expect(()=>buildCustomerCreateBody({...value,user_source:'其他'},configuredOptions,'r',now)).toThrow('请选择有效的用户来源');
 expect(()=>buildCustomerCreateBody({...value,user_source:''},configuredOptions,'r',now)).toThrow('请填写用户来源');
});

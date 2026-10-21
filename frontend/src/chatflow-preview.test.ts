import {describe,it,expect} from 'vitest';
import {candidateDeliveryParts,candidateDeliveryStatus,candidateValue,deliveredMessageBlock,miniProgramCodes,verifiedPreviewReport} from './chatflow-preview';
import type {BusinessReplyLifecycle} from './business-reply-state';

const scope={customerId:'133',conversationId:'business-29',latestCustomerSeq:4,profileId:'301',profileVersion:2};
const report={customer_id:'133',business_conversation_id:'business-29',request_id:'message-4',
 analysis_revision:3,through_seq:4,profile_id:'301',profile_version:2,
 dynamics:{analysis_status:'PREVIEW',current_round_score:null,purchase_intent_score:0}};
describe('Chatflow候选报告与完整消息',()=>{
 it('业务保存与发送证据独立，所有话术块对应真实AI消息才显示完整发送',()=>{
  const plan=[{part_id:'p1',type:'chat' as const,text:'开场'},{part_id:'p2',type:'content' as const,title:'资料',body:'完整正文'}];
  const ready={...report,business_writeback:'confirmed',delivery_plan:plan};
  expect(candidateDeliveryStatus(ready)).toBe('unsent');
  expect(candidateDeliveryStatus(ready,null,[{role:'human',delivery_part:plan[0]}])).toBe('unsent');
  expect(candidateDeliveryStatus(ready,null,[{role:'ai',delivery_part:plan[0]}])).toBe('partial');
  const messages=plan.map(delivery_part=>({role:'ai',delivery_part}));
  expect(candidateDeliveryStatus(ready,null,messages)).toBe('synced');
  expect(candidateDeliveryStatus(ready,null,messages.map(message=>({...message,source_kind:'demo_local_visible',sync_status:'pending'})))).toBe('visible');
  expect(candidateDeliveryStatus(ready,null,[messages[0],{...messages[1],delivery_part:{...plan[1],body:'其他正文'}}])).toBe('partial');
 });
 it('同客户同会话同请求的发送回执可确认，其他轮回执不能冒充已发送',()=>{
  const reply:BusinessReplyLifecycle={customer_id:report.customer_id,conversation_id:report.business_conversation_id,
   request_id:report.request_id,through_seq:report.through_seq,control_version:1,phase:'visible',active:false,
   reason_code:null,retry_after_ms:null,local_visible:true,business_synced:true,score_submission:'committed'};
  expect(candidateDeliveryStatus(report,reply)).toBe('synced');
  expect(candidateDeliveryStatus(report,{...reply,business_synced:false})).toBe('visible');
  for(const mismatch of [{customer_id:'134'},{conversation_id:'wrong'},{request_id:'old'},{through_seq:3}])
   expect(candidateDeliveryStatus(report,{...reply,...mismatch})).toBe('unsent');
 });
 it('接受匹配业务身份与版本的候选，保留0和null',()=>{
  expect(verifiedPreviewReport(report,scope)).toEqual(report);
  expect(candidateValue(0)).toBe('0');expect(candidateValue(null)).toBe('暂无依据');
 });
 it('客户、业务会话、画像版本、消息覆盖和请求不匹配时不展示',()=>{
  for(const change of [{customer_id:'134'},{business_conversation_id:'dify-uuid'},
   {profile_id:'302'},{profile_version:1},{through_seq:3},{analysis_revision:0},
   {dynamics:{analysis_status:'READY'}},{request_id:''}])
   expect(verifiedPreviewReport({...report,...change},scope)).toBeNull();
  expect(verifiedPreviewReport(report,{...scope,latestCustomerSeq:5})).toBeNull();
  expect(verifiedPreviewReport(report,{...scope,expectedRequestId:'new-input'})).toBeNull();
 });
 it('READY必须具备业务回执确认，未确认或仅改名不能冒充已保存报告',()=>{
  const ready={...report,dynamics:{...report.dynamics,analysis_status:'READY'}};
  for(const business_writeback of [undefined,'not_configured','pending','failed'])
   expect(verifiedPreviewReport({...ready,business_writeback},scope)).toBeNull();
  expect(verifiedPreviewReport({...ready,business_writeback:'confirmed'},scope)).not.toBeNull();
  expect(verifiedPreviewReport({...ready,business_writeback:'confirmed',profile_version:1},scope)).toBeNull();
 });
 it('新批次不能被迟到报告覆盖，同基准修订可按新的消息范围推进',()=>{
  const previous={requestId:report.request_id,revision:3,throughSeq:4};
  expect(verifiedPreviewReport({...report,request_id:'message-5',through_seq:5},{...scope,previous})).not.toBeNull();
  expect(verifiedPreviewReport({...report,request_id:'different-same-seq'},{...scope,previous})).toBeNull();
  expect(verifiedPreviewReport(report,{...scope,previous:{requestId:'message-5',revision:3,throughSeq:5}})).toBeNull();
  expect(verifiedPreviewReport(report,{...scope,previous:{...previous,revision:4}})).toBeNull();
 });
 it('资料、购买入口与旧消息正文保留所有换行，不生成重复归档正文',()=>{
  const body='正文第一段\n\n1. 注意事项\n\n购买入口：\nhttps://m.xcjk.com/pages/prod/prod?prodid=274967&clientId=LSKV0E&m=';
  expect(deliveredMessageBlock('归档正文',{part_id:'message-4:1',type:'content',title:'产品资料',body}))
   .toEqual({type:'content',title:'产品资料',text:body});
  expect(deliveredMessageBlock(body)).toEqual({type:'chat',title:'',text:body});
  expect(deliveredMessageBlock('归档正文',{part_id:'message-4:1',type:'chat',text:'本条回复'}).text).toBe('本条回复');
  const orderEntry='#小程序://标邦云/oLTVPszd5no2m8f';
  expect(miniProgramCodes(body+'\n'+orderEntry+'\n'+orderEntry))
   .toEqual([orderEntry]);
 });
 it('优先分条计划，blocked空计划可查看最终payload，归档reply从不重复展示',()=>{
  const payload={type:'mixed',messages:['先说明'],content:{title:'说明书',body:'整块资料\n\n购买入口'}};
  const parts=candidateDeliveryParts({...report,response_allowed:false,delivery_plan:[],reply_payload:payload});
  expect(parts.map(part=>part.type)).toEqual(['chat','content']);expect(parts[1].body).toBe(payload.content.body);
  const plan=[{part_id:'p1',type:'chat' as const,text:'计划话术',delay_before_ms:700}];
  expect(candidateDeliveryParts({...report,delivery_plan:[...plan,...plan],reply_payload:payload})).toEqual(plan);
  expect(candidateDeliveryParts({...report,reply_payload:{type:'content',title:'资料',content:'全文'}}))
   .toEqual([{part_id:'message-4:1',type:'content',title:'资料',body:'全文',delay_before_ms:0}]);
 });
});

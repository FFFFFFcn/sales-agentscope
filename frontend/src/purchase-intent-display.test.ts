import {expect,it} from 'vitest';
import {purchaseIntentDisplay,currentPurchaseIntentScore} from './purchase-intent-display';
it('购买意向兼容业务API的0至100数值，包括小数；未知和无效数据不展示为合法分值',()=>{
 expect([0,40,100,null,undefined,-1,101,40.2,'40',NaN,Infinity].map(purchaseIntentDisplay)).toEqual(['0%','40%','100%','—','—','—','—','40.2%','—','—','—']);
});

it('仅同客户、画像、会话和最新消息绑定的READY业务评分可显示',()=>{
 const snapshot={profile_id:'p',analysis_status:'READY',purchase_intent_score:40.2,
  sync_context:{profile_id:'p',conversation_id:'c',through_message_key:'k3'}};
 const progress={customer_id:'17',profile_id:'p',conversation_id:'c',analyzed_through_seq:3,through_message_key:'k3',pending:null};
 const scope={customerId:'17',profileId:'p',conversationId:'c',latestCustomerSeq:3,latestCustomerKey:'k3',hasUnsequencedCustomerMessage:false};
 expect(currentPurchaseIntentScore(snapshot,progress,scope,true,'business_api')).toBe(40.2);
 for(const change of [{customer_id:'18'},{profile_id:'p2'},{conversation_id:'c2'},
  {analyzed_through_seq:2},{analyzed_through_seq:null},{through_message_key:null},{through_message_key:'k2'},{pending:{request_id:'r'}}])
  expect(currentPurchaseIntentScore(snapshot,{...progress,...change},scope,true,'business_api')).toBeNull();
 for(const change of [{profile_id:'p2'},{analysis_status:'STALE'},{sync_context:null},
  {sync_context:{profile_id:'p',conversation_id:'c2',through_message_key:'k3'}},{sync_context:{profile_id:'p',conversation_id:'c',through_message_key:'k2'}},{purchase_intent_score:null}])
  expect(currentPurchaseIntentScore({...snapshot,...change},progress,scope,true,'business_api')).toBeNull();
 expect(currentPurchaseIntentScore(snapshot,progress,{...scope,hasUnsequencedCustomerMessage:true},true,'business_api')).toBeNull();
 expect(currentPurchaseIntentScore(snapshot,progress,scope,false,'business_api')).toBeNull();
 expect(currentPurchaseIntentScore(snapshot,progress,scope,true,'local_fixture')).toBeNull();
});

it('确认的本轮分析可在自身AI回复导致STALE后显示；绑定错位或新客户消息立即失效',()=>{
 const binding={status:'current',request_id:'r1',profile_id:'p',conversation_id:'c',through_message_key:'customer-k3',through_message_seq:3,analysis_revision:2};
 const snapshot={profile_id:'p',analysis_status:'STALE',purchase_intent_score:61.5,analysis_revision:2,
  sync_context:{profile_id:'p',conversation_id:'c',through_message_key:'ai-k4',analysis_revision:2},customer_analysis_binding:binding};
 const progress={customer_id:'17',profile_id:'p',conversation_id:'c',analyzed_through_seq:3,through_message_key:'customer-k3',analysis_revision:2,pending:null};
 const scope={customerId:'17',profileId:'p',conversationId:'c',latestCustomerSeq:3,latestCustomerKey:'customer-k3',hasUnsequencedCustomerMessage:false};
 expect(currentPurchaseIntentScore(snapshot,progress,scope,true,'business_api')).toBe(61.5);
 for(const change of [{status:'historical'},{request_id:''},{profile_id:'p2'},{conversation_id:'c2'},
  {through_message_key:'older-k'},{through_message_seq:2},{analysis_revision:1},{analysis_revision:undefined}])
  expect(currentPurchaseIntentScore({...snapshot,customer_analysis_binding:{...binding,...change}},progress,scope,true,'business_api')).toBeNull();
 expect(currentPurchaseIntentScore({...snapshot,customer_analysis_binding:null},progress,scope,true,'business_api')).toBeNull();
 expect(currentPurchaseIntentScore({...snapshot,sync_context:{...snapshot.sync_context,analysis_revision:3}},progress,scope,true,'business_api')).toBeNull();
 expect(currentPurchaseIntentScore(snapshot,{...progress,analysis_revision:3},scope,true,'business_api')).toBeNull();
 expect(currentPurchaseIntentScore(snapshot,progress,{...scope,latestCustomerSeq:5,latestCustomerKey:'customer-k5'},true,'business_api')).toBeNull();
 expect(currentPurchaseIntentScore(snapshot,progress,{...scope,hasUnsequencedCustomerMessage:true},true,'business_api')).toBeNull();
 expect(currentPurchaseIntentScore(snapshot,progress,scope,false,'business_api')).toBeNull();
 expect(currentPurchaseIntentScore(snapshot,progress,scope,true,'local_fixture')).toBeNull();
});

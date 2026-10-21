import {describe,expect,it} from 'vitest';
import {emotionLabels,resolveCurrentEmotion,type EmotionClassification,type EmotionScope} from './emotion-display';
const reference={request_id:'r',target_message_ids:['m7'],input_sha256:'input',prompt_version:'prompt-v1',view_sha256:'view'};
const scope:EmotionScope={reference,customerId:'17',profileId:'p',conversationId:'c',latestCustomerKey:'key-7',latestCustomerSeq:7,hasUnsequencedCustomerMessage:false};
const value:EmotionClassification={...reference,schema_version:1,customer_id:'17',profile_id:'p',conversation_id:'c',request_id:'r',through_message_key:'key-7',through_message_seq:7,task_status:'completed',result:{status:'classified',primary_emotion:'anger'},persistence_status:'pending'};
describe('独立情绪显示',()=>{
 const saved:EmotionClassification={schema_version:1,source:'harness_business_api',customer_id:'17',profile_id:'p',conversation_id:'c',request_id:'r',through_message_key:'key-7',through_message_seq:7,task_status:'completed',persistence_status:'saved',summary:{text:'焦虑',evidence:'都这么久了怎么还没好',updated_at:'2026-10-14T10:00:00Z'}};
 const businessScope={...scope,reference:null};
 it('业务 API 已保存摘要直接显示中文，不依赖旧分类哈希',()=>{
  const tones={平静:'calm',开心:'joy',焦虑:'anxiety',愤怒:'anger',悲伤:'sadness',失望:'disappointment',疑惑:'confusion',中性:'neutral',无法判断:'neutral',toString:'neutral'};
  for(const [text,tone] of Object.entries(tones))expect(resolveCurrentEmotion({...saved,summary:{text,evidence:null}},businessScope)).toEqual({label:text,tone});
 });
 it('业务 API 未保存或任务未完成时隐藏',()=>{
  for(const persistence_status of ['pending','conflict','failed'] as const)expect(resolveCurrentEmotion({...saved,persistence_status},businessScope)).toEqual({label:'—',tone:'neutral'});
  for(const task_status of ['pending','running','failed','superseded'] as const)expect(resolveCurrentEmotion({...saved,task_status},businessScope).label).toBe('—');
  for(const text of [null,'',' '])expect(resolveCurrentEmotion({...saved,summary:{text,evidence:null}},businessScope).label).toBe('—');
 });
 it('业务 API 拒绝旧消息与其他客户、画像或会话结果',()=>{
  for(const change of [{customer_id:'18'},{profile_id:'p2'},{conversation_id:'c2'},{through_message_seq:6},{through_message_key:'key-6'},{request_id:''}])expect(resolveCurrentEmotion({...saved,...change},businessScope)).toEqual({label:'—',tone:'neutral'});
  expect(resolveCurrentEmotion(saved,{...businessScope,hasUnsequencedCustomerMessage:true}).label).toBe('—');
 });
 it('七类使用固定中文，保存状态不影响分类',()=>{
  for(const [code,label] of Object.entries(emotionLabels))expect(resolveCurrentEmotion({...value,result:{status:'classified',primary_emotion:code as keyof typeof emotionLabels}},scope).label).toBe(label);
  for(const persistence_status of ['pending','saved','conflict','failed'] as const)expect(resolveCurrentEmotion({...value,persistence_status},scope).label).toBe('愤怒');
 });
 it('缺失、旧值、非法分类与非完成任务只显示占位',()=>{
  const invalid=[null,{}, {...value,schema_version:2},{...value,result:null},{...value,result:{status:'uncertain',primary_emotion:null}}, {...value,result:{status:'classified',primary_emotion:'toString'}},...['pending','running','failed','superseded'].map(task_status=>({...value,task_status}))];
  for(const item of invalid)expect(resolveCurrentEmotion(item as EmotionClassification,scope).label).toBe('—');
 });
 it('逐项拒绝身份和消息不匹配，不把 ID 作为来源 key',()=>{
  for(const change of [{customerId:'18'},{profileId:'p2'},{profileId:null},{conversationId:'c2'}, {latestCustomerSeq:8},{latestCustomerSeq:null},{latestCustomerKey:'message-id-7'},{latestCustomerKey:null},{hasUnsequencedCustomerMessage:true}])expect(resolveCurrentEmotion(value,{...scope,...change}).label).toBe('—');
 });
 it('同客户同seq仍拒绝整轮哈希、prompt、view和消息列表错配',()=>{
  for(const change of [{input_sha256:'other'},{prompt_version:'other'},{view_sha256:'other'},{target_message_ids:['other']},{request_id:'other'}]){
   expect(resolveCurrentEmotion({...value,...change},scope).label).toBe('—');
  }
  expect(resolveCurrentEmotion(value,{...scope,reference:null}).label).toBe('—');
 });
 it('结果不包含分数或原话，不依赖销售进度',()=>{
  expect(resolveCurrentEmotion(value,scope)).toEqual({label:'愤怒',tone:'anger'});
 });
});

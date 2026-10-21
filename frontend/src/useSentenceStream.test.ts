import {act,renderHook} from '@testing-library/react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {matchesSentenceStream,useSentenceStream,type SentenceStream,type SentenceStreamScope,type SentenceStreamLifecycle} from './useSentenceStream';
import type {ChatflowProgress} from './activity-events';

const scope:SentenceStreamScope={customerId:'17',conversationId:'conversation',controlVersion:3,latestCustomerSeq:7};
const snapshot=(overrides:Partial<SentenceStream>={}):SentenceStream=>({request_id:'request',conversation_id:'conversation',
 control_version:3,through_seq:7,state:'streaming',draft_text:'第一',delivered_count:0,streaming_delivery:true,...overrides});
const event=(overrides:Partial<ChatflowProgress>={}):ChatflowProgress=>({customer_id:'17',request_id:'request',
 conversation_id:'conversation',control_version:3,through_seq:7,event:'answer_chunk',full_text:'第一句。',streaming_delivery:true,...overrides});
const lifecycle=(overrides:Partial<SentenceStreamLifecycle>={}):SentenceStreamLifecycle=>({customer_id:'17',
 conversation_id:'conversation',request_id:'request',control_version:3,through_seq:7,phase:'cancelled',...overrides});
afterEach(()=>vi.useRealTimers());

describe('真实正文增量',()=>{
 it('首次完整预览事件直接显示全文并结束输入状态',()=>{
  const {result}=renderHook(()=>useSentenceStream(scope,true));
  act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'complete',
   full_text:'整段回复。\n保留换行。',stream_revision:1,reply_message_id:'preview-r',business_sync_state:'pending'})));
  expect(result.current.text).toBe('整段回复。\n保留换行。');
  expect(result.current.streaming).toBe(false);
  expect(result.current.stream?.reply_message_id).toBe('preview-r');
  expect(result.current.stream?.business_sync_state).toBe('pending');
 });
 it('生成完成后同步失败的状态回读保留全文，恢复确认也不重新打字',()=>{
  const complete=snapshot({state:'complete',draft_text:'完整正文。',stream_revision:1,
   reply_message_id:'preview-r',business_sync_state:'pending'});
  const {result,rerender}=renderHook(({value,started})=>useSentenceStream(scope,true,value,started),
   {initialProps:{value:complete,started:1000}});
  rerender({value:{...complete,business_sync_state:'failed'},started:2000});
  expect(result.current.text).toBe('完整正文。');expect(result.current.streaming).toBe(false);
  expect(result.current.stream?.business_sync_state).toBe('failed');
  rerender({value:{...complete,business_sync_state:'confirmed'},started:3000});
  expect(result.current.text).toBe('完整正文。');expect(result.current.stream?.business_sync_state).toBe('confirmed');
 });

 it('生成结束保留完整正文等待历史回读，状态回读不造成气泡消失',()=>{
  const {result,rerender}=renderHook(({value})=>useSentenceStream(scope,true,value,Date.now()+1000),
   {initialProps:{value:undefined as SentenceStream|null|undefined}});
  act(()=>result.current.acceptProgress(event({full_text:'完整回复。',stream_revision:3})));
  expect(result.current.text).toBe('');
  act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'complete',stream_revision:3,full_text:'完整回复。'})));
  expect(result.current.streaming).toBe(false);
  expect(result.current.text).toBe('完整回复。');
  rerender({value:null});expect(result.current.text).toBe('完整回复。');
  act(()=>result.current.acceptProgress(event({full_text:'延迟旧片段',stream_revision:2})));
  expect(result.current.text).toBe('完整回复。');
 });
 it('完整回复流拒绝重复及倒序版本，断线回读不能缩回旧文本',()=>{
  const {result,rerender}=renderHook(({value})=>useSentenceStream(scope,true,value,Date.now()+1000),
   {initialProps:{value:undefined as SentenceStream|undefined}});
  act(()=>result.current.acceptProgress(event({full_text:'你好。\n欢迎咨询。',stream_revision:2})));
  act(()=>result.current.acceptProgress(event({full_text:'你好',stream_revision:1})));
  expect(result.current.text).toBe('');expect(result.current.stream?.draft_text).toBe('你好。\n欢迎咨询。');
  rerender({value:snapshot({draft_text:'旧文本',stream_revision:1})});
  expect(result.current.text).toBe('');expect(result.current.stream?.draft_text).toBe('你好。\n欢迎咨询。');
  act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'failed'})));
  expect(result.current.text).toBe('');
 });
 it('逐句投递清除草稿，重复通知不清除下一句，正式终态立即结束',()=>{
  const {result}=renderHook(()=>useSentenceStream(scope,true));
  act(()=>result.current.acceptProgress(event()));expect(result.current.text).toBe('');
  act(()=>result.current.acceptProgress(event({event:'sentence_delivered',sentence_index:1,full_text:''})));
  expect(result.current.text).toBe('');expect(result.current.stream?.delivered_count).toBe(1);
  act(()=>result.current.acceptProgress(event({full_text:'下一句'})));
  act(()=>result.current.acceptProgress(event({event:'sentence_delivered',sentence_index:1,full_text:''})));
  expect(result.current.text).toBe('');expect(result.current.stream?.draft_text).toBe('下一句');
  act(()=>result.current.acceptProgress(event({event:'workflow_finished'})));
  expect(result.current.streaming).toBe(false);expect(result.current.text).toBe('');
  act(()=>result.current.acceptProgress(event({full_text:'延迟旧事件'})));
  expect(result.current.text).toBe('');
 });
 it('已投递句的重复chunk被丢弃，stream终态清空草稿并保留已投递计数',()=>{
  const {result}=renderHook(()=>useSentenceStream(scope,true));
  act(()=>result.current.acceptProgress(event({sentence_index:1})));
  act(()=>result.current.acceptProgress(event({event:'sentence_delivered',sentence_index:1,full_text:''})));
  act(()=>result.current.acceptProgress(event({sentence_index:1,full_text:'旧第一句'})));
  expect(result.current.text).toBe('');
  act(()=>result.current.acceptProgress(event({sentence_index:2,full_text:'下一句'})));
  expect(result.current.text).toBe('');expect(result.current.stream?.draft_text).toBe('下一句');
  act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'stopped'})));
  expect(result.current.streaming).toBe(false);expect(result.current.text).toBe('');
  expect(result.current.stream?.state).toBe('stopped');expect(result.current.stream?.delivered_count).toBe(1);
 });
 it('错误身份和客户追加后的旧流不会进入当前草稿',()=>{
  const {result,rerender}=renderHook(({current})=>useSentenceStream(current,true),{initialProps:{current:scope}});
  for(const patch of [{customer_id:'18'},{conversation_id:'other'},{control_version:4},{through_seq:8},{streaming_delivery:false}])
   act(()=>result.current.acceptProgress(event(patch)));
  expect(result.current.streaming).toBe(false);
  act(()=>result.current.acceptProgress(event()));expect(result.current.streaming).toBe(true);
  rerender({current:{...scope,latestCustomerSeq:9}});
  expect(result.current.text).toBe('');
  act(()=>result.current.acceptProgress(event()));expect(result.current.streaming).toBe(false);
 });
 it('刷新可恢复服务器草稿，旧在途状态不会覆盖投递及新增量',()=>{
  vi.useFakeTimers();vi.setSystemTime(2000);
  const {result,rerender}=renderHook(({value,started})=>useSentenceStream(scope,true,value,started),
   {initialProps:{value:snapshot(),started:1000}});
  expect(result.current.text).toBe('');expect(result.current.stream?.draft_text).toBe('第一');
  act(()=>result.current.acceptProgress(event({event:'sentence_delivered',sentence_index:1,full_text:''})));
  act(()=>result.current.acceptProgress(event({full_text:'下一句'})));
  rerender({value:snapshot({draft_text:'旧第一句'}),started:1500});
  expect(result.current.text).toBe('');expect(result.current.stream?.draft_text).toBe('下一句');
  rerender({value:snapshot({delivered_count:1,draft_text:'第二个旧草稿'}),started:1500});
  expect(result.current.text).toBe('');expect(result.current.stream?.draft_text).toBe('下一句');
  rerender({value:snapshot({state:'complete',delivered_count:2,draft_text:''}),started:2100});
  expect(result.current.streaming).toBe(false);
 });
 it('接管或切换账号会清除旧流，不跨会话显示',()=>{
  const {result,rerender}=renderHook(({current,enabled})=>useSentenceStream(current,enabled),
   {initialProps:{current:scope,enabled:true}});
  act(()=>result.current.acceptProgress(event()));
  rerender({current:scope,enabled:false});expect(result.current.text).toBe('');
  rerender({current:scope,enabled:true});expect(result.current.streaming).toBe(false);
  act(()=>result.current.acceptProgress(event()));
  rerender({current:{...scope,customerId:'18'},enabled:true});expect(result.current.text).toBe('');
  rerender({current:scope,enabled:true});expect(result.current.streaming).toBe(false);
 });
 it('拒绝无有效原始轮次的状态',()=>{
  expect(matchesSentenceStream(snapshot(),{...scope,latestCustomerSeq:0})).toBe(false);
  expect(matchesSentenceStream(snapshot({delivered_count:-1}),scope)).toBe(false);
 });
 it('普通chunk与workflow结束不能公开未审核正文，真实完成事件才显示全文',()=>{
  const {result}=renderHook(()=>useSentenceStream(scope,true));
  act(()=>result.current.acceptProgress(event({full_text:'尚未审核的候选正文',stream_revision:1})));
  expect(result.current.text).toBe('');expect(result.current.streaming).toBe(true);
  act(()=>result.current.acceptProgress(event({event:'workflow_finished'})));
  expect(result.current.text).toBe('');expect(result.current.streaming).toBe(false);
  act(()=>result.current.acceptProgress(event({request_id:'validated',event:'sentence_stream_finished',state:'complete',
   stream_revision:1,full_text:'已完成的整段回复',reply_message_id:'preview-validated',business_sync_state:'pending'})));
  expect(result.current.text).toBe('已完成的整段回复');
 });
 it('完成事件必须有正整数版本及正文，不能把旧chunk当完成结果',()=>{
  const {result}=renderHook(()=>useSentenceStream(scope,true));
  act(()=>result.current.acceptProgress(event({full_text:'旧候选正文',stream_revision:2})));
  for(const stream_revision of [undefined,0,-1,1.5,1]){
   act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'complete',stream_revision,full_text:'无效完成正文'})));
   expect(result.current.text).toBe('');expect(result.current.streaming).toBe(true);
  }
  act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'complete',stream_revision:2,full_text:'本版本完整正文'})));
  expect(result.current.text).toBe('本版本完整正文');
 });
 it('think标签整段拒绝，chunk、完成事件和恢复快照均不能公开',()=>{
  const {result,rerender}=renderHook(({value})=>useSentenceStream(scope,true,value,Date.now()+1000),
   {initialProps:{value:undefined as SentenceStream|undefined}});
  for(const full_text of ['<think>内部分析</think>候选回答','<ThInK >内部分析</ThInK>候选回答','</think>候选回答']){
   act(()=>result.current.acceptProgress(event({full_text,stream_revision:1})));
   act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'complete',full_text,stream_revision:1})));
   rerender({value:snapshot({state:'complete',draft_text:full_text,stream_revision:1})});
   expect(result.current.text).toBe('');expect(result.current.stream).toBeNull();
  }
  act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'complete',full_text:'有效完成正文',stream_revision:1})));
  expect(result.current.text).toBe('有效完成正文');
 });
 it('新鲜取消回读清除完成预览，迟到事件及旧snapshot不能复活',()=>{
  vi.useFakeTimers();vi.setSystemTime(2000);
  const complete=snapshot({state:'complete',draft_text:'完整正文。',stream_revision:1});
  const {result,rerender}=renderHook(({value,started,reply})=>useSentenceStream(scope,true,value,started,reply),
   {initialProps:{value:complete as SentenceStream|null,started:1000,reply:null as SentenceStreamLifecycle|null}});
  expect(result.current.text).toBe('完整正文。');
  rerender({value:null,started:2100,reply:lifecycle()});
  expect(result.current.text).toBe('');expect(result.current.stream).toBeNull();
  act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'complete',full_text:'迟到正文',stream_revision:2})));
  expect(result.current.text).toBe('');
  rerender({value:complete,started:2200,reply:lifecycle({phase:'processing'})});
  expect(result.current.text).toBe('');
 });
 it('取消绑定逐项隔离且旧在途取消不能清除较新的SSE',()=>{
  vi.useFakeTimers();vi.setSystemTime(2000);
  const {result,rerender}=renderHook(({reply,started})=>useSentenceStream(scope,true,null,started,reply),
   {initialProps:{reply:null as SentenceStreamLifecycle|null,started:0}});
  act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'complete',full_text:'新正文',stream_revision:1})));
  for(const mismatch of [{customer_id:'18'},{conversation_id:'other'},{request_id:'older'},
   {control_version:4},{through_seq:8}]){
   rerender({reply:lifecycle(mismatch),started:2100});expect(result.current.text).toBe('新正文');
  }
  rerender({reply:lifecycle(),started:1500});expect(result.current.text).toBe('新正文');
  rerender({reply:lifecycle(),started:2100});expect(result.current.text).toBe('');
 });
 it('旧请求取消不会清除或阻止同一轮的新请求',()=>{
  vi.useFakeTimers();vi.setSystemTime(2000);
  const {result,rerender}=renderHook(({reply,started})=>useSentenceStream(scope,true,null,started,reply),
   {initialProps:{reply:lifecycle() as SentenceStreamLifecycle|null,started:1000}});
  act(()=>result.current.acceptProgress(event({event:'sentence_stream_finished',state:'complete',full_text:'已取消旧请求',stream_revision:1})));
  expect(result.current.text).toBe('');
  act(()=>result.current.acceptProgress(event({request_id:'new-request',event:'sentence_stream_finished',state:'complete',full_text:'新请求正文',stream_revision:1})));
  expect(result.current.text).toBe('新请求正文');
  rerender({reply:lifecycle(),started:3000});expect(result.current.text).toBe('新请求正文');
 });
 it('pending和review的空snapshot继续保留完整正文',()=>{
  const complete=snapshot({state:'complete',draft_text:'待同步正文',stream_revision:1});
  const {result,rerender}=renderHook(({value,reply})=>useSentenceStream(scope,true,value,3000,reply),
   {initialProps:{value:complete as SentenceStream|null,reply:lifecycle({phase:'processing'})}});
  rerender({value:null,reply:lifecycle({phase:'review'})});
  expect(result.current.text).toBe('待同步正文');expect(result.current.streaming).toBe(false);
 });
});

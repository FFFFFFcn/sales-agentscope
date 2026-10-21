import {describe,expect,it} from 'vitest';
import {currentRuntimeProgress,type RuntimePreviewEnvelope} from './runtime-progress';
import {employeeScope} from './human-outbox';
const envelope:RuntimePreviewEnvelope={identity:{user_id:'2',enterprise_id:'5',connection_id:'test'},preview:null,
 runtime:{binding:{customer_id:'17',profile_id:'p',conversation_id:'c',request_id:'r',through_message_key:'m',through_message_seq:3,
 control_version:1,business_control_version:2},phase:'processing',revision:100,working_summary:null,
 runtime_steps:[{id:'received',label:'接收消息',status:'completed',at:'2026-10-19T11:00:00Z'}]}};
const scope={scope:employeeScope(envelope.identity),customerId:'17',profileId:'p',conversationId:'c',controlVersion:1,businessControlVersion:2,messageSeq:3,messageKey:'m'};
describe('current runtime observations',()=>{
 it('同一消息范围内只接受当前或更新输入版本，旧任务不能覆盖当前任务',()=>{
  const next=structuredClone(envelope);next.runtime!.input_revision=4;
  expect(currentRuntimeProgress(next,{...scope,inputRevision:3,requestId:'prior'})?.binding.request_id).toBe('r');
  expect(currentRuntimeProgress(next,{...scope,inputRevision:4,requestId:'r'})).toBeTruthy();
  expect(currentRuntimeProgress(next,{...scope,inputRevision:5,requestId:'new'})).toBeNull();
  expect(currentRuntimeProgress(next,{...scope,inputRevision:4,requestId:'other'})).toBeNull();
 });
 it('shows a real active request before any analysis result or business save',()=>{
  expect(currentRuntimeProgress(envelope,scope)?.runtime_steps[0].at).toBe('2026-10-19T11:00:00Z');
  expect(currentRuntimeProgress(envelope,{...scope,messageSeq:1,messageKey:'earlier'})?.binding.request_id).toBe('r');
 });
 it.each([{customerId:'18'},{profileId:'other'},{conversationId:'other'},{scope:'another:5:2'},
  {controlVersion:2},{businessControlVersion:3},{messageSeq:4},{messageKey:'other'},{hasUnsequencedMessage:true}])('rejects a different current identity %o',changed=>{
  expect(currentRuntimeProgress(envelope,{...scope,...changed})).toBeNull();
 });
});

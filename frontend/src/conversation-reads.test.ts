import {employeeScope} from './human-outbox';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {affectsConversation,affectsDirectoryRow,conversationIsBusy,createConversationReads,createDirectoryEntryUpdates} from './conversation-reads';
let cleanup:(()=>void)|undefined;
beforeEach(()=>{vi.useFakeTimers();vi.spyOn(document,'hidden','get').mockReturnValue(false);});
afterEach(()=>{cleanup?.();cleanup=undefined;vi.useRealTimers();vi.restoreAllMocks();});
const tick=async(ms=0)=>{await vi.advanceTimersByTimeAsync(ms);};
describe('统一会话读取调度',()=>{
 it('空闲60秒只读两轮，完成后再计时',async()=>{
  const read=vi.fn(async()=>1),scope=createConversationReads(read,()=>false);cleanup=scope.dispose;scope.start();await tick();expect(read).toHaveBeenCalledTimes(1);
  await tick(29999);expect(read).toHaveBeenCalledTimes(1);await tick(1);expect(read).toHaveBeenCalledTimes(2);await tick(30000);expect(read).toHaveBeenCalledTimes(3);
 });
 it('处理中2.5秒读取，转空闲后30秒读取',async()=>{
  let busy=true;const read=vi.fn(async()=>1),scope=createConversationReads(read,()=>busy);cleanup=scope.dispose;scope.start();await tick();
  await tick(2500);expect(read).toHaveBeenCalledTimes(2);busy=false;await tick(2500);expect(read).toHaveBeenCalledTimes(3);
  await tick(29999);expect(read).toHaveBeenCalledTimes(3);await tick(1);expect(read).toHaveBeenCalledTimes(4);
 });
 it('后台60秒读取，恢复可见立即补读',async()=>{
  const hidden=vi.spyOn(document,'hidden','get').mockReturnValue(true);
  const read=vi.fn(async()=>1),scope=createConversationReads(read,()=>true);cleanup=scope.dispose;scope.start();await tick();await tick(59999);expect(read).toHaveBeenCalledTimes(1);
  await tick(1);expect(read).toHaveBeenCalledTimes(2);hidden.mockReturnValue(false);document.dispatchEvent(new Event('visibilitychange'));await tick();expect(read).toHaveBeenCalledTimes(3);
 });
 it('250ms内事件合并，不因频繁事件反复启动读取',async()=>{
  const read=vi.fn(async()=>1),scope=createConversationReads(read,()=>false);cleanup=scope.dispose;scope.start();await tick();
  for(let i=0;i<20;i++)scope.notify();await tick(249);expect(read).toHaveBeenCalledTimes(1);await tick(1);expect(read).toHaveBeenCalledTimes(2);
 });
 it('写后请求等待新尾批，不能以写前在途结果确认',async()=>{
  const releases:Array<(n:number)=>void>=[];const read=vi.fn(()=>new Promise<number>(resolve=>releases.push(resolve)));
  const scope=createConversationReads(read,()=>false);cleanup=scope.dispose;
  const before=scope.request();const after=scope.request();const after2=scope.request();expect(read).toHaveBeenCalledTimes(1);
  releases[0](1);await expect(before).resolves.toBe(1);expect(read).toHaveBeenCalledTimes(2);
  releases[1](2);await expect(after).resolves.toBe(2);await expect(after2).resolves.toBe(2);
 });
 it('处理失败仍可兜底读取，卸载后停止计时',async()=>{
  const read=vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue(1);const scope=createConversationReads(read,()=>false);cleanup=scope.dispose;
  scope.start();await tick();await tick(30000);expect(read).toHaveBeenCalledTimes(2);scope.dispose();await tick(60000);expect(read).toHaveBeenCalledTimes(2);
 });
 it('待人工核对或缺少初始化不快轮询，活跃核对仍快轮询',()=>{
  expect(conversationIsBusy({pending:true,reply:{active:true},target_chatflow:{status:'needs_review'}} as any)).toBe(false);
  for(const reason of ['missing_initialization','migration_required'])expect(conversationIsBusy({pending:true,reply:{active:true},score_pending_reason:reason} as any)).toBe(false);
  expect(conversationIsBusy({target_chatflow:{status:'needs_review'},result_reconciliation:{active:true}} as any)).toBe(true);
  expect(conversationIsBusy({reply:{active:true}} as any)).toBe(true);
  expect(conversationIsBusy({emotion_classification:{task_status:'running'}} as any)).toBe(true);
 });
 it('目录变化与会话变化分别分类，情绪没有单独轮询',()=>{
  for(const kind of ['analysis','emotion','reply_status','customer_profile']){expect(affectsConversation(kind)).toBe(true);expect(affectsDirectoryRow(kind)).toBe(false);}
  for(const kind of ['event_log','reply_draft']){expect(affectsConversation(kind)).toBe(false);expect(affectsDirectoryRow(kind)).toBe(false);}
  for(const kind of ['message','reply','reception'])expect(affectsDirectoryRow(kind)).toBe(true);
  expect(conversationIsBusy({reply:{active:true}} as any)).toBe(true);expect(conversationIsBusy({emotion_classification:{task_status:'running'}} as any)).toBe(true);expect(conversationIsBusy({})).toBe(false);
 });
});

describe('已加载客户单行读取',()=>{
 it('500ms内相同客户事件合并，未加载客户不请求',async()=>{
  const identity={user_id:'2',enterprise_id:'5',connection_id:'test'};
  const read=vi.fn(async(id:string)=>({identity,customer:{customer_id:id,name:'updated'}})),apply=vi.fn(),onError=vi.fn();
  const updates=createDirectoryEntryUpdates(()=>({rows:[{customer_id:'17'}],scope:employeeScope(identity)}),read,apply,onError);cleanup=updates.dispose;
  for(let i=0;i<20;i++)updates.notify('17');updates.notify('18');await tick(499);expect(read).not.toHaveBeenCalled();await tick(1);
  expect(read).toHaveBeenCalledTimes(1);expect(read).toHaveBeenCalledWith('17');expect(apply).toHaveBeenCalledWith({customer_id:'17',name:'updated'});expect(onError).not.toHaveBeenCalled();
 });
 it('拒绝其他账号的单行返回',async()=>{
  const identity={user_id:'2',enterprise_id:'5',connection_id:'test'},apply=vi.fn(),onError=vi.fn();
  const updates=createDirectoryEntryUpdates(()=>({rows:[{customer_id:'17'}],scope:employeeScope(identity)}),async()=>({identity:{...identity,user_id:'other'},customer:{customer_id:'17'}}),apply,onError);cleanup=updates.dispose;
  updates.notify('17');await tick(500);expect(apply).not.toHaveBeenCalled();expect(onError).toHaveBeenCalledTimes(1);
 });
});

it('完整销售分析仍待保存时继续快轮询，即使上游没有pending标志',()=>{
 expect(conversationIsBusy({full_analysis:{persistence_status:'pending'}})).toBe(true);
 expect(conversationIsBusy({full_analysis:{persistence_status:'saved'}})).toBe(false);
});

it('新回复链路继续读取HUMAN后台执行，历史review和保存失败不冻结新轮次',()=>{
 expect(conversationIsBusy({reply_workflow_version:'reply-execution-v1',reply:{active:true},target_chatflow:{status:'needs_review'},full_analysis:{persistence_status:'failed'}} as any)).toBe(true);
});

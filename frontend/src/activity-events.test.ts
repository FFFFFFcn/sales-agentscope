import {afterEach,expect,it,vi} from 'vitest';
import {subscribeActivity} from './activity-events';
import {TestEventSource} from './test-support/setup';
afterEach(()=>{vi.useRealTimers();Object.defineProperty(document,'hidden',{configurable:true,value:false});});
it('断线时低频回读；重新连接、隐藏与取消订阅停止兜底',()=>{
 vi.useFakeTimers();const read=vi.fn();const stop=subscribeActivity(read);const source=TestEventSource.instances.at(-1)!;
 source.emit('error',{});vi.advanceTimersByTime(10000);expect(read).toHaveBeenCalledTimes(1);
 Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));
 vi.advanceTimersByTime(20000);expect(read).toHaveBeenCalledTimes(1);
 Object.defineProperty(document,'hidden',{configurable:true,value:false});document.dispatchEvent(new Event('visibilitychange'));
 expect(read).toHaveBeenCalledTimes(2);vi.advanceTimersByTime(10000);expect(read).toHaveBeenCalledTimes(3);
 source.emit('open',{});expect(read).toHaveBeenCalledTimes(4);vi.advanceTimersByTime(20000);expect(read).toHaveBeenCalledTimes(4);
 source.emit('error',{});stop();vi.advanceTimersByTime(20000);expect(read).toHaveBeenCalledTimes(4);expect(source.closed).toBe(true);
});
it('情绪通知保留种类，供面板独立刷新',()=>{
 const read=vi.fn();const stop=subscribeActivity(read);TestEventSource.instances.at(-1)!.emit('activity',{customer_id:'17',kind:'emotion_classification'});
 expect(read).toHaveBeenCalledWith('17','emotion_classification');stop();
});
it('同页订阅共享源，取消一位不会影响其他订阅',()=>{
 const first=vi.fn(),second=vi.fn();const stopFirst=subscribeActivity(first);
 const source=TestEventSource.instances.at(-1)!;const count=TestEventSource.instances.length;
 const stopSecond=subscribeActivity(second);expect(TestEventSource.instances).toHaveLength(count);
 stopFirst();source.emit('activity',{customer_id:'354'});
 expect(first).not.toHaveBeenCalled();expect(second).toHaveBeenCalledWith('354');expect(source.closed).toBe(false);
 stopSecond();expect(source.closed).toBe(true);
});
it('反复断线通知不推迟十秒兜底回读',()=>{
 vi.useFakeTimers();const read=vi.fn();const stop=subscribeActivity(read);const source=TestEventSource.instances.at(-1)!;
 for(let i=0;i<4;i++){source.emit('error',{});vi.advanceTimersByTime(3000);}
 expect(read).toHaveBeenCalledTimes(1);stop();
});

it('页面已有首次读取时跳过初次连接回读，真正重连仍补读',()=>{
 const read=vi.fn();const stop=subscribeActivity(read,undefined,{reconcileOnInitialConnection:false});
 const source=TestEventSource.instances.at(-1)!;source.emit('open',{});expect(read).not.toHaveBeenCalled();
 source.emit('error',{});source.emit('open',{});expect(read).toHaveBeenCalledExactlyOnceWith(null);stop();
});

it('确认转人工事件保留完整身份、会话和控制版本，普通刷新仍保持原参数',()=>{
 const read=vi.fn(),handoff=vi.fn();const stop=subscribeActivity(read,undefined,{onHumanHandoff:handoff});
 const event={kind:'human_handoff_confirmed',event_id:'handoff-2',customer_id:'17',conversation_id:'c17',
  enterprise_id:'2',user_id:'4',control_version:2,previous_reception_mode:'ai',reception_mode:'human',occurred_at:'2026-10-18T01:00:00Z'};
 TestEventSource.instances.at(-1)!.emit('activity',event);
 expect(handoff).toHaveBeenCalledExactlyOnceWith(event);expect(read).toHaveBeenCalledExactlyOnceWith('17','human_handoff_confirmed');stop();
});

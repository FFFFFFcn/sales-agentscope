import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {createActivityTransport} from './activity-transport';
import {TestEventSource} from './test-support/setup';

class Channel {
 static peers=new Set<Channel>();
 onmessage:((event:MessageEvent)=>void)|null=null;
 closed=false;
 constructor(readonly name:string){Channel.peers.add(this);}
 postMessage(data:unknown){
  for(const peer of Channel.peers)if(peer!==this&&peer.name===this.name)queueMicrotask(()=>{
   if(!peer.closed)peer.onmessage?.(new MessageEvent('message',{data}));
  });
 }
 close(){this.closed=true;Channel.peers.delete(this);}
}
type Waiting={signal:AbortSignal;grant:()=>void};
class Locks {
 held=false;waiting:Waiting[]=[];
 request(_name:string,{signal}:{signal:AbortSignal},callback:()=>Promise<void>){
  return new Promise<void>((resolve,reject)=>{
   const abort=()=>{this.waiting=this.waiting.filter(row=>row!==entry);reject(new DOMException('cancelled','AbortError'));};
   const entry:Waiting={signal,grant:()=>{
    signal.removeEventListener('abort',abort);this.held=true;
    Promise.resolve().then(callback).then(resolve,reject).finally(()=>{this.held=false;this.next();});
   }};
   signal.addEventListener('abort',abort,{once:true});
   if(signal.aborted){abort();return;}
   this.waiting.push(entry);this.next();
  });
 }
 next(){if(!this.held)this.waiting.shift()?.grant();}
}
const originalChannel=globalThis.BroadcastChannel;
const originalLocks=Object.getOwnPropertyDescriptor(navigator,'locks');
let cleanups:Array<()=>void>=[];
const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
const live=()=>TestEventSource.instances.filter(source=>!source.closed);
beforeEach(()=>{
 TestEventSource.instances=[];
 Object.defineProperty(globalThis,'BroadcastChannel',{configurable:true,writable:true,value:Channel});
 Object.defineProperty(navigator,'locks',{configurable:true,value:new Locks()});
});
afterEach(async()=>{
 cleanups.forEach(stop=>stop());cleanups=[];await flush();
 Object.defineProperty(globalThis,'BroadcastChannel',{configurable:true,writable:true,value:originalChannel});
 if(originalLocks)Object.defineProperty(navigator,'locks',originalLocks);else Reflect.deleteProperty(navigator,'locks');
 vi.useRealTimers();
});
it('同页及三个标签页仅有一个连接，完整分发通知与进度',async()=>{
 const first=createActivityTransport(),second=createActivityTransport(),third=createActivityTransport();
 const listeners=[vi.fn(),vi.fn(),vi.fn(),vi.fn()];
 cleanups=[first.subscribe(listeners[0]),first.subscribe(listeners[1]),second.subscribe(listeners[2]),third.subscribe(listeners[3])];
 await flush();expect(live()).toHaveLength(1);
 const source=live()[0];source.emit('open',{});
 const progress={customer_id:'354',event:'node_finished',request_id:'original',sentence_index:2,text:'原文'};
 source.emit('activity',{customer_id:'354',kind:'reply'});source.emit('chatflow',progress);await flush();
 for(const listener of listeners){
  expect(listener).toHaveBeenCalledWith({type:'connection',connected:true});
  expect(listener).toHaveBeenCalledWith({type:'activity',data:{customer_id:'354',kind:'reply'}});
  expect(listener).toHaveBeenCalledWith({type:'chatflow',data:progress});
 }
 cleanups[0]();expect(source.closed).toBe(false);
});
it('主页面退出后另一页接管，旧源不再分发',async()=>{
 const a=createActivityTransport(),b=createActivityTransport(),read=vi.fn();
 const stop=a.subscribe(vi.fn());cleanups=[stop,b.subscribe(read)];await flush();
 const old=live()[0];stop();await flush();
 expect(old.closed).toBe(true);expect(live()).toHaveLength(1);
 read.mockClear();old.emit('activity',{customer_id:'old'});live()[0].emit('activity',{customer_id:'new'});await flush();
 expect(read).toHaveBeenCalledExactlyOnceWith({type:'activity',data:{customer_id:'new'}});
});
it('等锁页面取消或迅速重订阅，不会复活旧连接',async()=>{
 const a=createActivityTransport(),b=createActivityTransport();
 const stopA=a.subscribe(vi.fn()),stopB=b.subscribe(vi.fn());cleanups=[stopA,stopB];await flush();
 stopB();const again=b.subscribe(vi.fn());cleanups.push(again);again();
 stopA();await flush();expect(live()).toHaveLength(0);
 const fresh=b.subscribe(vi.fn());cleanups.push(fresh);await flush();expect(live()).toHaveLength(1);
});
it('后来加入的页面获知连接状态，断线与重连同步给所有页',async()=>{
 const a=createActivityTransport(),b=createActivityTransport(),read=vi.fn();
 cleanups=[a.subscribe(vi.fn())];await flush();const source=live()[0];source.emit('open',{});await flush();
 cleanups.push(b.subscribe(read));await flush();expect(read).toHaveBeenLastCalledWith({type:'connection',connected:true});
 source.emit('error',{});await flush();expect(read).toHaveBeenLastCalledWith({type:'connection',connected:false});
 source.emit('open',{});await flush();expect(read).toHaveBeenLastCalledWith({type:'connection',connected:true});
 expect(live()).toHaveLength(1);
});
it('pagehide释放连接，pageshow恢复且只保留一个源',async()=>{
 const a=createActivityTransport();cleanups=[a.subscribe(vi.fn())];await flush();
 window.dispatchEvent(new Event('pagehide'));await flush();expect(live()).toHaveLength(0);
 window.dispatchEvent(new Event('pageshow'));await flush();expect(live()).toHaveLength(1);
});
it('不支持跨页API时同页仍复用连接，最后取消才关闭',()=>{
 Object.defineProperty(navigator,'locks',{configurable:true,value:undefined});
 const a=createActivityTransport(),read=vi.fn();const first=a.subscribe(read),second=a.subscribe(vi.fn());cleanups=[first,second];
 expect(live()).toHaveLength(1);const source=live()[0];
 source.dispatchEvent(new MessageEvent('activity',{data:'malformed'}));expect(read).not.toHaveBeenCalledWith(expect.objectContaining({type:'activity'}));
 first();expect(source.closed).toBe(false);second();expect(source.closed).toBe(true);
});

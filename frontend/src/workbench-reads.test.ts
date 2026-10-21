import {describe,it,expect,vi} from 'vitest';
import {singleFlight,queuedReads} from './workbench-reads';
describe('同作用域读取调度',()=>{
 it('密集刷新接纳在途响应并只排一批，操作前置读复用消息请求',async()=>{
  let resolve!:(n:number)=>void;const load=vi.fn(()=>new Promise<number>(r=>{resolve=r;}));
  const messages=singleFlight(load);const accepted:number[]=[];
  const queue=queuedReads(async()=>{accepted.push(await messages());});
  const running=queue.refresh();await queue.refresh();await queue.refresh();
  const preflight=messages();expect(load).toHaveBeenCalledTimes(1);
  resolve(4);await preflight;await Promise.resolve();await Promise.resolve();
  expect(accepted).toEqual([4]);expect(load).toHaveBeenCalledTimes(2);
  resolve(5);await running;expect(accepted).toEqual([4,5]);
 });
 it('失效作用域不会再排下一批',async()=>{
  let resolve!:()=>void;const read=vi.fn(()=>new Promise<void>(r=>{resolve=r;}));
  const queue=queuedReads(read);const running=queue.refresh();await queue.refresh();queue.dispose();
  resolve();await running;expect(read).toHaveBeenCalledTimes(1);
 });
});

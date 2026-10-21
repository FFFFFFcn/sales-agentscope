import {act,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {useLazyMessageHistory} from './useLazyMessageHistory';
const messages=(start:number,count:number)=>Array.from({length:count},(_,index)=>({message_id:`m${start+index}`}));
function History({rows=messages(0,50),scope='a',hasMore=false,loadOlder=async()=>undefined}:{
 rows?:{message_id:string}[];scope?:string;hasMore?:boolean;loadOlder?:()=>Promise<string|undefined>}){
 const history=useLazyMessageHistory(rows,scope,{hasMore,loading:false,loadOlder});
 return <><div data-testid="history" ref={history.listRef} onScroll={history.onScroll}>
  {history.rows.map(row=><div key={row.message_id} data-message-id={row.message_id}>{row.message_id}</div>)}
 </div>{history.showJumpToLatest&&<button onClick={history.jumpToLatest}>跳转到最新消息</button>}{history.hasMore&&<button onClick={()=>void history.loadMore()}>加载更早消息</button>}</>;
}
const ids=()=>Array.from(screen.getByTestId('history').children).map(row=>row.textContent);
beforeEach(()=>{
 vi.spyOn(HTMLElement.prototype,'clientHeight','get').mockImplementation(function(this:HTMLElement){return this.dataset.testid==='history'?200:0;});
 vi.spyOn(HTMLElement.prototype,'scrollHeight','get').mockImplementation(function(this:HTMLElement){return this.dataset.testid==='history'?this.children.length*40:0;});
 vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(function(this:HTMLElement){
  const list=this.closest('[data-testid="history"]') as HTMLElement|null;
  const index=list&&this!==list?Array.from(list.children).indexOf(this):0;
  const top=this===list?0:index*40-(list?.scrollTop??0);
  return {top,bottom:top+(this===list?200:40),left:0,right:100,width:100,height:40,x:0,y:top,toJSON:()=>({})};
 });
});
afterEach(()=>vi.restoreAllMocks());
it('首先按时间正序显示最新30条并定位到底部',()=>{
 render(<History/>);expect(ids()).toEqual(messages(20,30).map(row=>row.message_id));
 expect(screen.getByTestId('history').scrollTop).toBe(1000);
});
it('向上滚动先展开缓存，保持原可见消息位置且不请求上游',()=>{
 const load=vi.fn();render(<History hasMore loadOlder={load}/>);const list=screen.getByTestId('history');
 list.scrollTop=20;fireEvent.scroll(list);expect(ids()).toHaveLength(50);expect(load).not.toHaveBeenCalled();
 expect(list.scrollTop).toBe(820);expect(screen.getByText('m20').getBoundingClientRect().top).toBe(-20);
});
it('远程补页保留锚点，连续操作只发起一次读取',async()=>{
 let resolve!:(id:string)=>void;const load=vi.fn(()=>new Promise<string>(r=>resolve=r));
 const view=render(<History rows={messages(30,30)} hasMore loadOlder={load}/>);const list=screen.getByTestId('history');
 list.scrollTop=20;fireEvent.click(screen.getByRole('button'));fireEvent.click(screen.getByRole('button'));
 expect(load).toHaveBeenCalledTimes(1);
 await act(async()=>{view.rerender(<History rows={messages(0,60)} hasMore loadOlder={load}/>);resolve('m0');});
 expect(ids()).toHaveLength(60);expect(screen.getByText('m30').getBoundingClientRect().top).toBe(-20);
});
it('读取失败保留当前消息，并允许再次读取',async()=>{
 const load=vi.fn().mockRejectedValueOnce(Error('offline')).mockResolvedValueOnce(undefined);
 render(<History rows={messages(30,30)} hasMore loadOlder={load}/>);
 await act(async()=>fireEvent.click(screen.getByRole('button')));expect(ids()).toHaveLength(30);
 await act(async()=>fireEvent.click(screen.getByRole('button')));expect(load).toHaveBeenCalledTimes(2);
});
it('切换客户后只显示新客户最新消息，不接纳旧请求返回',async()=>{
 let resolve!:(id:string)=>void;const load=()=>new Promise<string>(r=>resolve=r);
 const view=render(<History rows={messages(30,30)} hasMore loadOlder={load}/>);
 fireEvent.click(screen.getByRole('button'));view.rerender(<History scope="b" rows={messages(100,50)}/>);
 await act(async()=>resolve('m0'));expect(ids()).toEqual(messages(120,30).map(row=>row.message_id));
});
it('阅读历史时新消息不会强制跳底；处于底部时继续跟随最新消息',()=>{
 const view=render(<History/>);const list=screen.getByTestId('history');list.scrollTop=400;fireEvent.scroll(list);
 view.rerender(<History rows={messages(0,51)}/>);expect(list.scrollTop).toBe(400);expect(ids()[0]).toBe('m20');
 list.scrollTop=1040;fireEvent.scroll(list);view.rerender(<History rows={messages(0,52)}/>);
 expect(list.scrollTop).toBe(1080);expect(ids().at(-1)).toBe('m51');
});

it('查看历史时显示跳转入口，点击回到底部并恢复新消息跟随',()=>{
 const view=render(<History/>);const list=screen.getByTestId('history');
 expect(screen.queryByRole('button',{name:'跳转到最新消息'})).toBeNull();
 list.scrollTop=400;fireEvent.scroll(list);
 fireEvent.click(screen.getByRole('button',{name:'跳转到最新消息'}));
 expect(list.scrollTop).toBe(1000);
 expect(screen.queryByRole('button',{name:'跳转到最新消息'})).toBeNull();
 view.rerender(<History rows={messages(0,51)}/>);expect(list.scrollTop).toBe(1040);
});
it('切换客户清除上一会话的跳转提示',()=>{
 const view=render(<History/>);const list=screen.getByTestId('history');
 list.scrollTop=400;fireEvent.scroll(list);expect(screen.getByRole('button',{name:'跳转到最新消息'})).toBeTruthy();
 view.rerender(<History scope="b" rows={messages(100,50)}/>);
 expect(screen.queryByRole('button',{name:'跳转到最新消息'})).toBeNull();
});

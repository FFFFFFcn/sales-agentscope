import {act,fireEvent,render,screen} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {useLazyCustomerRows} from './useLazyCustomerRows';
const directory=Array.from({length:95},(_,index)=>({id:index,name:`客户${index}`}));
function List({query='',scope='account-a',rows=directory,loadNextPage}:{query?:string;scope?:string;rows?:typeof directory;loadNextPage?:()=>void}){
 const filtered=rows.filter(row=>row.name.includes(query));
 const window=useLazyCustomerRows(filtered,JSON.stringify([scope,query]),loadNextPage);
 return <><div data-testid="list" ref={window.listRef} onScroll={window.onScroll}>
  {window.rows.map(row=><span key={row.id}>{row.name}</span>)}
 </div>{window.hasMore&&<button onClick={window.loadMore}>加载更多客户</button>}</>;
}
it('首屏30位，滚动到底逐批追加且不会超过总量',()=>{
 render(<List/>);const list=screen.getByTestId('list');
 Object.defineProperties(list,{scrollHeight:{configurable:true,value:2000},clientHeight:{configurable:true,value:600},scrollTop:{configurable:true,writable:true,value:1000}});
 expect(list.children).toHaveLength(30);fireEvent.scroll(list);expect(list.children).toHaveLength(30);
 list.scrollTop=1240;fireEvent.scroll(list);expect(list.children).toHaveLength(60);
 fireEvent.scroll(list);expect(list.children).toHaveLength(90);
 fireEvent.click(screen.getByRole('button',{name:'加载更多客户'}));expect(list.children).toHaveLength(95);
 expect(screen.queryByRole('button',{name:'加载更多客户'})).toBeNull();
});
it('搜索覆盖未显示客户，清除搜索重置窗口和滚动位置',()=>{
 const view=render(<List/>);expect(screen.queryByText('客户94')).toBeNull();
 view.rerender(<List query="客户94"/>);expect(screen.getByText('客户94')).toBeTruthy();
 const list=screen.getByTestId('list');list.scrollTop=500;
 view.rerender(<List/>);expect(list.children).toHaveLength(30);expect(list.scrollTop).toBe(0);
});
it('目录刷新保留展开范围，切换账号重新显示首批',()=>{
 const view=render(<List/>);fireEvent.click(screen.getByRole('button',{name:'加载更多客户'}));
 view.rerender(<List rows={[...directory]}/>);expect(screen.getByTestId('list').children).toHaveLength(60);
 view.rerender(<List scope="account-b"/>);expect(screen.getByTestId('list').children).toHaveLength(30);
});
it('筛选空结果和少量结果无需加载更多，重置后全部客户仍可达',()=>{
 const view=render(<List query="不存在"/>);expect(screen.getByTestId('list').children).toHaveLength(0);
 expect(screen.queryByRole('button',{name:'加载更多客户'})).toBeNull();
 view.rerender(<List query="客户9"/>);expect(screen.getByTestId('list').children).toHaveLength(6);
 view.rerender(<List/>);act(()=>fireEvent.click(screen.getByRole('button',{name:'加载更多客户'})));
 expect(screen.getByText('客户59')).toBeTruthy();
});
it('已读客户展开后才请求下一页，响应到达时继续显示并保留滚动位置',()=>{
 const loadNextPage=vi.fn();const view=render(<List rows={directory.slice(0,50)} loadNextPage={loadNextPage}/>);
 const list=screen.getByTestId('list');
 Object.defineProperties(list,{scrollHeight:{configurable:true,value:2000},clientHeight:{configurable:true,value:600},scrollTop:{configurable:true,writable:true,value:1240}});
 fireEvent.scroll(list);expect(list.children).toHaveLength(50);expect(loadNextPage).not.toHaveBeenCalled();
 fireEvent.scroll(list);expect(loadNextPage).toHaveBeenCalledTimes(1);
 view.rerender(<List rows={directory} loadNextPage={loadNextPage}/>);
 expect(list.children).toHaveLength(80);expect(list.scrollTop).toBe(1240);
 expect(loadNextPage).toHaveBeenCalledTimes(1);
});

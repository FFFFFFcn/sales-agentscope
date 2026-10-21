import {act,fireEvent,render,screen} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import ReceptionComposer from './ReceptionComposer';

const summary=({expanded,onToggleExpanded}:{expanded:boolean;onToggleExpanded:()=>void})=><section aria-label="运行记录">
 <button aria-expanded={expanded} onClick={onToggleExpanded}>{expanded?'收起':'向上展开'}</button><p>本轮分析内容</p>
</section>;
const composer=(aiReception=true,key='current')=><ReceptionComposer key={key} aiReception={aiReception} summary={summary}>
 <textarea aria-label="人工消息"/><button>发送</button>
</ReceptionComposer>;

it('刷新同一客户的分析保留展开状态，换客户后恢复默认高度',()=>{
 const view=render(composer());
 expect(screen.getByRole('button',{name:'向上展开'}).getAttribute('aria-expanded')).toBe('false');
 fireEvent.click(screen.getByRole('button',{name:'向上展开'}));
 view.rerender(composer());
 expect(screen.getByRole('button',{name:'收起'}).getAttribute('aria-expanded')).toBe('true');
 view.rerender(composer(true,'another'));
 expect(screen.getByRole('button',{name:'向上展开'}).getAttribute('aria-expanded')).toBe('false');
});
it('切到人工立即禁止旧操作，结束过渡后移除运行区，交回AI时恢复收起状态',()=>{
 vi.useFakeTimers();
 try{
  const view=render(composer());fireEvent.click(screen.getByRole('button',{name:'向上展开'}));
  view.rerender(composer(false));
  expect(screen.getByRole('textbox',{name:'人工消息'})).toBeTruthy();
  expect(screen.queryByRole('region',{name:'运行记录'})).toBeNull();
  expect(view.container.querySelector('.ai-composer-mask')?.hasAttribute('inert')).toBe(true);
  act(()=>vi.advanceTimersByTime(320));
  expect(view.container.querySelector('.ai-composer-mask')).toBeNull();
  view.rerender(composer());
  expect(screen.getByRole('button',{name:'向上展开'}).getAttribute('aria-expanded')).toBe('false');
 }finally{vi.useRealTimers();}
});
it('快速交回AI会取消离场清理，保持当前运行区可操作',()=>{
 vi.useFakeTimers();
 try{
  const view=render(composer());view.rerender(composer(false));
  act(()=>vi.advanceTimersByTime(100));view.rerender(composer());
  act(()=>vi.advanceTimersByTime(400));
  expect(screen.getByRole('button',{name:'向上展开'})).toBeTruthy();
  expect(view.container.querySelector('.ai-composer-mask')?.hasAttribute('inert')).toBe(false);
 }finally{vi.useRealTimers();}
});

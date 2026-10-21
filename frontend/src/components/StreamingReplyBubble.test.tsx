import {render,screen} from '@testing-library/react';
import {describe,it,expect} from 'vitest';
import StreamingReplyBubble from './StreamingReplyBubble';
describe('完整回复气泡',()=>{
 it('完整正文一次显示为一个气泡，客户页不显示同步机制',()=>{
  const {container}=render(<StreamingReplyBubble text={'第一段。\n第二段。'} requestId="r" generating={false} businessSyncState="failed"/>);
  expect(container.querySelectorAll('.message-bubble')).toHaveLength(1);
  expect(container.querySelector('.message-bubble')?.textContent).toBe('第一段。\n第二段。');
  expect(screen.queryByText('正在回复…')).toBeNull();
  expect(screen.queryByText('同步未确认')).toBeNull();
 });
 it('销售工作台在各种同步状态下均只展示完整正文',()=>{
  const {rerender}=render(<StreamingReplyBubble text="完整正文" generating={false} sales businessSyncState="pending"/>);
  expect(screen.getByText('完整正文')).toBeTruthy();
  expect(screen.queryByText('同步中')).toBeNull();
  rerender(<StreamingReplyBubble text="完整正文" generating={false} sales businessSyncState="failed"/>);
  expect(screen.getByText('完整正文')).toBeTruthy();
  expect(screen.queryByText('同步未确认')).toBeNull();
  rerender(<StreamingReplyBubble text="完整正文" generating={false} sales businessSyncState="confirmed"/>);
  expect(screen.queryByText('同步未确认')).toBeNull();
 });
});

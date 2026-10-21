import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {act,fireEvent,render,screen} from '@testing-library/react';
import CreateCustomerEntry from './CreateCustomerEntry';

beforeEach(()=>vi.useFakeTimers());
afterEach(()=>{vi.clearAllTimers();vi.useRealTimers();});
describe('创建客户入口提示',()=>{
 it('页面打开即显示Tooltip，3秒后自动隐藏',()=>{
  render(<CreateCustomerEntry createOpen={false} onCreate={vi.fn()}/>);
  expect(screen.getByRole('tooltip').textContent).toBe('点击 + 创建新客户');
  expect(document.querySelector('.ant-tour')).toBeNull();
  act(()=>vi.advanceTimersByTime(2999));
  expect(screen.getByRole('tooltip')).toBeTruthy();
  act(()=>vi.advanceTimersByTime(1));
  expect(screen.queryByRole('tooltip')).toBeNull();
 });
 it('任意位置点击立即隐藏，即使目标阻止冒泡',()=>{
  render(<><button onClick={event=>event.stopPropagation()}>其他位置</button>
   <CreateCustomerEntry createOpen={false} onCreate={vi.fn()}/></>);
  fireEvent.click(screen.getByRole('button',{name:'其他位置'}));
  expect(screen.queryByRole('tooltip')).toBeNull();
 });
 it('按下任意鼠标按钮时隐藏，并保留加号创建功能',()=>{
  const create=vi.fn();render(<CreateCustomerEntry createOpen={false} onCreate={create}/>);
  fireEvent.pointerDown(document.body,{button:2});
  expect(screen.queryByRole('tooltip')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'新建客户'}));
  expect(create).toHaveBeenCalledOnce();
 });
 it('再次打开页面重新显示，隐藏后悬停不会重新弹出',()=>{
  const view=render(<CreateCustomerEntry createOpen={false} onCreate={vi.fn()}/>);
  fireEvent.click(document.body);
  fireEvent.mouseEnter(screen.getByRole('button',{name:'新建客户'}));
  act(()=>vi.advanceTimersByTime(100));
  expect(screen.queryByRole('tooltip')).toBeNull();
  view.unmount();render(<CreateCustomerEntry createOpen={false} onCreate={vi.fn()}/>);
  expect(screen.getByRole('tooltip')).toBeTruthy();
 });
 it('直接打开创建表单时不叠加提示，关闭表单也不重复提示',()=>{
  const view=render(<CreateCustomerEntry createOpen onCreate={vi.fn()}/>);
  expect(screen.queryByRole('tooltip')).toBeNull();
  view.rerender(<CreateCustomerEntry createOpen={false} onCreate={vi.fn()}/>);
  expect(screen.queryByRole('tooltip')).toBeNull();
 });
});

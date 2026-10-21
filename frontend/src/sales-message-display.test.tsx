import {render,screen} from '@testing-library/react';
import {describe,expect,it} from 'vitest';
import {salesMessageDisplay} from './sales-message-display';
import DeliveredMessageContent from './components/DeliveredMessageContent';
import {messageLineBreaks} from './message-line-breaks';

describe('销售正文展示',()=>{
 it('转义换行按换行展示，小程序口令和网址参数保持原文',()=>{
  const code='#小程序://标邦云/i2TXP0tLmavYcJI';
  const url='https://example.com/a?text=%5Cn&qty=1';
  for(const escaped of ['\\n','\\\\n','\\r\\n','\\\\r\\\\n','\n']){
   expect(messageLineBreaks(`链接：${escaped}${code}`)).toBe(`链接：\n${code}`);
   expect(salesMessageDisplay(`链接：${escaped}${code}`)).toBe(`链接：\n${code}`);
  }
  const content=`链接：\\\\n${code}\n${url}`;
  const {container}=render(<DeliveredMessageContent content={content}/>);
  expect(container.textContent).toBe(`链接：\n${code}\n${url}`);
  expect(screen.getByRole('link').getAttribute('href')).toBe(url);
  expect(content).toContain('\\\\n');
 });
 it('历史销售消息缺少链接元数据时仍渲染为新选项卡链接',()=>{
  const url='https://m.xcjk.com/pages/prod/prod?prodid=274967&clientId=LSKV0E&m=';
  render(<DeliveredMessageContent content={`好的，下单链接如下：\n\n${url}`} approvedUrls={[]} sales/>);
  const link=screen.getByRole('link');
  expect(link.textContent).toBe(url);
  expect(link.getAttribute('href')).toBe(url);
  expect(link.getAttribute('target')).toBe('_blank');
  expect(link.getAttribute('rel')).toBe('noopener noreferrer');
 });
 it('隐藏普通中英文句号，保留问号、感叹号、省略号和小数',()=>{
  expect(salesMessageDisplay('收到。可以参考 3.5 和0.25。Ready. 还疼吗？是的！等一下……嗯...'))
   .toBe('收到可以参考 3.5 和0.25Ready 还疼吗？是的！等一下……嗯...');
 });
 it('完整链接中的点和小程序地址保持原文，包括路径结尾的点',()=>{
  const url='https://store.example.com/v1.2/item?price=3.50&ref=a.b.';
  expect(salesMessageDisplay(`购买链接：${url}。还有 #小程序://shop.example/path.v1。`))
   .toBe(`购买链接：${url}还有 #小程序://shop.example/path.v1`);
 });
 it('只改变销售展示，链接的目标不变，客户与欢迎正文保持原文',()=>{
  const url='https://store.example.com/v1.2';
  const {rerender}=render(<DeliveredMessageContent content={`收到。${url}。你看一下。`} approvedUrls={[url]} sales/>);
  expect(screen.getByRole('link').getAttribute('href')).toBe(url);
  expect(screen.getByRole('link').getAttribute('target')).toBe('_blank');
  expect(screen.getByRole('link').getAttribute('rel')).toBe('noopener noreferrer');
  expect(screen.getByRole('link').parentElement?.textContent).toBe(`收到${url}你看一下`);
  rerender(<DeliveredMessageContent content="您好，很高兴为您服务。"/>);
  expect(screen.getByText('您好，很高兴为您服务。')).toBeTruthy();
 });
 it('来源明确的完整链接末尾英文点不被话术展示过滤删除',()=>{
  const url='https://store.example.com/item.';
  render(<DeliveredMessageContent content={`${url}。`} approvedUrls={[url]} sales/>);
  expect(screen.getByRole('link').getAttribute('href')).toBe(url);
  expect(screen.getByRole('link').textContent).toBe(url);
 });
});

import {describe,expect,it} from 'vitest';
import {messageTextParts,safeHttpUrl} from './business-message-links';

describe('顾问消息链接',()=>{
 it('多链接、换行和中文标点不丢原文，来源匹配的地址可点击',()=>{
  const text='查看 https://shop.example/a?sku=1。\n也可用 http://shop.example/b，确认后再选择。';
  const parts=messageTextParts(text,['https://shop.example/a?sku=1','http://shop.example/b']);
  expect(parts.map(row=>row.text).join('')).toBe(text);
  expect(parts.flatMap(row=>row.href?[row.href]:[])).toEqual(['https://shop.example/a?sku=1','http://shop.example/b']);
 });
 it('历史消息缺少来源元数据时仍可点击，完整保留查询参数',()=>{
  const text='https://m.xcjk.com/pages/prod/prod?prodid=274967&clientId=LSKV0E&m=';
  expect(messageTextParts(text,[])).toEqual([{text,href:text}]);
  expect(messageTextParts(text,['https://known.example/pay'])).toEqual([{text,href:text}]);
 });
 it('拒绝脚本协议和带用户密码的URL，不执行HTML',()=>{
  for(const input of ['javascript:alert(1)','data:text/html,test','file:///tmp/test','https://user:password@example.com'])
   expect(safeHttpUrl(input)).toBeNull();
  const text='<script>alert(1)</script> javascript:alert(1)';
  expect(messageTextParts(text)).toEqual([{text}]);
 });
 it('URL 后英文括号与标点保持文本，合法参数值不改写',()=>{
  const text='入口(https://example.com/a?q=%E4%B8%AD&qty=1).';
  const parts=messageTextParts(text,['https://example.com/a?q=%E4%B8%AD&qty=1']);
  expect(parts.map(row=>row.text).join('')).toBe(text);
  expect(parts.find(row=>row.href)?.href).toBe('https://example.com/a?q=%E4%B8%AD&qty=1');
 });
});

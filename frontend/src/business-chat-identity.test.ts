import {describe,expect,it} from 'vitest';
import {canSendBusinessChat,requestedChatCustomer,selectedChatCustomer} from './business-chat-identity';

const directory=[{customer_id:'17'},{customer_id:'18'}];
const visible=(id:string)=>id!=='5';
describe('客户页身份边界',()=>{
 it('显式空ID、目录外ID和隐藏ID不能回退其他客户',()=>{
  for(const requested of ['', '99', '5'])
   expect(selectedChatCustomer(requested,'17',directory,visible)).toBe('');
  expect(selectedChatCustomer('18','17',directory,visible)).toBe('18');
  expect(selectedChatCustomer(null,'',directory,visible)).toBe('17');
 });
 it('URL 解码完整并区分未指定和无效空ID',()=>{
  expect(requestedChatCustomer('#/chat')).toBeNull();
  expect(requestedChatCustomer('#/chat?customer_id=')).toBe('');
  expect(requestedChatCustomer('#/chat?customer_id=17&create=1')).toBe('17');
 });
 it('点击、回车和重试均须匹配实时URL及服务器固定会话身份',()=>{
  const conversation={customer_id:'17',conversation_id:'29'};
  expect(canSendBusinessChat('17','17',conversation)).toBe(true);
  expect(canSendBusinessChat('17',null,conversation)).toBe(true);
  expect(canSendBusinessChat('17','18',conversation)).toBe(false);
  expect(canSendBusinessChat('18','18',conversation)).toBe(false);
  expect(canSendBusinessChat('17','17',null)).toBe(false);
  expect(canSendBusinessChat('17','17',{...conversation,conversation_id:''})).toBe(false);
 });
});

 it('allows simulation only for upstream demo customers',()=>{
  const identity={customer_id:'1',conversation_id:'2',source_kind:'business_api'};
  expect(canSendBusinessChat('1','1',identity)).toBe(false);
  expect(canSendBusinessChat('1','1',{...identity,is_demo:true})).toBe(true);
 });

 it('permits an existing business customer to send into its shared web conversation',()=>{
  const c={customer_id:'354',conversation_id:'352',source_kind:'business_api',delivery_channel:'web',is_demo:false};
  expect(canSendBusinessChat('354','354',c)).toBe(true);
  expect(canSendBusinessChat('355','354',c)).toBe(false);
 });

it('目录尚未加载完时保留深链接客户，完整目录缺失时仍拒绝',()=>{
 expect(selectedChatCustomer('99','',[{customer_id:'17'}],()=>true,true)).toBe('99');
 expect(selectedChatCustomer('99','',[{customer_id:'17'}],()=>true,false)).toBe('');
 expect(selectedChatCustomer(null,'99',[{customer_id:'17'}],()=>true,true)).toBe('99');
});

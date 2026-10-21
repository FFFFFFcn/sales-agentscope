import {describe,expect,it} from 'vitest';
import {conversationPreview,customerDisplayName,customerViewMessages,isWaitingForReply,scenarioName} from './customer-chat';
import type {Config,Customer,Detail,Job,Message} from './api';

const stamp='2026-09-22T10:00:00+08:00';
function job(overrides:Partial<Job>={}):Job{
 return {id:'job-1',customer_id:'wb-1',type:'message',status:'completed',phase:'committed',created_at:stamp,updated_at:stamp,...overrides};
}
function message(overrides:Partial<Message>):Message{
 return {id:'m-1',role:'user',content:'我想再买一盒',status:'received',created_at:stamp,job_id:'job-1',...overrides};
}
function detail(messages:Message[],jobs:Job[]=[]):Detail{
 return {customer:{} as Customer,state:{},history:[],messages,jobs,pending:null,display:null,orders:[]};
}
describe('客户对话页读数（客户视角）',()=>{
 it('客户消息在右、顾问回复在左，系统事件与未送达回复不渲染',()=>{
  const detailRow=detail([
   message({id:'m-system',role:'system',content:'模拟支付',status:'submitted'}),
   message({id:'m-user',role:'user',content:'我想再买一盒',status:'received'}),
   message({id:'m-failed',role:'assistant',content:'发送失败的候选回复',status:'send_failed'}),
   message({id:'m-cancelled',role:'assistant',content:'已取消的回复',status:'cancelled'}),
   message({id:'m-ai',role:'assistant',content:'我帮您核对一下规格',status:'sent'}),
   message({id:'m-sales',role:'sales',content:'我帮您核对规格和数量',status:'sent',job_id:'job-sales'}),
  ],[job(),job({id:'job-sales',type:'sales_reply',phase:'local'})]);
  const rows=customerViewMessages(detailRow);
  expect(rows.map(row=>row.id)).toEqual(['m-user','m-ai','m-sales']);
  expect(rows.map(row=>row.side)).toEqual(['out','in','in']);
  expect(rows.map(row=>row.content)).toEqual(['我想再买一盒','我帮您核对一下规格','我帮您核对规格和数量']);
 });
 it('排队轮次的回复按真正发出的时间显示',()=>{
  const sent='2026-09-22T10:05:00+08:00';
  const rows=customerViewMessages(detail([message({id:'m-ai',role:'assistant',content:'第二条回复',status:'sent_pending_commit',job_id:'job-2'})],[job({id:'job-2',sent_at:sent})]));
  expect(rows[0].created_at).toBe(sent);
 });
 it('逐条送达时间决定客户视角的消息顺序',()=>{
  const rows=customerViewMessages(detail([
   message({id:'u1',role:'user',content:'第一问',created_at:'2026-09-22T10:00:00+08:00'}),
   message({id:'a1',role:'assistant',content:'重试后送达',status:'sent',created_at:'2026-09-22T09:59:00+08:00',sent_at:'2026-09-22T10:05:00+08:00'}),
   message({id:'u2',role:'user',content:'补充信息',created_at:'2026-09-22T10:03:00+08:00'}),
   message({id:'a2',role:'assistant',content:'第二段回复',status:'sent_pending_commit',created_at:'2026-09-22T09:59:00+08:00',sent_at:'2026-09-22T10:06:00+08:00'}),
  ],[job({sent_at:'2026-09-22T10:10:00+08:00'})]));
  expect(rows.map(row=>row.id)).toEqual(['u1','u2','a1','a2']);
  expect(rows.map(row=>row.created_at).slice(-2)).toEqual(['2026-09-22T10:05:00+08:00','2026-09-22T10:06:00+08:00']);
 });
 it('图片随消息进入客户视角',()=>{
  const image={id:'img-1',name:'a.png',mime:'image/png',size:10,url:'/api/customers/wb-1/images/img-1',frame_count:1};
  const rows=customerViewMessages(detail([message({id:'m-user',images:[image]})]));
  expect(rows[0].images.map(item=>item.url)).toEqual([image.url]);
 });
 it('有轮次在收集、排队或运行时提示对方正在输入',()=>{
  for(const status of ['collecting','batched','queued','running']) expect(isWaitingForReply(detail([],[job({status})]))).toBe(true);
  for(const status of ['collecting','queued','running']) expect(isWaitingForReply(detail([],[job({type:'reception',status})]))).toBe(false);
  expect(isWaitingForReply(detail([],[job({status:'completed'})]))).toBe(false);
  expect(isWaitingForReply(undefined)).toBe(false);
 });
 it('人工接待时，客户发出消息后持续显示输入占位直到顾问回复送达',()=>{
  const pending=detail([message({id:'customer-question'})]);
  pending.customer={reception:'human'} as Customer;
  expect(isWaitingForReply(pending)).toBe(true);
  pending.messages.push(message({id:'human-reply',role:'sales',content:'收到，我来处理',status:'sent',
   sent_at:'2026-09-22T10:01:00+08:00'}));
  expect(isWaitingForReply(pending)).toBe(false);
 });
});
describe('客户对话页左栏',()=>{
 it('预览按客户视角标注发送方',()=>{
  expect(conversationPreview({id:'wb-1',last_message:{role:'user',content:'看到消息回我一下',created_at:stamp}} as Customer)).toBe('我：看到消息回我一下');
  expect(conversationPreview({id:'wb-1',last_message:{role:'assistant',content:'好的，今天之内给您回复。',created_at:stamp}} as Customer)).toBe('顾问：好的，今天之内给您回复。');
  expect(conversationPreview({id:'wb-1'} as Customer)).toBe('暂无消息');
  expect(conversationPreview(undefined)).toBe('暂无消息');
 });
 it('标签取场景名，未知场景回退到测试客户',()=>{
  const config={scenarios:[{id:'new',name:'首次咨询',description:''},{id:'repurchase',name:'历史复购',description:''}]} as Config;
  expect(scenarioName(config,'repurchase')).toBe('历史复购');
  expect(scenarioName(config,'unknown')).toBe('测试客户');
  expect(scenarioName(undefined,'new')).toBe('测试客户');
 });
 it('客户名优先用微信名',()=>{
  expect(customerDisplayName({id:'wb-1',name:'小林',username:'林女士'} as Customer)).toBe('林女士');
  expect(customerDisplayName({id:'wb-1',name:'小林'} as Customer)).toBe('小林');
  expect(customerDisplayName(undefined)).toBe('客户');
 });
});

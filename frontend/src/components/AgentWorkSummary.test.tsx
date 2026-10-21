import {expect,it,vi} from 'vitest';
import {render,screen,within,fireEvent} from '@testing-library/react';
import type {WorkSummary} from '../work-summary';
import AgentWorkSummary from './AgentWorkSummary';

const summary=(text='客户询价，尚未选择套餐。'):WorkSummary=>({
 binding:{customer_id:'summary-customer',conversation_id:'summary-conversation',profile_id:'summary-profile',
  request_id:'summary-request',through_message_key:'summary-message',through_message_seq:1,
  control_version:1,business_control_version:1},
 phase:'visible',customer_message:'3个疗程可以吃多久，一共多少钱？',intent:'询问疗程与价格',summary:text,
 decisions:[{id:'purchase_intent',label:'购买意向',status:'completed',conclusion:'一般咨询，20/100',
  evidence:[{quote:'3个疗程可以吃多久，一共多少钱？'}],rule:'询问数量不代表已经选择套餐。',change:null}],
 action_suggestion:'先核对疗程资料再回答',persistence_status:'saved',delivery_status:'confirmed',
 runtime_steps:[{id:'received',label:'接收消息',status:'completed',at:'2026-10-19T19:01:33+08:00'},
  {id:'analysis',label:'分析与接待',status:'completed',at:'2026-10-19T19:01:58+08:00'},
  {id:'summary',label:'汇总结果',status:'completed',at:'2026-10-19T19:02:00+08:00'},
  {id:'delivery',label:'回复同步',status:'completed',at:'2026-10-19T19:02:08+08:00'}],
 reception:{conclusion:'识别为疗程时长和价格咨询',details:['咨询3个疗程；本轮未选择购买套餐'],evidence:[]},
 reply_text:'3个疗程共18瓶，能用36天，合计1278元。',
});

it('默认展开本轮依据、接待结果、建议和实际回复，保留原话定位',()=>{
 const locate=vi.fn();
 render(<AgentWorkSummary summary={summary()} hasCustomerTurn canLocateEvidence={()=>true} onLocateEvidence={locate}/>);
 const content=screen.getByRole('region',{name:'本轮分析内容'});
 for(const text of ['一般咨询，20/100','询问数量不代表已经选择套餐。','识别为疗程时长和价格咨询','先核对疗程资料再回答','3个疗程共18瓶，能用36天，合计1278元。'])expect(within(content).getByText(text)).toBeTruthy();
 expect(within(content).getByText('实际回复')).toBeTruthy();
 fireEvent.click(within(content).getByRole('button',{name:'定位消息'}));
 expect(locate).toHaveBeenCalledWith({quote:'3个疗程可以吃多久，一共多少钱？',message_key:'summary-message'});
 expect(screen.queryByRole('dialog')).toBeNull();
 expect(screen.queryByText('分析保存')).toBeNull();
 expect(screen.queryByText('待核实事项')).toBeNull();
});
it('步骤完成只读取阶段记录，兼容旧数据时不从visible推断全部完成',()=>{
 const value=summary();delete value.runtime_steps;
 render(<AgentWorkSummary summary={value} hasCustomerTurn/>);
 const steps=screen.getByRole('list',{name:'本轮运行进度'});
 expect(within(steps).getAllByText('暂无记录')).toHaveLength(4);
 expect(within(steps).queryByText('已完成')).toBeNull();
});
it('未确认投递的回复标记为拟回复，失败和未发送阶段分别可见',()=>{
 const value=summary();value.delivery_status='not_sent';value.runtime_steps![2].status='failed';value.runtime_steps![3].status='not_sent';
 render(<AgentWorkSummary summary={value} hasCustomerTurn/>);
 expect(screen.getByText('拟回复')).toBeTruthy();expect(screen.queryByText('实际回复')).toBeNull();
 const steps=screen.getByRole('list',{name:'本轮运行进度'});
 expect(within(steps).getByText('失败')).toBeTruthy();expect(within(steps).getByText('未发送')).toBeTruthy();
});
it('更新同轮长内容保留阅读位置，换轮后从正文开头显示',()=>{
 const value=summary(),view=render(<AgentWorkSummary summary={value} hasCustomerTurn/>);
 const content=screen.getByRole('region',{name:'本轮分析内容'});content.scrollTop=22;
 const long='下一步建议提供已有的购买入口。'.repeat(30);
 view.rerender(<AgentWorkSummary summary={{...value,action_suggestion:long}} hasCustomerTurn/>);
 expect(content.scrollTop).toBe(22);expect(within(content).getByText(long)).toBeTruthy();
 view.rerender(<AgentWorkSummary summary={{...value,binding:{...value.binding,request_id:'next-request'}}} hasCustomerTurn/>);
 expect(content.scrollTop).toBe(0);
});
it.each([
 [{hasCustomerTurn:false},'等待客户消息'],
 [{hasCustomerTurn:true,loading:true},'正在读取运行动态…'],
 [{hasCustomerTurn:true,processing:true},'正在分析本轮消息…'],
 [{hasCustomerTurn:true,readError:true},'运行动态读取失败'],
 [{hasCustomerTurn:true},'本轮暂无分析记录'],
] as const)('正确区分空态、读取和分析状态 %j',(props,text)=>{
 render(<AgentWorkSummary summary={null} {...props}/>);
 expect(screen.getByRole('status').textContent).toBe(text);
});

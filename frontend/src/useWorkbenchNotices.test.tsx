import {describe,it,expect} from 'vitest';
import {App} from 'antd';
import {renderHook,screen,waitFor} from '@testing-library/react';
import {panelFingerprint,useWorkbenchNotices} from './useWorkbenchNotices';

const wrapper=({children}:{children:React.ReactNode})=><App>{children}</App>;
const inbound=(seq:number,role='customer')=>({message_id:`m${seq}`,role,seq,sent_at:`2026-10-06T06:00:${String(seq).padStart(2,'0')}Z`});
const panel=(intent='待了解',revision=1)=>({customer:{name:'小林'},dynamics:{intent,analysis_revision:revision,analyzed_at:`time-${revision}`}});
const initial:Parameters<typeof useWorkbenchNotices>[0]={scope:'17:chat-17',messages:[inbound(1)],panelContent:panel(),panelReady:true};

describe('工作台消息提醒',()=>{
 it('首次加载与重复刷新不弹提醒；新客户消息弹分析提醒且不重复堆叠',async()=>{
  const {rerender}=renderHook(useWorkbenchNotices,{wrapper,initialProps:initial});
  rerender({...initial,messages:[inbound(1)],panelContent:panel()});
  expect(screen.queryByText('AI销售正在分析用户意图')).toBeNull();
  expect(screen.queryByText('客户情况已更新')).toBeNull();
  const next={...initial,messages:[inbound(1),inbound(2)]};
  rerender(next);
  expect(await screen.findByText('AI销售正在分析用户意图')).toBeTruthy();
  rerender({...next,messages:[inbound(1),inbound(2)]});
  expect(screen.getAllByText('AI销售正在分析用户意图')).toHaveLength(1);
 });
 it('AI与人工回复、历史消息加载不触发客户入站提醒',()=>{
  const {rerender}=renderHook(useWorkbenchNotices,{wrapper,initialProps:initial});
  rerender({...initial,messages:[inbound(0),inbound(1),inbound(2,'ai'),inbound(3,'human')]});
  expect(screen.queryByText('AI销售正在分析用户意图')).toBeNull();
 });
 it('面板在待分析时不报成功，确认实际更新后用成功提示替换分析提示',async()=>{
  const {rerender}=renderHook(useWorkbenchNotices,{wrapper,initialProps:initial});
  const next={...initial,messages:[inbound(1),inbound(2)],panelContent:panel('咨询价格',2),panelReady:false};
  rerender(next);
  expect(await screen.findByText('AI销售正在分析用户意图')).toBeTruthy();
  expect(screen.queryByText('客户情况已更新')).toBeNull();
  rerender({...next,panelReady:true});
  expect(await screen.findByText('客户情况已更新')).toBeTruthy();
  await waitFor(()=>expect(screen.queryByText('AI销售正在分析用户意图')).toBeNull());
  rerender({...next,panelReady:true,panelContent:panel('咨询价格',3)});
  expect(screen.getAllByText('客户情况已更新')).toHaveLength(1);
 });
 it('仅元数据变化不弹成功，客户资料实际变化会提示',async()=>{
  const {rerender}=renderHook(useWorkbenchNotices,{wrapper,initialProps:initial});
  rerender({...initial,panelContent:panel('待了解',2)});
  expect(screen.queryByText('客户情况已更新')).toBeNull();
  rerender({...initial,panelContent:{...panel(),customer:{name:'小林',gender:0}}});
  expect(await screen.findByText('客户情况已更新')).toBeTruthy();
 });
 it('切换客户、断线后的首次载入不把历史数据当新消息',()=>{
  const {rerender}=renderHook(useWorkbenchNotices,{wrapper,initialProps:initial});
  rerender({...initial,scope:'18:chat-18',messages:[inbound(20)],panelContent:panel('我要购买',4)});
  expect(screen.queryByText('AI销售正在分析用户意图')).toBeNull();
  expect(screen.queryByText('客户情况已更新')).toBeNull();
 });
 it('短暂读取失败不丢失比较基线，恢复后识别新消息与面板更新',async()=>{
  const {rerender}=renderHook(useWorkbenchNotices,{wrapper,initialProps:initial});
  rerender({...initial,panelContent:null,panelReady:false});
  rerender({...initial,panelContent:panel('想购买',2)});
  expect(await screen.findByText('客户情况已更新')).toBeTruthy();
 });
 it('对象属性顺序和分析修订变化不算内容更新',()=>{
  expect(panelFingerprint({a:1,b:2,dynamics:{intent:'购买',analysis_revision:1,profile_version:1}}))
   .toBe(panelFingerprint({dynamics:{profile_version:2,analysis_revision:2,intent:'购买'},b:2,a:1}));
 });
});

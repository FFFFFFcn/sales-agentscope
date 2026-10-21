import {describe,expect,it} from 'vitest';
import {INTERNAL_SECTIONS,hiddenInBuildTitles,showInternalSection} from './sections';

describe('内部区块可见范围',()=>{
 it('开发态保留全部内部区块',()=>{
  for(const key of Object.keys(INTERNAL_SECTIONS) as (keyof typeof INTERNAL_SECTIONS)[]){
   expect(showInternalSection(key,true)).toBe(true);
  }
 });
 it('构建产物默认隐藏标记为内部调试的区块',()=>{
  expect(showInternalSection('nextStage',false)).toBe(false);
  expect(showInternalSection('scoreEntry',false)).toBe(false);
  expect(showInternalSection('opportunityRecords',false)).toBe(false);
  expect(showInternalSection('runObservability',false)).toBe(false);
  expect(hiddenInBuildTitles()).toEqual([
   '顶栏「本地联调」标签','顶栏刷新状态按钮','顶栏 Dify 日志入口','未读角标演示标签',
   '距离下一阶段提示','当前分数与计分详情','购买机会与订单','业务记录与运行详情',
  ]);
  expect(showInternalSection('topbarLocalTag',false)).toBe(false);
  expect(showInternalSection('topbarRefresh',false)).toBe(false);
  expect(showInternalSection('topbarDifyLog',false)).toBe(false);
  expect(showInternalSection('unreadBadgeDemo',false)).toBe(false);
 });
 it('业务内容默认在两端都显示',()=>{
  for(const key of ['profileCard','stageProgress','salesDynamics','receptionCard'] as const){
   expect(showInternalSection(key,false)).toBe(true);
  }
 });
 it('每个区块都有中文名称，便于按需调整',()=>{
  expect(INTERNAL_SECTIONS.opportunityRecords.title).toBe('购买机会与订单');
  expect(INTERNAL_SECTIONS.runObservability.title).toBe('业务记录与运行详情');
  expect(INTERNAL_SECTIONS.scoreEntry.title).toBe('当前分数与计分详情');
  expect(INTERNAL_SECTIONS.nextStage.title).toBe('距离下一阶段提示');
  for(const key of Object.keys(INTERNAL_SECTIONS) as (keyof typeof INTERNAL_SECTIONS)[]){
   expect(INTERNAL_SECTIONS[key].title.trim().length).toBeGreaterThan(0);
  }
 });
});

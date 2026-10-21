import {describe,expect,it} from 'vitest';
import {DEMO_LABEL,DEMO_MODULES,demoTag} from './demo';

describe('本地演示模块标注',()=>{
 it('每个演示模块都有名称与原因',()=>{
  const keys=Object.keys(DEMO_MODULES);
  expect(keys).toEqual(['unread','scripts','resources','assistant','profileEdit']);
  for(const key of keys as (keyof typeof DEMO_MODULES)[]){
   expect(DEMO_MODULES[key].title).toBeTruthy();
   expect(DEMO_MODULES[key].reason).toBeTruthy();
   expect(demoTag(key)).toContain(DEMO_LABEL);
  }
 });
 it('标签始终以本地演示开头，避免与真实数据混淆',()=>{
  expect(demoTag('unread')).toBe(`${DEMO_LABEL} · 未读角标`);
  expect(demoTag('assistant')).toContain('对话 AI 助手');
 });
});

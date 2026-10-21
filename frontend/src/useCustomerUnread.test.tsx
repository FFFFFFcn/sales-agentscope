import {act,renderHook} from '@testing-library/react';
import {beforeEach,afterEach,describe,expect,it,vi} from 'vitest';
import {useCustomerUnread} from './useCustomerUnread';
import {employeeScope} from './human-outbox';
import {readUnreadMarkers,unreadFingerprint,unreadStorageKey} from './customer-unread';

const row={customer_id:'17',unread_count:3,last_message:{preview:'你好',sent_at:'2026-10-16T01:00:00Z'}};
const next={...row,unread_count:4,last_message:{preview:'新消息',sent_at:'2026-10-16T01:01:00Z'}};
const scope=employeeScope({user_id:'2',enterprise_id:'5',connection_id:'business'});
beforeEach(()=>{localStorage.clear();vi.spyOn(document,'hidden','get').mockReturnValue(false);});
afterEach(()=>vi.restoreAllMocks());

describe('conversation unread lifecycle',()=>{
 it('does not clear on selection; clears after the accepted conversation is rendered',()=>{
  const {result}=renderHook(()=>useCustomerUnread(scope,'17'));
  expect(result.current.unreadCount(row)).toBe(3);
  expect(readUnreadMarkers(scope)).toEqual({});
  act(()=>result.current.acceptSnapshot(row));
  expect(result.current.unreadCount(row)).toBe(0);
  expect(readUnreadMarkers(scope)['17']).toBe(unreadFingerprint(row));
  expect(result.current.unreadCount({...row,customer_id:'18'})).toBe(3);
 });
 it('keeps hidden-page messages unread until the page becomes visible',()=>{
  const hidden=vi.spyOn(document,'hidden','get').mockReturnValue(true);
  const {result}=renderHook(()=>useCustomerUnread(scope,'17'));
  act(()=>result.current.acceptSnapshot(row));
  expect(result.current.unreadCount(row)).toBe(3);
  expect(readUnreadMarkers(scope)).toEqual({});
  hidden.mockReturnValue(false);
  act(()=>document.dispatchEvent(new Event('visibilitychange')));
  expect(result.current.unreadCount(row)).toBe(0);
 });
 it('restores persisted reads after remount and restores unread when the message changes',()=>{
  const first=renderHook(()=>useCustomerUnread(scope,'17'));
  act(()=>first.result.current.acceptSnapshot(row));first.unmount();
  const {result}=renderHook(()=>useCustomerUnread(scope,'18'));
  expect(result.current.unreadCount(row)).toBe(0);
  expect(result.current.unreadCount(next)).toBe(4);
 });
 it('isolates employee, enterprise and business connection even for the same customer ID',()=>{
  const {result,rerender}=renderHook(({account})=>useCustomerUnread(account,'17'),{initialProps:{account:scope}});
  act(()=>result.current.acceptSnapshot(row));
  for(const identity of [{user_id:'3',enterprise_id:'5',connection_id:'business'},
   {user_id:'2',enterprise_id:'6',connection_id:'business'},
   {user_id:'2',enterprise_id:'5',connection_id:'another'}]){
   rerender({account:employeeScope(identity)});expect(result.current.unreadCount(row)).toBe(3);
  }
  rerender({account:scope});expect(result.current.unreadCount(row)).toBe(0);
 });
 it('ignores late loads and requires a fresh successful load after revisiting a customer',()=>{
  const {result,rerender}=renderHook(({id})=>useCustomerUnread(scope,id),{initialProps:{id:'17'}});
  const late=result.current.acceptSnapshot;
  act(()=>result.current.acceptSnapshot(row));
  rerender({id:'18'});
  act(()=>late(next));expect(result.current.unreadCount(next)).toBe(4);
  rerender({id:'17'});
  act(()=>document.dispatchEvent(new Event('visibilitychange')));
  expect(result.current.unreadCount(next)).toBe(4);
  act(()=>late(next));expect(result.current.unreadCount(next)).toBe(4);
  act(()=>result.current.acceptSnapshot(next));expect(result.current.unreadCount(next)).toBe(0);
 });
 it('does not clear a newer directory message using an older loaded snapshot',()=>{
  const hidden=vi.spyOn(document,'hidden','get').mockReturnValue(true);
  const {result}=renderHook(()=>useCustomerUnread(scope,'17'));
  act(()=>result.current.acceptSnapshot(row));
  hidden.mockReturnValue(false);act(()=>document.dispatchEvent(new Event('visibilitychange')));
  expect(result.current.unreadCount(next)).toBe(4);
 });
 it('reads updates from another tab for the same account',()=>{
  const {result}=renderHook(()=>useCustomerUnread(scope,'18'));
  localStorage.setItem(unreadStorageKey(scope),JSON.stringify({'17':unreadFingerprint(row)}));
  act(()=>window.dispatchEvent(new StorageEvent('storage',{key:unreadStorageKey(scope)})));
  expect(result.current.unreadCount(row)).toBe(0);
 });
 it('keeps reads in memory if browser storage writes are unavailable',()=>{
  vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw new Error('storage disabled');});
  const {result}=renderHook(()=>useCustomerUnread(scope,'17'));
  act(()=>result.current.acceptSnapshot(row));expect(result.current.unreadCount(row)).toBe(0);
  expect(result.current.unreadCount(next)).toBe(4);
 });
});

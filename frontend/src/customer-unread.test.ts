import {describe,it,expect} from 'vitest';
import {unreadFingerprint,visibleUnreadCount} from './customer-unread';
describe('customer unread markers',()=>{
 const row={customer_id:'one',unread_count:3,last_message:{preview:'hello',sent_at:'2026-10-16T01:00:00Z'}};
 it('clears only the read customer snapshot',()=>{
  const read={one:unreadFingerprint(row)};
  expect(visibleUnreadCount(row,read)).toBe(0);
  expect(visibleUnreadCount({...row,customer_id:'two'},read)).toBe(3);
 });
 it('shows unread again for a new message or changed count',()=>{
  const read={one:unreadFingerprint(row)};
  expect(visibleUnreadCount({...row,last_message:{...row.last_message,sent_at:'2026-10-16T02:00:00Z'}},read)).toBe(3);
  expect(visibleUnreadCount({...row,unread_count:4},read)).toBe(4);
 });
});

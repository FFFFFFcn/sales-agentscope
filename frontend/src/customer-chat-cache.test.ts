import {beforeEach,it,expect,vi,afterEach} from 'vitest';
import {readChatCache,saveChatCache} from './customer-chat-cache';
const history={customer_id:'17',conversation_id:'c17',items:[{message_id:'m1',role:'customer',content:'你好'}],local_visible:[]};
beforeEach(()=>localStorage.clear());
afterEach(()=>vi.restoreAllMocks());
it('persists history and isolates employee, connection and customer',()=>{
 saveChatCache('employee-a','17',history);
 expect(readChatCache('employee-a','17')).toEqual(history);
 expect(readChatCache('employee-b','17')).toBeNull();
 expect(readChatCache('employee-a','18')).toBeNull();
 saveChatCache('employee-a','18',history);
 expect(readChatCache('employee-a','18')).toBeNull();
});
it('expires after 24 hours and tolerates corrupt or unavailable storage',()=>{
 saveChatCache('a','17',history);
 vi.spyOn(Date,'now').mockReturnValue(Date.now()+86400001);
 expect(readChatCache('a','17')).toBeNull();
 localStorage.setItem('ai-sales-chat-cache-v1','broken');
 expect(readChatCache('a','17')).toBeNull();
 vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw new Error('quota');});
 expect(()=>saveChatCache('a','17',history)).not.toThrow();
});
it('keeps only 99 recent customers and replaces old conversation data',()=>{
 for(let i=0;i<100;i++)saveChatCache('a',String(i),{...history,customer_id:String(i)});
 expect(readChatCache('a','0')).toBeNull();
 expect(JSON.parse(localStorage.getItem('ai-sales-chat-cache-v1')!)).toHaveLength(99);
 expect(readChatCache('a','99')).toBeTruthy();
 saveChatCache('a','99',{...history,customer_id:'99',conversation_id:'new'});
 expect(readChatCache<any>('a','99').conversation_id).toBe('new');
});
it('bounds retained messages and total browser storage',()=>{
 const items=Array.from({length:250},(_,index)=>({message_id:String(index),role:'customer',content:'正文'}));
 saveChatCache('a','17',{...history,items,local_visible:items});
 const cached=readChatCache<typeof history>('a','17')!;
 expect(cached.items.length+cached.local_visible.length).toBe(200);
 expect(cached.items[0].message_id).toBe('50');
 saveChatCache('a','18',{...history,customer_id:'18',items:[{message_id:'big',role:'customer',content:'字'.repeat(400000)}]});
 expect(new Blob([localStorage.getItem('ai-sales-chat-cache-v1')!]).size).toBeLessThanOrEqual(1024*1024);
});

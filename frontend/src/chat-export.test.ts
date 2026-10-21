import {describe,it,expect} from 'vitest';
import {readExportMessages,chatExportText} from './chat-export';
const row=(id:string,seq:number)=>({message_id:id,seq,role:'customer',content:`消息${seq}`,sent_at:'2026-10-16T07:00:00Z'});
const page=(items:ReturnType<typeof row>[],more=false,cursor:number|null=null)=>({customer_id:'419',conversation_id:'c',items,local_visible:[],has_more:more,next_before_seq:cursor});
describe('chat export',()=>{
 it('loads all pages, removes duplicates and orders oldest first',async()=>{
  const cursors:(number|undefined)[]=[];
  const result=await readExportMessages('419','c',async cursor=>{cursors.push(cursor);return cursor===undefined?page([row('b',2),row('c',3)],true,2):page([row('a',1),row('b',2)]);});
  expect(cursors).toEqual([undefined,2]);expect(result.map(row=>row.message_id)).toEqual(['a','b','c']);
  expect(chatExportText('客户','419','c',result)).toContain('[2026/10/16 15:00:00] 客户');
 });
 it('rejects identity changes and repeated cursors instead of downloading partial records',async()=>{
  await expect(readExportMessages('419','c',async()=>({...page([]),customer_id:'420'}))).rejects.toThrow('会话已变化');
  await expect(readExportMessages('419','c',async()=>page([],true,2))).rejects.toThrow('未读取完整');
 });
});

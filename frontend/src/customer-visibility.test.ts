import {describe,it,expect} from 'vitest';
import {isCustomerVisible,visibleCustomerPage,readCustomerDirectory,readLoadedCustomerPages} from './customer-visibility';

describe('local customer directory',()=>{
 it('shows local names and IDs without inheriting old business exclusions',()=>{
  const rows=['张验收客户','修复回访','李测试','验证客户','张先生','陈女士'].map((display_name,index)=>({customer_id:String(index+1),display_name}));
  const seen=new Set(['1','131']);
  const result=visibleCustomerPage({customers:rows,total:6},seen);
  expect(result.customers).toEqual(rows);expect(result.total).toBe(6);
  expect(isCustomerVisible('131','测试客户')).toBe(true);expect(seen.size).toBe(0);
 });
 it('keeps total and reachability when local names change',()=>{
  const seen=new Set<string>();const row={customer_id:'harness-local',display_name:'测试客户'};
  expect(visibleCustomerPage({customers:[row],total:3},seen).total).toBe(3);
  expect(visibleCustomerPage({customers:[{...row,display_name:'王女士'}],total:3},seen).total).toBe(3);
  expect(isCustomerVisible(row.customer_id)).toBe(true);
 });
 it('reads every page and preserves local customers in order',async()=>{
  const pages=[{customers:[{customer_id:'first',display_name:'测试客户'}],total:2},{customers:[{customer_id:'second',display_name:'周女士'}],total:2}];
  const directory=await readCustomerDirectory(async page=>pages[page-1]);
  expect(visibleCustomerPage(directory,new Set()).customers.map(row=>row.display_name)).toEqual(['测试客户','周女士']);
 });
 it('reports an incomplete directory instead of pretending the read is complete',async()=>{
  await expect(readCustomerDirectory(async page=>page===1?{customers:[{customer_id:'first'}],total:2}:{customers:[],total:2})).rejects.toThrow('客户列表读取不完整');
 });
});

describe('opened customer pages',()=>{
 it('does not fetch unopened pages and deduplicates refreshed pages',async()=>{
  const calls:number[]=[];
  const load=async(page:number)=>{calls.push(page);return {customers:page===1?[{customer_id:'a'},{customer_id:'b'}]:[{customer_id:'b'},{customer_id:'c'}],total:100};};
  expect((await readLoadedCustomerPages(load)).customers).toHaveLength(2);expect(calls).toEqual([1]);
  calls.length=0;expect((await readLoadedCustomerPages(load,2)).customers.map(row=>row.customer_id)).toEqual(['a','b','c']);expect(calls).toEqual([1,2]);
 });
 it('uses current totals when a previously loaded last page disappears',async()=>{
  const result=await readLoadedCustomerPages(async page=>({customers:page===1?[{customer_id:'a'}]:[],total:1}),3);
  expect(result.pages).toBe(1);expect(result.total).toBe(1);
 });
});

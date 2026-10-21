import {employeeScope} from './human-outbox';
import type {BusinessIdentity} from './conversation-reads';
// Local Harness customers remain visible regardless of their names or IDs.
export function isCustomerVisible(_customerId:string,_displayName?:string){return true;}

export function visibleCustomerPage<T extends {customer_id:string;display_name?:string}>(
 page:{customers:T[];total?:number},seenHiddenIds:Set<string>,fallbackTotal=page.customers.length,
){
 seenHiddenIds.clear();
 return {customers:page.customers,total:page.total??fallbackTotal};
}

// Read all declared pages so every local customer remains reachable.
export async function readCustomerDirectory<T>(loadPage:(page:number)=>Promise<{customers:T[];total?:number}>){
 const first=await loadPage(1);const customers=[...first.customers];
 for(let page=2;typeof first.total==='number'&&customers.length<first.total;page++){
  const next=await loadPage(page);
  if(!next.customers.length)throw new Error('客户列表读取不完整，请刷新重试');
  customers.push(...next.customers);
 }
 return {...first,customers};
}

/** Refresh only the pages already opened; the first read fetches one page. */
export async function readLoadedCustomerPages<T extends {customer_id:string}>(
 loadPage:(page:number)=>Promise<{customers:T[];total?:number;identity?:BusinessIdentity}>,pageCount=1,
){
 const first=await loadPage(1);
 const rows=new Map(first.customers.map(row=>[row.customer_id,row]));
 let total=first.total;
 let pages=1;
 for(let page=2;page<=pageCount;page++){
  if(typeof total==='number'&&rows.size>=total)break;
  const next=await loadPage(page);
  if(first.identity&&(!next.identity||employeeScope(first.identity)!==employeeScope(next.identity)))throw new Error('读取客户归属不一致');
  total=next.total??total;pages=page;
  for(const row of next.customers)rows.set(row.customer_id,row);
  if(!next.customers.length)break;
 }
 return {...first,customers:[...rows.values()],total,pages};
}

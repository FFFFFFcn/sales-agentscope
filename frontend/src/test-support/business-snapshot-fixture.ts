import type {api} from '../api';

/** Compose the new response from explicit per-test business fixtures.
 * This changes fixture construction only: the mocked transport records the real
 * snapshot request and cannot hide extra legacy requests made by a component.
 */
export type BusinessFixtureRead=(path:string,body?:unknown,timeoutMs?:number,method?:'POST'|'PATCH'|'DELETE')=>Promise<any>;
export function businessSnapshotFixture(legacy:BusinessFixtureRead):typeof api {
 return (async(path:string,body?:unknown,...args:unknown[])=>{
  const read=(suffix:string)=>legacy(suffix,body as any,...args as []);
  const url=new URL(path,'http://test');
  const identity=async()=>{
   const value:any=await legacy('/business/identity');
   return {user_id:'2',enterprise_id:'5',connection_id:'test',...value};
  };
  const match=url.pathname.match(/^(\/business\/customers\/[^/]+)\/snapshot$/);
  if(match){
   const base=match[1];
   const [messages,analysis,panel,owner]=await Promise.all([
    read(`${base}/messages`),read(`${base}/analysis/status`),
    url.searchParams.get('include_panel')==='true'?read(`${base}/workbench-read`):Promise.resolve(undefined),identity(),
   ]);
   return {identity:owner,messages,analysis,...(panel===undefined?{}:{panel})};
  }
  const response:any=await legacy(path,body as any,...args as []);
  if(url.pathname==='/business/customers'&&response)return {...response,identity:response.identity||await identity()};
  if(url.pathname.endsWith('/directory-entry')){
   const id=url.pathname.split('/').at(-2);
   const rows:any=await legacy('/business/customers?page=1&page_size=50');
   return {identity:await identity(),customer:rows.customers?.find((row:any)=>String(row.customer_id)===id)};
  }
  return response;
 }) as typeof api;
}

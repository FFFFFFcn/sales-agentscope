/** One running read and one coalesced trailing read per mounted scope.
 * Callers arriving during a read await the trailing read (important after a write).
 * Disposing a scope resolves its waiters without accepting its late response.
 */
export function createChatReadScheduler<T>(read:()=>Promise<T>){
 type Waiter={resolve:(value:T|undefined)=>void;reject:(reason:unknown)=>void};
 let disposed=false,running=false;
 let queued:Waiter[]=[];
 let current:Waiter[]=[];
 async function run(waiters:Waiter[]){
  running=true;current=waiters;
  try{const value=await read();if(!disposed)waiters.forEach(row=>row.resolve(value));}
  catch(reason){if(!disposed)waiters.forEach(row=>row.reject(reason));}
  finally{
   current=[];running=false;
   if(!disposed&&queued.length){const next=queued;queued=[];void run(next);}
  }
 }
 return {
  request:():Promise<T|undefined>=>new Promise((resolve,reject)=>{
   if(disposed){resolve(undefined);return;}
   const waiter={resolve,reject};
   if(running)queued.push(waiter);else void run([waiter]);
  }),
  dispose:()=>{disposed=true;[...current,...queued].forEach(row=>row.resolve(undefined));queued=[];},
 };
}

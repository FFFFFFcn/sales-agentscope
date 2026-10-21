/** One in-flight read per endpoint; refresh signals coalesce into one follow-up. */
export function singleFlight<T>(read:()=>Promise<T>){
 let pending:Promise<T>|null=null;
 return ()=>{
  if(!pending)pending=read().finally(()=>{pending=null;});
  return pending;
 };
}
export function queuedReads(read:()=>Promise<void>){
 let active=true,running=false,queued=false;
 async function refresh(){
  if(!active)return;
  if(running){queued=true;return;}
  running=true;
  try{do{queued=false;await read();}while(active&&queued);}
  finally{running=false;}
 }
 return {refresh,dispose(){active=false;queued=false;}};
}

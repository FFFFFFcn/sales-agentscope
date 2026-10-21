import {useEffect,useState} from 'react';
import {api} from './api';
import {subscribeActivity} from './activity-events';
import type {RuntimePreviewEnvelope} from './runtime-progress';
/** Independent local read: business snapshot latency cannot delay a ready analysis. No browser persistence. */
export function useAnalysisPreview(scope:string,customerId:string,enabled:boolean,busy=false,conversationId?:string){
 const [state,setState]=useState<{scope:string;customerId:string;value:RuntimePreviewEnvelope}|null>(null);
 useEffect(()=>{
  if(!enabled||!scope||!customerId||customerId==='sample')return;
  let active=true,inFlight=false,again=false,pending=false;
  let eventTimer:ReturnType<typeof setTimeout>|undefined;
  const read=async()=>{
   if(!active)return;if(inFlight){again=true;return;}inFlight=true;
   try{const value=await api<RuntimePreviewEnvelope>(`/business/customers/${encodeURIComponent(customerId)}/analysis-preview${conversationId?`?conversation_id=${encodeURIComponent(conversationId)}`:''}`);
    if(active&&value?.identity){pending=Boolean(value.preview&&['pending','saving'].includes(value.preview.persistence_status)||value.runtime&&['accepting','queued','processing','syncing'].includes(value.runtime.phase));setState({scope,customerId,value});}else if(active){pending=false;setState(null);}
   }catch{if(active)setState(null);}finally{inFlight=false;if(again&&active){again=false;void read();}}
  };
  void read();
  const unsubscribe=subscribeActivity((id,kind)=>{
   if(id===customerId&&kind==='event_log'){
    if(eventTimer===undefined)eventTimer=setTimeout(()=>{eventTimer=undefined;void read();},100);
   }else if(id===null||id===customerId&&['analysis_ready','analysis','message','reception'].includes(kind||''))void read();
  },undefined,{fallbackIntervalMs:false,reconcileOnInitialConnection:false});
  const timer=setInterval(()=>{if(!document.hidden&&(busy||pending))void read();},2500);
  return()=>{active=false;clearInterval(timer);if(eventTimer!==undefined)clearTimeout(eventTimer);unsubscribe();};
 },[scope,customerId,enabled,busy,conversationId]);
 return state?.scope===scope&&state.customerId===customerId?state.value:null;
}

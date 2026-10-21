import {useEffect,useState} from 'react';
import {api} from './api';
import {type EmotionClassification,type EmotionScope} from './emotion-display';

/** Reads only auxiliary status: never invalidates the committed sales card snapshot. */
export function useEmotionClassification(scope:EmotionScope,refresh:number,enabled:boolean){
 const [state,setState]=useState<{scopeKey:string;value:EmotionClassification|null}|null>(null);
 const scopeKey=JSON.stringify([scope.customerId,scope.profileId,scope.conversationId,scope.latestCustomerKey,
  scope.latestCustomerSeq,scope.hasUnsequencedCustomerMessage]);
 useEffect(()=>{
  if(!enabled||!scope.customerId||!scope.conversationId)return;
  let active=true,inFlight=false,attempts=0;
  let timer:ReturnType<typeof setTimeout>|undefined;
  const read=async()=>{
   if(!active||document.hidden||inFlight)return;
   inFlight=true;attempts++;
   try{
    const result=await api<{emotion_classification?:EmotionClassification|null}>(
     `/business/customers/${encodeURIComponent(scope.customerId)}/analysis/status`);
    if(!active)return;
    const value=result.emotion_classification??null;
    setState({scopeKey,value});
    if((value?.task_status==='pending'||value?.task_status==='running')&&attempts<30)
     timer=setTimeout(read,2000);
   }catch{
    if(active){setState({scopeKey,value:null});if(attempts<3)timer=setTimeout(read,2000);}
   }finally{inFlight=false;}
  };
  const visible=()=>{if(timer)clearTimeout(timer);if(!document.hidden){attempts=0;void read();}};
  document.addEventListener('visibilitychange',visible);
  void read();
  return()=>{active=false;if(timer)clearTimeout(timer);document.removeEventListener('visibilitychange',visible);};
 },[scopeKey,refresh,enabled]);
 return state?.scopeKey===scopeKey?state.value:null;
}

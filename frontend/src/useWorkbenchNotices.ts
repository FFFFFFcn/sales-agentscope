import {useEffect,useRef} from 'react';
import {App} from 'antd';

type ReceivedMessage={message_id:string;role:string;seq:number|null;sent_at?:string|null};
type Snapshot={scope:string;messageWatermark:{seq:number;time:number}|null;panel:string|null};
const metadata=new Set(['analysis_revision','analyzed_at','source_updated_at','updated_at','version_no','profile_version','analysis_status']);
/** Ignore transport metadata and object key ordering; compare displayed business content. */
export function panelFingerprint(value:unknown):string{
 function normalize(item:unknown):unknown{
  if(Array.isArray(item))return item.map(normalize);
  if(item&&typeof item==='object')return Object.fromEntries(Object.entries(item)
   .filter(([key])=>!metadata.has(key)).sort(([a],[b])=>a.localeCompare(b))
   .map(([key,value])=>[key,normalize(value)]));
  return item;
 }
 return JSON.stringify(normalize(value));
}

export function useWorkbenchNotices({scope,messages,panelContent,panelReady}:{
 scope:string|null;messages:ReceivedMessage[]|null;panelContent:unknown;panelReady:boolean;
}){
 const {message}=App.useApp();
 const observed=useRef<Snapshot|null>(null);
 useEffect(()=>{
  if(!scope){observed.current=null;return;}
  if(observed.current?.scope!==scope)observed.current={scope,messageWatermark:null,panel:null};
  const previous=observed.current;
  const key=`workbench-activity:${scope}`;
  if(messages){
   const old=previous.messageWatermark;
   const time=(item:ReceivedMessage)=>Date.parse(item.sent_at||'')||0;
   const received=old&&messages.some(item=>item.role==='customer'&&
    (typeof item.seq==='number'?item.seq>old.seq:time(item)>old.time));
   previous.messageWatermark={
    seq:messages.reduce((max,item)=>Math.max(max,item.seq??0),old?.seq??0),
    time:messages.reduce((max,item)=>Math.max(max,time(item)),old?.time??0),
   };
   if(received)message.info({key,content:'AI销售正在分析用户意图',duration:3});
  }
  if(panelContent!==null&&panelContent!==undefined){
   const fingerprint=panelFingerprint(panelContent);
   if(previous.panel===null)previous.panel=fingerprint;
   else if(panelReady&&previous.panel!==fingerprint){
    previous.panel=fingerprint;
    message.success({key,content:'客户情况已更新',duration:3});
   }
  }
 },[scope,messages,panelContent,panelReady,message]);
}

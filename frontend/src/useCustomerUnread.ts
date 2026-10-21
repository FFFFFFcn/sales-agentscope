import {useCallback,useEffect,useRef,useState} from 'react';
import {readUnreadMarkers,unreadFingerprint,unreadStorageKey,visibleUnreadCount,type UnreadCustomer} from './customer-unread';

/** Only an accepted conversation snapshot can acknowledge its directory summary. */
export function useCustomerUnread(scope:string|undefined,selected:string){
 const [markers,setMarkers]=useState<{scope:string;items:Record<string,string>}>({scope:'',items:{}});
 const [snapshot,setSnapshot]=useState<{scope:string;generation:number;row:UnreadCustomer}|null>(null);
 const current=useRef({scope,selected,generation:0});
 if(current.current.scope!==scope||current.current.selected!==selected)
  current.current={scope,selected,generation:current.current.generation+1};
 const generation=current.current.generation;
 const markersRef=useRef(markers);markersRef.current=markers;
 const items=markers.scope===scope?markers.items:scope?readUnreadMarkers(scope):{};

 useEffect(()=>{
  const reload=()=>setMarkers({scope:scope||'',items:scope?readUnreadMarkers(scope):{}});
  reload();
  const onStorage=(event:StorageEvent)=>{
   if(event.key===null||scope&&event.key===unreadStorageKey(scope))reload();
  };
  window.addEventListener('storage',onStorage);
  return()=>window.removeEventListener('storage',onStorage);
 },[scope]);

 const acceptSnapshot=useCallback((row:UnreadCustomer)=>{
  if(!scope||current.current.scope!==scope||current.current.selected!==row.customer_id||current.current.generation!==generation)return;
  setSnapshot({scope,generation,row});
 },[scope,selected,generation]);

 useEffect(()=>{
  const mark=()=>{
   if(!scope||!snapshot||snapshot.scope!==scope||snapshot.generation!==generation||snapshot.row.customer_id!==selected||document.hidden)return;
   const fingerprint=unreadFingerprint(snapshot.row);
   const stored=readUnreadMarkers(scope);
   const memory=markersRef.current.scope===scope?markersRef.current.items:{};
   const next={...memory,...stored,[selected]:fingerprint};
   // Retry persistence even if an earlier browser storage write failed.
   try{localStorage.setItem(unreadStorageKey(scope),JSON.stringify(next));}catch{/* Keep this page's state when storage is unavailable. */}
   if(Object.keys(next).length===Object.keys(memory).length&&Object.entries(next).every(([id,value])=>memory[id]===value))return;
   const value={scope,items:next};markersRef.current=value;setMarkers(value);
  };
  mark();
  document.addEventListener('visibilitychange',mark);
  return()=>document.removeEventListener('visibilitychange',mark);
 },[scope,selected,generation,snapshot]);

 return {acceptSnapshot,unreadCount:(row:UnreadCustomer)=>visibleUnreadCount(row,items)};
}

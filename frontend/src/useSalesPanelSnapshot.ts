import {useLayoutEffect,useState} from 'react';

/** Keep the last complete panel while the next analysis is being assembled. */
export function useSalesPanelSnapshot<T>(scope:string,value:T,available:boolean,complete:boolean,revision:number|null){
 const [snapshot,setSnapshot]=useState({scope,value,available,revision,mask:false});
 useLayoutEffect(()=>{
  setSnapshot(current=>{
   if(current.scope!==scope||!current.available&&available)
    return {scope,value,available,revision,mask:false};
   if(!complete||current.value===value)return current;
   const advanced=revision!==null&&revision>(current.revision??0);
   return {scope,value,available,revision,mask:current.mask||advanced};
  });
 },[scope,value,available,complete,revision]);
 useLayoutEffect(()=>{
  if(snapshot.scope!==scope||!snapshot.mask)return;
  let secondFrame=0;
  // Paint the new panel under the mask, then reveal the rendered result.
  const firstFrame=requestAnimationFrame(()=>{
   secondFrame=requestAnimationFrame(()=>setSnapshot(current=>
    current.scope===scope&&current.revision===snapshot.revision?{...current,mask:false}:current));
  });
  return()=>{cancelAnimationFrame(firstFrame);cancelAnimationFrame(secondFrame);};
 },[scope,snapshot.scope,snapshot.revision,snapshot.mask]);
 return snapshot.scope===scope?snapshot:{scope,value,available,revision,mask:false};
}

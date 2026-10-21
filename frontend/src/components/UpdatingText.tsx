import {useLayoutEffect,useRef,useState,type ReactNode} from 'react';
import {ANALYSIS_FALLBACK_TEXT,analysisDisplayText} from '../analysis-display';
export {ANALYSIS_FALLBACK_TEXT} from '../analysis-display';

type RenderContent=(text:string,typing:boolean)=>ReactNode;
export type UpdatingTextProps={scope:string;value:string;ready:boolean;children:RenderContent;fallback?:string};
type Display={scope:string;value:string|null;text:string;typing:boolean;render:RenderContent};
const CHARACTER_INTERVAL_MS=28;

/** Retain each field's last available value and source until a replacement arrives. */
export default function UpdatingText({scope,value:rawValue,ready,children,fallback=ANALYSIS_FALLBACK_TEXT}:UpdatingTextProps){
 const value=analysisDisplayText(rawValue,fallback);
 const playback=useRef({scope,value:ready?value:null as string|null,frame:null as number|null});
 const [display,setDisplay]=useState<Display>(()=>({
  scope,value:ready?value:null,text:ready?value:fallback,typing:false,render:children,
 }));

 useLayoutEffect(()=>{
  const current=playback.current;
  const cancel=()=>{
   if(current.frame!==null)cancelAnimationFrame(current.frame);
   current.frame=null;
  };
  if(current.scope!==scope){
   cancel();current.scope=scope;current.value=ready?value:null;
   setDisplay({scope,value:current.value,text:ready?value:fallback,typing:false,render:children});
   return;
  }
  if(!ready)return;
  if(current.value===value){
   // A repeated snapshot may refresh its source without restarting the text.
   setDisplay(previous=>previous.render===children?previous:{...previous,render:children});
   return;
  }
  const changed=current.value!==null&&current.value!==ANALYSIS_FALLBACK_TEXT;
  cancel();current.value=value;
  if(!changed||value===ANALYSIS_FALLBACK_TEXT||window.matchMedia?.('(prefers-reduced-motion: reduce)').matches){
   setDisplay({scope,value,text:value,typing:false,render:children});
   return;
  }
  const characters=typeof Intl.Segmenter==='function'?
   Array.from(new Intl.Segmenter('zh',{granularity:'grapheme'}).segment(value),part=>part.segment):Array.from(value);
  const startedAt=performance.now();
  setDisplay({scope,value,text:characters[0]||'',typing:characters.length>1,render:children});
  const tick=(now:number)=>{
   const count=Math.min(characters.length,Math.max(1,1+Math.floor((now-startedAt)/CHARACTER_INTERVAL_MS)));
   const text=characters.slice(0,count).join('');
   const typing=count<characters.length;
   setDisplay(previous=>previous.scope!==scope||previous.value!==value||previous.text===text&&previous.typing===typing?
    previous:{...previous,text,typing});
   current.frame=typing?requestAnimationFrame(tick):null;
  };
  if(characters.length>1)current.frame=requestAnimationFrame(tick);
 },[scope,value,ready,children,fallback]);

 useLayoutEffect(()=>{
  const media=window.matchMedia?.('(prefers-reduced-motion: reduce)');
  const finish=()=>{
   if(!media?.matches)return;
   const current=playback.current;
   if(current.value===null)return;
   if(current.frame!==null)cancelAnimationFrame(current.frame);
   current.frame=null;
   setDisplay(previous=>previous.scope===current.scope&&previous.value===current.value?
    {...previous,text:current.value||'',typing:false}:previous);
  };
  media?.addEventListener('change',finish);
  return()=>{
   media?.removeEventListener('change',finish);
   if(playback.current.frame!==null)cancelAnimationFrame(playback.current.frame);
   playback.current.frame=null;
  };
 },[]);

 const visible=display.scope===scope?display:{text:ready?value:fallback,typing:false,render:children};
 const text=!ready&&!visible.text.trim()?fallback:visible.text;
 return <>{visible.render(text,visible.typing)}</>;
}

import {useLayoutEffect,useRef,useState,type ReactNode} from 'react';

type SummaryControls={expanded:boolean;onToggleExpanded:()=>void};
type Props={aiReception:boolean;children:ReactNode;summary:(controls:SummaryControls)=>ReactNode};
const transitionMs=320;

/** Hold the outgoing view only while the confirmed mode change animates. */
export default function ReceptionComposer({aiReception,children,summary}:Props){
 const [expanded,setExpanded]=useState(false);
 const [runtimeVisible,setRuntimeVisible]=useState(aiReception);
 const lastSummary=useRef<ReactNode>(null);
 const content=summary({expanded,onToggleExpanded:()=>setExpanded(value=>!value)});
 useLayoutEffect(()=>{if(aiReception)lastSummary.current=content;},[aiReception,content]);
 useLayoutEffect(()=>{
  if(aiReception){setRuntimeVisible(true);return;}
  setExpanded(false);
  const timer=window.setTimeout(()=>setRuntimeVisible(false),transitionMs);
  return()=>window.clearTimeout(timer);
 },[aiReception]);
 return <div className={`composer business-preview-compose${aiReception?' is-ai-reception':''}${aiReception&&expanded?' is-runtime-expanded':''}`}>
  <div className="business-preview-compose-editor" inert={aiReception} aria-hidden={aiReception}>{children}</div>
  {(aiReception||runtimeVisible)&&<div className="ai-composer-mask has-work-summary" inert={!aiReception} aria-hidden={!aiReception}>
   {aiReception?content:lastSummary.current}
  </div>}
 </div>;
}

import {createContext,useContext,useState,type ReactNode} from 'react';
import {App,Tooltip as AntTooltip,type TooltipProps} from 'antd';

const storageKey='ai-sales-hover-hints';
const HoverHintsContext=createContext({enabled:false,toggle:()=>{}});
export function HoverHintsProvider({children}:{children:ReactNode}){
 const [enabled,setEnabled]=useState(()=>{
  try{return localStorage.getItem(storageKey)==='on';}catch{return false;}
 });
 function toggle(){
  const next=!enabled;
  setEnabled(next);
  try{localStorage.setItem(storageKey,next?'on':'off');}catch{/* Keep the toggle usable when storage is unavailable. */}
 }
 return <HoverHintsContext.Provider value={{enabled,toggle}}>{children}</HoverHintsContext.Provider>;
}
export function HoverHintsDisabled({children}:{children:ReactNode}){
 return <HoverHintsContext.Provider value={{enabled:false,toggle:()=>{}}}>{children}</HoverHintsContext.Provider>;
}
export function useHoverHints(){return useContext(HoverHintsContext);}
export function Tooltip(props:TooltipProps){
 const {enabled}=useHoverHints();
 return <AntTooltip {...props} title={enabled?props.title:null} open={enabled?props.open:false}/>;
}
export function HoverHintsToggle(){
 const {enabled,toggle}=useHoverHints();
 const {message}=App.useApp();
 return <button type="button" className="workspace-name hover-hints-toggle" onClick={()=>{
  toggle();message.info(enabled?'悬浮提示已关闭':'悬浮提示已开启');
 }}
  aria-label={`企微私域单品复购智能销售 · ${enabled?'关闭全页悬浮提示':'开启全页悬浮提示'}`} aria-pressed={enabled}>
  企微私域单品复购智能销售
 </button>;
}

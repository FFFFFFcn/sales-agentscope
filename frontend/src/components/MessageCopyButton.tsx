import {useEffect,useRef,useState} from 'react';
import {Button} from 'antd';
import {CheckOutlined,CopyOutlined,ExclamationCircleOutlined} from '@ant-design/icons';
import './message-copy-button.css';

async function copyText(text:string){
 if(navigator.clipboard?.writeText){
  try{await navigator.clipboard.writeText(text);return;}catch{/* Try the browser's selection-based copy. */}
 }
 const active=document.activeElement as HTMLElement|null;
 const selection=window.getSelection();
 const ranges=selection?Array.from({length:selection.rangeCount},(_,i)=>selection.getRangeAt(i).cloneRange()):[];
 const field=document.createElement('textarea');
 field.value=text;field.readOnly=true;field.style.cssText='position:fixed;left:-9999px;top:0';
 document.body.appendChild(field);
 try{
  field.select();
  if(!document.execCommand('copy'))throw new Error('copy failed');
 }finally{
  field.remove();active?.focus({preventScroll:true});
  selection?.removeAllRanges();ranges.forEach(range=>selection?.addRange(range));
 }
}

export default function MessageCopyButton({content}:{content:string}){
 const [state,setState]=useState<'idle'|'copying'|'copied'|'failed'>('idle');
 const timer=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);
 const mounted=useRef(true);
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;clearTimeout(timer.current);};},[]);
 async function copy(){
  clearTimeout(timer.current);setState('copying');
  try{await copyText(content);if(mounted.current)setState('copied');}
  catch{if(mounted.current)setState('failed');}
  if(mounted.current)timer.current=setTimeout(()=>setState('idle'),2500);
 }
 const label=state==='copying'?'正在复制消息':state==='copied'?'消息已复制':state==='failed'?'复制失败，重试复制消息':'复制消息';
 return <>
  <Button className="message-copy" type="text" size="small" loading={state==='copying'}
   aria-label={label} aria-busy={state==='copying'}
   icon={state==='copied'?<CheckOutlined/>:state==='failed'?<ExclamationCircleOutlined/>:<CopyOutlined/>}
   onClick={()=>void copy()}/>
  <span className="message-copy-status" role="status" aria-live="polite">
   {state==='copied'?'消息已复制':state==='failed'?'复制失败，请重试':''}
  </span>
 </>;
}

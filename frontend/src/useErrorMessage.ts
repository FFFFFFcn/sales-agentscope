import {useEffect,useId,useRef} from 'react';
import {App} from 'antd';

/** Show an error once per state change without taking up layout space. */
export function useErrorMessage(error:string, prefix=''){
 const {message}=App.useApp();
 const key=useId();
 const shown=useRef('');
 useEffect(()=>{
  const content=prefix?`${prefix}：${error}`:error;
  if(error&&shown.current!==content){
   shown.current=content;
   message.error({key,content,duration:5});
  }
 },[error,prefix,key,message]);
}

/** Keep operational diagnostics out of customer-facing notifications. */
export function useDiagnosticMessage(detail:string, source:string){
 const previous=useRef('');
 useEffect(()=>{
  if(detail&&detail!==previous.current)console.warn(`[${source}]`,detail);
  previous.current=detail;
 },[detail,source]);
}

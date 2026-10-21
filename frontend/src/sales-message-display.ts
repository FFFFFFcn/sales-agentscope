import {messageLineBreaks} from './message-line-breaks';

/** Presentation only: keep the persisted message and the copy/history source intact. */
export function salesMessageDisplay(text:string):string{
 const protectedParts: string[]=[];
 const protectedText=messageLineBreaks(text).replace(/(?:https?:\/\/|#小程序:\/\/)[^\s<>"'\u3000\u3001\u3002\uff0c\uff01\uff1f\uff1b\uff1a\uff08\uff09\u3010\u3011]+/giu,value=>{
  const token=`\uE000${protectedParts.length}\uE001`;
  protectedParts.push(value);return token;
 });
 return protectedText.replace(/\.{2,}|\./gu,(value,offset:number,source:string)=>{
  if(value.length>1)return value;
  return /\d/u.test(source[offset-1]||'')&&/\d/u.test(source[offset+1]||'')?value:'';
 }).replace(/。/gu,'').replace(/\uE000(\d+)\uE001/gu,(_,index:string)=>protectedParts[Number(index)]);
}

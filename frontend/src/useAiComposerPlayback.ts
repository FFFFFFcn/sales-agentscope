import {useEffect,useRef,useState} from 'react';
import {deliveredMessageBlock,type DeliveryPart} from './chatflow-preview';
import {displaySentences} from './display-sentences';

type Message={message_id:string;seq:number|null;role:string;message_type:number;content:string|null;
 delivery_part?:DeliveryPart|null;is_welcome?:boolean;source_kind?:string};
export type DisplayMessage<T>=T&{display_key?:string;display_sentence_index?:number};
export const AI_TYPING_INTERVAL_MS=35;

function sentenceText(item:Message){
 return item.role==='ai'&&item.message_type===1&&!item.is_welcome&&
  !['frontend_welcome','local_agent_opening'].includes(item.source_kind||'')&&
  item.delivery_part?.type!=='content'&&item.delivery_part?.streaming_delivery!==true?
  deliveredMessageBlock(item.content,item.delivery_part).text:'';
}

/** Animate recorded messages for display; retain their business identities. */
export function useAiComposerPlayback<T extends Message>(scope:string|null,enabled:boolean,messages:T[]){
 const model=useRef({scope:undefined as string|null|undefined,seen:new Set<string>(),lastSeq:0,
  visibleCounts:new Map<string,number>(),
  queue:[] as {messageId:string;index:number;characters:string[];position:number}[],
  timer:null as ReturnType<typeof setTimeout>|null,frame:null as number|null});
 const [view,setView]=useState({scope:null as string|null,text:'',playing:false,revision:0});
 useEffect(()=>{
  const current=model.current;
  const cancel=()=>{
   if(current.timer!==null)clearTimeout(current.timer);
   if(current.frame!==null)cancelAnimationFrame(current.frame);
   current.timer=null;current.frame=null;
  };
  const publish=()=>setView(previous=>({scope:current.scope??null,
   text:current.queue[0]?.characters.slice(0,current.queue[0].position).join('')||'',
   playing:current.queue.length>0,revision:previous.revision+1}));
  if(current.scope!==scope||!enabled){
   const changed=current.scope!==scope||current.queue.length>0||current.visibleCounts.size>0;
   cancel();current.scope=scope;current.seen=new Set(messages.map(item=>item.message_id));
   current.lastSeq=Math.max(0,...messages.map(item=>item.seq??0));
   current.queue=[];current.visibleCounts.clear();if(changed)publish();return;
  }
  const ids=new Set(messages.map(item=>item.message_id));
  if(current.queue.some(item=>!ids.has(item.messageId))){
   cancel();current.queue=current.queue.filter(item=>ids.has(item.messageId));publish();
  }
  let changed=false;
  for(const item of messages){
   if(current.seen.has(item.message_id))continue;
   current.seen.add(item.message_id);
   const text=sentenceText(item);
   if(text&&(item.seq===null||item.seq>current.lastSeq)){
    const parts=displaySentences(text);current.visibleCounts.set(item.message_id,0);
    current.queue.push(...parts.map((part,index)=>({messageId:item.message_id,index,
     characters:Array.from(part.trim()),position:0})));changed=true;
   }
  }
  current.lastSeq=Math.max(current.lastSeq,...messages.map(item=>item.seq??0));
  if(changed)publish();
  const tick=()=>{
   current.timer=null;
   const head=current.queue[0];if(!head)return;
   head.position++;publish();
   if(head.position<head.characters.length)current.timer=setTimeout(tick,AI_TYPING_INTERVAL_MS);
   else current.frame=requestAnimationFrame(()=>{
    current.frame=null;current.visibleCounts.set(head.messageId,head.index+1);
    current.queue.shift();publish();
    if(current.queue.length)current.timer=setTimeout(tick,AI_TYPING_INTERVAL_MS);
   });
  };
  if(current.queue.length&&current.timer===null&&current.frame===null)
   current.timer=setTimeout(tick,AI_TYPING_INTERVAL_MS);
 });
 useEffect(()=>()=>{
  if(model.current.timer!==null)clearTimeout(model.current.timer);
  if(model.current.frame!==null)cancelAnimationFrame(model.current.frame);
 },[]);
 const active=enabled&&model.current.scope===scope;
 const displayed:DisplayMessage<T>[]=messages.flatMap(item=>{
  const text=sentenceText(item);if(!text)return [item];
  const parts=displaySentences(text);
  const unseen=active&&!model.current.seen.has(item.message_id)&&
   (item.seq===null||item.seq>model.current.lastSeq);
  const count=active?(unseen?0:model.current.visibleCounts.get(item.message_id)??parts.length):parts.length;
  return parts.slice(0,count).map((part,index)=>({...item,content:part,
   delivery_part:item.delivery_part?.type==='chat'?{...item.delivery_part,text:part}:item.delivery_part,
   display_key:JSON.stringify([item.message_id,index+1]),display_sentence_index:index+1}));
 });
 return {messages:displayed,text:active&&view.scope===scope?view.text:'',
  playing:active&&view.scope===scope&&view.playing};
}

import {useLayoutEffect,useRef,useState,type RefObject,type UIEvent} from 'react';

type Message={message_id:string};
type Options={hasMore:boolean;loading:boolean;loadOlder:()=>Promise<string|undefined>;tailKey?:string};
/** Keep business state intact; defer old message rows and anchor upward pagination. */
export function useLazyMessageHistory<T extends Message>(rows:readonly T[],scope:string,options:Options,
 suppliedRef?:RefObject<HTMLDivElement|null>){
 const ownRef=useRef<HTMLDivElement>(null),listRef=suppliedRef??ownRef;
 const [boundary,setBoundary]=useState<{scope:string;firstId:string}|null>(null);
 const index=boundary?.scope===scope?rows.findIndex(row=>row.message_id===boundary.firstId):-1;
 const start=index>=0?index:Math.max(0,rows.length-30);
 const displayed=rows.slice(start);
 const firstId=displayed[0]?.message_id;
 const lastId=rows.at(-1)?.message_id;
 const currentScope=useRef(scope);currentScope.current=scope;
 const previousScope=useRef<string|undefined>(undefined);
 const followLatest=useRef(true),lastTop=useRef(0);
 const [position,setPosition]=useState({scope,away:false});
 const updatePosition=(list:HTMLDivElement)=>{
  const away=list.scrollHeight-list.scrollTop-list.clientHeight>=80;
  setPosition(previous=>previous.scope===scope&&previous.away===away?previous:{scope,away});
 };
 const jumpToLatest=()=>{
  const list=listRef.current;if(!list)return;
  anchor.current=null;followLatest.current=true;
  list.scrollTop=Math.max(0,list.scrollHeight-list.clientHeight);
  lastTop.current=list.scrollTop;updatePosition(list);
 };
 const inFlight=useRef<{scope:string}|null>(null);
 const anchor=useRef<{scope:string;firstId:string|undefined;id:string;offset:number;height:number;top:number}|null>(null);
 const capture=()=>{
  const list=listRef.current;if(!list)return;
  const top=list.getBoundingClientRect().top;
  const node=Array.from(list.querySelectorAll<HTMLElement>('[data-message-id]'))
   .find(row=>row.getBoundingClientRect().bottom>top);
  anchor.current={scope,firstId,id:node?.dataset.messageId??'',offset:node?node.getBoundingClientRect().top-top:0,
   height:list.scrollHeight,top:list.scrollTop};
 };
 const loadMore=async()=>{
  if(inFlight.current?.scope===scope||options.loading)return;
  if(start>0){capture();setBoundary({scope,firstId:rows[Math.max(0,start-30)].message_id});return;}
  if(!options.hasMore)return;
  capture();const operation={scope};inFlight.current=operation;
  try{
   const olderId=await options.loadOlder();
   if(currentScope.current!==scope)return;
   if(olderId)setBoundary({scope,firstId:olderId});else anchor.current=null;
  }catch{if(currentScope.current===scope)anchor.current=null;}
  finally{if(inFlight.current===operation)inFlight.current=null;}
 };
 useLayoutEffect(()=>{
  const list=listRef.current;if(!list)return;
  const changed=previousScope.current!==scope;
  previousScope.current=scope;
  if(changed){anchor.current=null;followLatest.current=true;}
  if(firstId&&(boundary?.scope!==scope||index<0))setBoundary({scope,firstId});
  const saved=anchor.current;
  if(saved?.scope===scope&&saved.firstId!==firstId){
   const node=Array.from(list.querySelectorAll<HTMLElement>('[data-message-id]'))
    .find(row=>row.dataset.messageId===saved.id);
   list.scrollTop=node?list.scrollTop+node.getBoundingClientRect().top-list.getBoundingClientRect().top-saved.offset:
    saved.top+list.scrollHeight-saved.height;
   anchor.current=null;followLatest.current=false;
  }else if(changed||followLatest.current)list.scrollTop=Math.max(0,list.scrollHeight-list.clientHeight);
  lastTop.current=list.scrollTop;updatePosition(list);
 },[scope,firstId,lastId,rows.length,options.tailKey,index,boundary,listRef]);
 const onScroll=(event:UIEvent<HTMLDivElement>)=>{
  const list=event.currentTarget,up=list.scrollTop<lastTop.current-1;
  followLatest.current=list.scrollHeight-list.scrollTop-list.clientHeight<80;
  lastTop.current=list.scrollTop;updatePosition(list);
  if(up&&list.scrollTop<=80)void loadMore();
 };
 return {rows:displayed,listRef,onScroll,loadMore,jumpToLatest,showJumpToLatest:position.scope===scope&&position.away,hasMore:start>0||options.hasMore};
}

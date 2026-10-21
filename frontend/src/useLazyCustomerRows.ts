import {useLayoutEffect,useRef,useState,type UIEvent} from 'react';

/** Filter the full directory before passing rows here; only rendering is deferred. */
export function useLazyCustomerRows<T>(rows:readonly T[],filterKey:string,loadNextPage?:()=>void|Promise<void>){
 const batchSize=30;
 const listRef=useRef<HTMLDivElement>(null);
 const [window,setWindow]=useState({key:filterKey,count:batchSize});
 const count=window.key===filterKey?window.count:batchSize;
 useLayoutEffect(()=>{
  setWindow({key:filterKey,count:batchSize});
  if(listRef.current)listRef.current.scrollTop=0;
 },[filterKey]);
 const loadMore=()=>setWindow(current=>({key:filterKey,
  count:Math.min(rows.length,(current.key===filterKey?current.count:batchSize)+batchSize)}));
 // Reveal newly fetched rows immediately when the previous page ended near the bottom.
 useLayoutEffect(()=>{
  const list=listRef.current;
  if(!list||list.clientHeight<=0||list.scrollHeight-list.scrollTop-list.clientHeight>160)return;
  setWindow(current=>{
   const visible=current.key===filterKey?current.count:batchSize;
   return visible<rows.length?{key:filterKey,count:Math.min(rows.length,visible+batchSize)}:current;
  });
 },[rows.length,filterKey]);
 const onScroll=(event:UIEvent<HTMLDivElement>)=>{
  const list=event.currentTarget;
  if(list.scrollHeight-list.scrollTop-list.clientHeight>160)return;
  if(count<rows.length)loadMore();
  else void loadNextPage?.();
 };
 return {rows:rows.slice(0,count),hasMore:count<rows.length,listRef,onScroll,loadMore};
}

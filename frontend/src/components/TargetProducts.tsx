import {useEffect,useRef,useState} from 'react';
import {Button} from 'antd';
import {RightOutlined} from '@ant-design/icons';
import type {ProductRow} from '../view-model';

export default function TargetProducts({products,onOpen,selectedKey,emptyText='完成一轮对话后显示复购目标商品'}:{products:ProductRow[];onOpen:(product:ProductRow)=>void;selectedKey?:string;emptyText?:string}){
 const listRef=useRef<HTMLDivElement>(null);
 const [atEnd,setAtEnd]=useState(false);
 const canSlide=products.length>2;
 const updatePosition=()=>{
  const list=listRef.current;
  if(list) setAtEnd(list.scrollLeft>=list.scrollWidth-list.clientWidth-1);
 };
 useEffect(()=>{
  const list=listRef.current;
  if(!list) return;
  list.scrollLeft=0;
  const observer=new ResizeObserver(updatePosition);
  observer.observe(list);
  updatePosition();
  return()=>observer.disconnect();
 },[products]);
 const slideLeft=()=>{
  const list=listRef.current;
  const card=list?.firstElementChild;
  if(!list||!card) return;
  list.scrollBy({left:card.getBoundingClientRect().width+8,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
 };
 return <div className={`target-products${canSlide?' has-more-products':''}`}>
  <div ref={listRef} className="target-product-list" onScroll={updatePosition} aria-label="复购目标商品列表">
   {products.map((product,index)=><button type="button" className={`target-product-item${selectedKey===product.key?' is-selected':''}`} aria-pressed={selectedKey===product.key} key={product.key||index} onClick={()=>onOpen(product)}><strong>{product.name}</strong><span>{product.spec}</span><span>{product.usage}</span></button>)}
   {!products.length&&<span className="muted">{emptyText}</span>}
  </div>
  {canSlide&&<Button type="text" className="target-products-next" aria-label="左滑目标商品列表" icon={<RightOutlined/>} disabled={atEnd} onClick={slideLeft}/>}
 </div>;
}

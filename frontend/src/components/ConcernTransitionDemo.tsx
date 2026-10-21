import {useEffect,useRef,useState} from 'react';
import ConcernTransition from './ConcernTransition';
import './concern-transition-demo.css';

const initialBody='客户认为目前价格超出预算，希望先了解单瓶价格和疗程费用。';
const replacementBody='客户仍在比较产品价格与使用安排，主要担心一次购买过多，以及后续是否适合继续使用。希望先确认每瓶价格、建议购买数量和具体使用安排，再决定这次购买多少。';

export default function ConcernTransitionDemo(){
 const [previousBody,setPreviousBody]=useState(initialBody);
 const [nextBody,setNextBody]=useState(replacementBody);
 const [playback,setPlayback]=useState({id:0,body:initialBody,ready:true});
 const timer=useRef<ReturnType<typeof setTimeout>|null>(null);
 const frame=useRef<number|null>(null);

 function cancel(){
  if(timer.current!==null)clearTimeout(timer.current);
  if(frame.current!==null)cancelAnimationFrame(frame.current);
  timer.current=null;frame.current=null;
 }
 useEffect(()=>cancel,[]);

 function reset(){
  cancel();setPlayback(current=>({id:current.id+1,body:previousBody,ready:true}));
 }
 function play(){
  reset();
  const incoming=nextBody;
  frame.current=requestAnimationFrame(()=>{
   frame.current=null;
   setPlayback(current=>({...current,ready:false}));
   timer.current=setTimeout(()=>{
    timer.current=null;
    setPlayback(current=>({...current,body:incoming,ready:true}));
   },1000);
  });
 }

 return <main className="concern-demo">
  <header className="concern-demo-header">
   <div><h1>客户顾虑更新演示</h1><span className="concern-demo-data-label">示例数据</span></div>
   <a href="#/">返回工作台</a>
  </header>
  <section className="concern-demo-stage" aria-label="正文更新预览">
   <div className="concern-demo-preview">
    <h2>客户顾虑</h2>
    <ConcernTransition key={playback.id} scope="concern-demo" value={playback.body} ready={playback.ready}>
     {text=><span>{text}</span>}
    </ConcernTransition>
   </div>
   <div className="concern-demo-actions">
    <button type="button" className="concern-demo-play" disabled={!previousBody.trim()||!nextBody.trim()} onClick={play}>播放更新</button>
    <button type="button" onClick={reset}>重置</button>
   </div>
  </section>
  <section className="concern-demo-editors" aria-label="演示正文">
   <label htmlFor="concern-demo-previous">上一段正文
    <textarea id="concern-demo-previous" value={previousBody} onChange={event=>setPreviousBody(event.target.value)} rows={5}/>
   </label>
   <label htmlFor="concern-demo-next">新正文
    <textarea id="concern-demo-next" value={nextBody} onChange={event=>setNextBody(event.target.value)} rows={5}/>
   </label>
  </section>
 </main>;
}

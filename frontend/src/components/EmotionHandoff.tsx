import {useState} from 'react';
import {Button,Input,Modal,Tag} from 'antd';
import type {Operate} from './RiskHandoff';

const categories:Record<string,string>={anger:'愤怒',abuse:'辱骂',strong_dissatisfaction:'强烈不满'};
const targets:Record<string,string>={service:'服务',product:'商品',order:'订单',third_party:'第三方',life:'生活事件',unknown:'对象待核实'};
const sends:Record<string,string>={pending:'待发送',succeeded:'已发送',sent:'已发送',failed:'发送失败',cancelled:'已取消',suppressed:'由人工回复',not_required:'无需发送',skipped:'无需发送'};

export default function EmotionHandoff({state,events,disabled,onOperate}:{state:any;events:any;disabled:boolean;onOperate:Operate}){
 const [mode,setMode]=useState<'emotion_release'|'human_reply'|null>(null);
 const [text,setText]=useState('');
 const rows:any[]=Array.isArray(events)?events:Object.values(events||{});
 const active=!!state?.emotion_lock?.active;
 if(!active&&!rows.length) return null;
 return <section className="risk-handoff" aria-label="情绪人工接管">
  <h3>情绪接管 <Tag color={active?'orange':'default'}>{active?'人工接待中':'已结束'}</Tag></h3>
  {rows.slice(-3).reverse().map((event:any)=>{
   const assessment=event.assessment||event.emotion_assessment||{};
   return <div className="risk-event" key={event.emotion_event_id}>
    <strong>{assessment.decision==='error'||assessment.status==='error'?'识别异常，待人工核查':(assessment.categories||[]).map((x:string)=>categories[x]||x).join('、')||'情绪核查'}</strong>
    <div><Tag>{({detected:'明确',suspected:'疑似',error:'识别异常'} as Record<string,string>)[assessment.decision||assessment.status]||'待核实'}</Tag><Tag>{targets[assessment.target]||assessment.target||'对象待核实'}</Tag></div>
    {(assessment.evidence||[]).map((item:any,index:number)=><blockquote key={index}>{item.quote||item.text||item.description||'图片证据'}<small>{item.message_id||item.image_id||item.source_id||''}</small></blockquote>)}
    <small>{event.created_at?new Date(event.created_at).toLocaleString('zh-CN'):''}</small>
    <p>情绪扣分（规则 20 分）：{event.scoring_status==='pending_verification'?'计分待核实':typeof event.score_before==='number'&&typeof event.score_after==='number'?`${event.score_before} → ${event.score_after} 分`:event.scoring_status==='not_applicable'?'未计分':'待核实'} · 回应：{sends[event.send_status]||event.send_status||'无需发送'}</p>
   </div>;
  })}
  {active&&<div className="risk-actions">
   <Button block disabled={disabled} onClick={()=>{setText('');setMode('human_reply');}}>人工回复</Button>
   <Button block disabled={disabled} onClick={()=>{setText('');setMode('emotion_release');}}>结束情绪接管并恢复自动接待</Button>
  </div>}
  <Modal title={mode==='emotion_release'?'结束情绪接管并恢复自动接待':'人工回复'} open={!!mode} onCancel={()=>setMode(null)} okText={mode==='emotion_release'?'提交处理说明':'发送回复'} cancelText="取消" confirmLoading={disabled} okButtonProps={{disabled:!text.trim()||disabled}} onOk={async()=>{if(mode){const ok=await onOperate(mode,{[mode==='emotion_release'?'reason':'query']:text.trim()});if(ok!==false)setMode(null);}}}>
   <p>{mode==='emotion_release'?'填写核查与处理结果。系统会记录操作人和时间，并核对其他禁发条件。':'发送后将取消尚未发送的安全或安抚模板回复。'}</p>
   <Input.TextArea aria-label={mode==='emotion_release'?'情绪处理说明':'人工回复内容'} value={text} onChange={e=>setText(e.target.value)} rows={4} maxLength={2000}/>
  </Modal>
 </section>;
}

import {useState} from 'react';
import {Button,Input,Modal,Tag} from 'antd';

const categories:Record<string,string>={self_harm:'自杀、自伤风险',threat_harassment:'威胁、骚扰风险',casualty:'人身伤亡事件',severe_harm:'严重伤害风险',harm_to_others:'严重伤害风险'};
const urgency:Record<string,string>={immediate:'紧迫',urgent:'紧迫',high:'紧迫',ongoing:'正在发生',non_immediate:'非即时',unknown:'待核实'};
const sends:Record<string,string>={pending:'待发送',succeeded:'已发送',sent:'已发送',failed:'发送失败',cancelled:'已取消',suppressed:'由人工回复',not_required:'无需发送',skipped:'无需发送'};

export type Operate=(type:string,extra?:Record<string,unknown>)=>Promise<boolean|void>;

export default function RiskHandoff({state,events,disabled,onOperate}:{state:any;events:any;disabled:boolean;onOperate:Operate}){
 const [mode,setMode]=useState<'risk_release'|'human_reply'|null>(null);
 const [text,setText]=useState('');
 const rows:any[]=Array.isArray(events)?events:Object.values(events||{});
 const active=!!state?.risk_lock?.active;
 if(!active&&!rows.length) return null;
 return <section className="risk-handoff" aria-label="高危风险人工接管">
  <h3>风险接管 <Tag color={active?'red':'default'}>{active?'人工接待中':'已解除'}</Tag></h3>
  {rows.slice(-3).reverse().map((event:any)=>{
   const assessment=event.assessment||event.risk_assessment||{};
   return <div className="risk-event" key={event.risk_event_id}>
    <strong>{assessment.decision==='error'||assessment.status==='error'?'识别异常，待人工核查':(assessment.categories||[]).map((x:string)=>categories[x]||x).join('、')||'风险核查'}</strong>
    <div><Tag>{({detected:'明确',suspected:'疑似',error:'识别异常'} as Record<string,string>)[assessment.decision||assessment.status]||'待核实'}</Tag><Tag>{urgency[assessment.urgency]||assessment.urgency||'紧迫性待核实'}</Tag></div>
    {(assessment.evidence||[]).map((item:any,index:number)=><blockquote key={index}>{item.quote||item.text||item.description||'图片证据'}<small>{item.message_id||item.image_id||item.source_id||''}</small></blockquote>)}
    <small>{event.created_at?new Date(event.created_at).toLocaleString('zh-CN'):''}</small>
    <p>计分：{event.scoring_status==='pending_verification'?'计分待核实':typeof event.score_before==='number'&&typeof event.score_after==='number'?`${event.score_before} → ${event.score_after} 分`:event.scoring_status==='not_applicable'?'未计分':'待核实'} · 回应：{sends[event.send_status]||event.send_status||'无需发送'}</p>
   </div>;
  })}
  {active&&<div className="risk-actions">
   <Button block disabled={disabled} onClick={()=>{setText('');setMode('human_reply');}}>人工回复</Button>
   <Button block disabled={disabled} onClick={()=>{setText('');setMode('risk_release');}}>解除风险并恢复自动接待</Button>
  </div>}
  <Modal title={mode==='risk_release'?'解除风险并恢复自动接待':'人工回复'} open={!!mode} onCancel={()=>setMode(null)} okText={mode==='risk_release'?'提交处理说明':'发送回复'} cancelText="取消" confirmLoading={disabled} okButtonProps={{disabled:!text.trim()||disabled}} onOk={async()=>{if(mode){const ok=await onOperate(mode,{[mode==='risk_release'?'reason':'query']:text.trim()});if(ok!==false)setMode(null);}}}>
   <p>{mode==='risk_release'?'填写核查与处理结果。系统会记录操作人和时间，并核对其他禁发条件。':'发送后将取消尚未发送的安全或安抚模板回复。'}</p>
   <Input.TextArea aria-label={mode==='risk_release'?'风险处理说明':'人工回复内容'} value={text} onChange={e=>setText(e.target.value)} rows={4} maxLength={2000}/>
  </Modal>
 </section>;
}

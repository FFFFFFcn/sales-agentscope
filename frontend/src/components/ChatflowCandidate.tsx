import {purchaseIntentDisplay} from '../purchase-intent-display';
import {candidateValue,type CandidateDeliveryStatus,type ChatflowPreviewReport} from '../chatflow-preview';
import ChatflowCandidateReply from './ChatflowCandidateReply';

const ratings:Record<string,string>={high:'高',medium:'中',low:'低',unknown:'未知'};
const sources:Record<string,string>={target:'目标药品关联',conversation:'AI 对话提取',manual:'人工添加',business:'原业务来源'};
export default function ChatflowCandidate({report,deliveryStatus}:{report:ChatflowPreviewReport;deliveryStatus?:CandidateDeliveryStatus}){
 const d=report.dynamics;
 const sop=d.sales_sop&&typeof d.sales_sop==='object'?d.sales_sop as Record<string,unknown>:{};
 const diseases=Array.isArray(report.customer_profile?.disease_details)?report.customer_profile.disease_details:[];
 const concern=d.concern&&typeof d.concern==='object'?d.concern as Record<string,unknown>:null;
 const saved=d.analysis_status==='READY'&&report.business_writeback==='confirmed';
 return <section className="chatflow-candidate" aria-label={saved?'本轮工作流报告':'新工作流候选分析'}>
  <h3>{saved?'本轮工作流报告':'新工作流候选分析'} <span className={`candidate-status${saved?' is-saved':''}`}>{saved?'业务已保存':'预览 · 未保存'}</span></h3>
  <dl>
   <div><dt>当前意图</dt><dd>{candidateValue(d.intent)}</dd></div>
   <div><dt>意图评级</dt><dd>{ratings[String(d.intent_rating)]||'未知'}</dd></div>
   <div><dt>销售动作建议</dt><dd>{candidateValue(d.ai_action_suggestion,'暂无建议')}</dd></div>
   <div><dt>购买意向度</dt><dd>{purchaseIntentDisplay(d.purchase_intent_score)}</dd></div>
   <div><dt>候选销售积分</dt><dd>{candidateValue(d.current_round_score)}</dd></div>
   <div><dt>销售阶段</dt><dd>{candidateValue(d.current_stage)} → {candidateValue(d.next_stage)}</dd></div>
   <div><dt>客户顾虑</dt><dd>{candidateValue(d.concern,'暂无顾虑依据')}</dd></div>
   <div><dt>客户状态</dt><dd>{candidateValue(d.customer_states,'暂无业务确认状态')}</dd></div>
   <div><dt>状态确认</dt><dd>{d.customer_state_status==='PENDING_BUSINESS_RULES'?'待业务规则确认':candidateValue(d.customer_state_status,'未提供')}</dd></div>
   <div><dt>问诊 / 销售进度</dt><dd>{candidateValue(d.sales_sop_stage??sop.scene,'待补充')}</dd></div>
   <div><dt>问诊缺项</dt><dd>{Array.isArray(sop.missing_fields)&&sop.missing_fields.length===0?'无待补充字段':candidateValue(sop.missing_fields,'待核查')}</dd></div>
   <div><dt>接待控制</dt><dd>{report.response_allowed===true?'允许生成回复候选':report.response_allowed===false?'暂停自动回复，需人工处理':'回复权限待核查'}</dd></div>
   <div><dt>复购预测</dt><dd>{d.predicted_repurchase_rate==null?'未配置':candidateValue(d.predicted_repurchase_rate)}</dd></div>
  </dl>
  {Boolean(d.intent_evidence||d.sales_action_evidence||concern?.evidence)&&<details><summary>分析依据</summary>
   {d.intent_evidence!=null&&<p>意图：{candidateValue(d.intent_evidence)}</p>}
   {d.sales_action_evidence!=null&&<p>动作：{candidateValue(d.sales_action_evidence)}</p>}
   {concern?.evidence!=null&&<p>顾虑：{candidateValue(concern.evidence)}</p>}
  </details>}
  <div className="candidate-diseases"><strong>疾病来源</strong>{diseases.length?diseases.map((raw,index)=>{
   if(!raw||typeof raw!=='object')return null;
   const row=raw as Record<string,unknown>;
   return <div key={index}>{candidateValue(row.name)}{Array.isArray(row.sources)&&row.sources.map(source=>
    <span className="candidate-source" key={String(source)}>{sources[String(source)]||'来源待核查'}</span>)}
    {Array.isArray(row.evidence)&&row.evidence.length>0&&<p>原话：{candidateValue(row.evidence)}</p>}</div>;
  }):<span>暂无依据</span>}</div>
  <details><summary>候选问诊资料</summary><p>已收集：{candidateValue(sop.consultation_facts)}</p>
   <p>问诊资料齐全：{sop.consultation_complete===true?'是':sop.consultation_complete===false?'否':'待补充'}</p>
   <p>已介绍套餐：{sop.package_presented===true?'是':sop.package_presented===false?'否':'待补充'}</p></details>
  {d.product_scores!=null&&<details><summary>各药品候选积分</summary><p>{candidateValue(d.product_scores)}</p></details>}
  <ChatflowCandidateReply report={report} deliveryStatus={deliveryStatus}/>
 </section>;
}

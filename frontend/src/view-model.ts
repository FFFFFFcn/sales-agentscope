import type {Config,Detail,ImageAttachment} from './api';

/** Lv1–Lv5 are the committed stages; the panel keeps the original five-stage wording. */
export const stageNames:Record<string,string>={Lv1:'关注',Lv2:'兴趣',Lv3:'认可',Lv4:'意向',Lv5:'成交'};
export const stageKeys=Object.keys(stageNames);
export const stages=stageKeys.map(key=>stageNames[key]);

export const phaseNames:Record<string,string>={
 cancelled:'已取消',waiting_for_customer:'等待客户补充',collecting:'等待补充消息',batched:'已合并处理',queued:'排队中',
 running:'处理中',unknown:'状态待核实',completed:'已完成',failed:'处理失败',send_failed:'发送失败',analyzing:'正在分析与生成',
 sending:'正在模拟发送',committing:'正在提交正式状态',committed:'已提交',sent:'已发送',sent_pending_commit:'已发送，等待提交',
 received:'已接收',uncommitted:'尚未提交',submitted:'已提交任务',pending:'待发送',generated:'已生成',
};
export const intentNames:Record<string,string>={
 purchase:'购买意向',repurchase:'再次购买',inquiry:'商品咨询',product_question:'商品咨询',usage_information:'补充使用信息',
 value_recognition:'认可商品价值',positive_experience:'正向体验反馈',stock_status:'反馈剩余用量',transaction_detail:'确认交易细节',
 price_objection:'价格顾虑',purchase_postponed:'暂缓购买',purchase_report:'反馈购买结果',after_sales:'售后咨询',
 effect_problem:'效果问题',trust_rejection:'信任顾虑',marketing_opt_out:'拒收营销',discomfort:'不适反馈',
 neutral:'一般交流',unclear:'待澄清',
};
export const windowNames:Record<string,string>={early:'提前介入期',golden:'黄金购买期',lagged:'复购滞后期'};
export type Tier='high'|'medium'|'low';

export function metricTier(value:number|null|undefined):Tier|undefined {
 if(typeof value!=='number'||!Number.isFinite(value)) return undefined;
 return value<40?'low':value<70?'medium':'high';
}
export function stageIndexOf(stage?:string|null):number {
 const index=stage?stageKeys.indexOf(stage):-1;
 return index;
}
export function stageKeyOf(index:number):string|undefined { return stageKeys[index]; }
/** Initial tier is the tier saved on the current opportunity when it was created. */
export function initialScoreOf(detail?:Detail,config?:Config):number|undefined {
 const product=detail?.state?.products?.[config?.product.id||''];
 const opportunity=product?.opportunities?.[product?.current_opportunity_id];
 const score=opportunity?.initial_score;
 return typeof score==='number'?score:undefined;
}
export function stageIndexFromScore(score:number|undefined):number {
 if(typeof score!=='number'||!Number.isFinite(score)) return -1;
 return score>=81?4:score>=61?3:score>=41?2:score>=21?1:0;
}

export function value(v:any):string {
 if(v==null||v==='') return '待了解';
 if(typeof v==='string'||typeof v==='number') return String(v);
 if(Array.isArray(v)) return v.length?v.map(value).join('、'):'待了解';
 return value(v.value??v.label??v.name??v.topic??v.intent_name??v.intent_id??v.evidence);
}
export function intentText(v:any){
 const raw=typeof v==='object'&&v?(v.need??v.label??v.type??v.name??v.evidence):value(v);
 return intentNames[raw]||raw||'待了解';
}
export function actionSuggestion(v:any){
 const raw=typeof v==='object'&&v?(v.suggestion??v.label??v.action??v.name??v.evidence):value(v);
 return raw&&raw!=='待了解'?raw:'暂无建议';
}
export function progressOf(display:any):number {
 const raw=display?.progress_percent??display?.score;
 return typeof raw==='number'&&Number.isFinite(raw)?Math.max(0,Math.min(100,raw)):0;
}
export function profileOf(detail?:Detail){return detail?.display?.profile||{};}
export function genderText(profile:any){
 const raw=value(profile?.gender);
 return ['待了解','unknown','未知'].includes(raw)?'未知':raw;
}
export function ageText(profile:any){
 const raw=value(profile?.age);
 return ['待了解','unknown','未知'].includes(raw)?'未知':`${raw} 岁`;
}
export function diseasesOf(profile:any):{name:string;detail:string}[] {
 const rows:any[]=Array.isArray(profile?.diseases)?profile.diseases:[];
 return rows.map((row:any)=>{
  const name=value(typeof row==='string'?row:row?.name??row?.disease_name??row?.disease);
  const subject=row?.subject&&row.subject!=='self'?`（${row.subject}）`:'';
  const assertion=['suspected','denied'].includes(row?.status||row?.assertion)?` · ${({suspected:'疑似',denied:'否认'} as Record<string,string>)[row.status||row.assertion]}`:'';
  return {name:name==='待了解'?'待了解':`${name}${subject}${assertion}`,detail:''};
 }).filter(row=>row.name!=='待了解');
}
export function purchaseIdentityOf(display:any):string|null {
 const identity=display?.purchase_identity;
 if(!identity) return null;
 return identity.kind==='first'?'私域首购':`私域复购（${identity.repurchase_count}次）`;
}

/** 复购率没有可用估计时只显示占位符，状态说明保留在详情弹窗中。 */
export function repurchaseValue(metric?:{percent:number|null}|null):string {
 const percent=metric?.percent;
 return typeof percent==='number'&&Number.isFinite(percent)?`${percent}%`:'-';
}
export function repurchaseTier(metric?:{percent:number|null}|null):Tier|undefined {
 const percent=metric?.percent;
 return typeof percent==='number'&&Number.isFinite(percent)?metricTier(percent):undefined;
}

export type ProductRow={key:string;name:string;spec:string;usage:string;window:string;windowCode?:string;overdue?:boolean};
/** The panel keeps its multi-product card; rows come from the target product and committed orders. */
export function productRows(detail:Detail|undefined,config:Config|undefined):ProductRow[] {
 if(!detail||!config) return [];
 const usage=detail.display?.product_usage;
 const usedDays=usedDaysFrom(usage?.received_at)??(typeof usage?.used_days==='number'?Math.max(0,Math.floor(usage.used_days)):null);
 const target:ProductRow={
  key:'target',
  name:config.product.name,
  spec:config.product.spec?.trim()||'规格待配置',
  usage:usedDays===null?'使用情况待了解':`已使用 ${usedDays} 天`,
  window:typeof usage?.remaining_days==='number'?(usage.remaining_days<=0?'复购窗口已到':`预计可用 ${usage.remaining_days} 天`):'购买窗口待了解',
  windowCode:usage?.window?.code,
  overdue:usage?.status==='overdue',
 };
 const orders=(detail.orders||[]).filter(order=>order.status==='paid');
 const extra:ProductRow[]=orders.length>1?[{key:'orders',name:`历史有效订单 ${orders.length} 笔`,spec:'按机会归集',usage:orders.map(order=>order.id).join('、'),window:'已计入复购目标',windowCode:undefined,overdue:false}]:[];
 return [target,...extra];
}
export function canBusy(job:{status:string}):boolean { return ['collecting','queued','running','unknown'].includes(job.status); }
/** 已使用天数 = 今天日期 − 签收时间，按自然日取整；没有签收时间时为 null。 */
export function usedDaysFrom(receivedAt?:string|null,now:Date=new Date()):number|null {
 const received=receivedAt?new Date(receivedAt):null;
 if(!received||Number.isNaN(received.getTime())) return null;
 const dayStart=(value:Date)=>Date.UTC(value.getFullYear(),value.getMonth(),value.getDate());
 return Math.max(0,Math.floor((dayStart(now)-dayStart(received))/86_400_000));
}

export type CustomerFilter={query?:string;stage?:string;reception?:string;days?:string|number;now?:number};
/**
 * List filtering reads backend fields only. Prototype-only decorations such as
 * the unread badge never take part, so a demo flag can not hide a real customer.
 */
export function filterCustomers<T extends {id:string;username?:string;stage?:string;reception:string;created_at:string}>(customers:T[],filter:CustomerFilter):T[] {
 const query=(filter.query||'').trim().toLowerCase();
 const now=filter.now??Date.now();
 return customers.filter(item=>{
  const matchesQuery=!query||(item.username||'').toLowerCase().includes(query);
  const matchesStage=!filter.stage||filter.stage==='all'||item.stage===filter.stage;
  const matchesReception=!filter.reception||filter.reception==='all'||item.reception===filter.reception;
  const matchesDays=!filter.days||filter.days==='all'||(now-new Date(item.created_at).getTime()<Number(filter.days)*86400000);
  return matchesQuery&&matchesStage&&matchesReception&&matchesDays;
 });
}

export function time(t?:string){return t?new Date(t).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}):'';}
export function dateTime(t?:string){return t?new Date(t).toLocaleString('zh-CN',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}):'待了解';}
/** 画像卡等处的日期统一按 yyyy-mm-dd 展示。 */
export function date(t?:string){
 if(!t) return '待了解';
 const value=new Date(t);
 return `${value.getFullYear()}-${String(value.getMonth()+1).padStart(2,'0')}-${String(value.getDate()).padStart(2,'0')}`;
}
export function previewOf(customer:{last_message?:{content:string;role:string;images?:ImageAttachment[]}}):string {
 const message=customer.last_message;
 if(!message) return '等待开始会话';
 return message.content||'[图片]';
}

/** Same-origin client for the integrated workbench backend (dev proxy targets 127.0.0.1:8090). */
export type Customer = {
 id:string;name:string;username?:string;scenario:string;source?:string;acquisition_source?:string;
 business_customer_id?:string;gender?:0|1|null;mobile?:string;created_at:string;clock:string;
 reception:'ai'|'human';stage?:string;last_received_at?:string;last_activity_at?:string;
 last_message?:{content:string;created_at:string;role:string};
};
export type ImageAttachment = {id:string;name:string;mime:string;size:number;url:string;frame_count:number};
export type Message = {
 id:string;role:'user'|'assistant'|'sales'|'system';content:string;status:string;created_at:string;sent_at?:string|null;
 job_id:string;reply_group_id?:string;sequence?:number;message_seq?:number;client_message_id?:string;images?:ImageAttachment[];
};
/** 销售回复（本地记录，不触发接待流程）。 */
export type SalesReply = {
 message:Message;
 handoff:{requested:boolean;job_id:string|null};
 warning?:string|null;
};
export type Job = {
 id:string;customer_id:string;type:string;status:string;phase:string;error?:string;context_ref?:string;
 created_at:string;updated_at:string;run_ids?:{workflow:string;id:string}[];result?:any;request_id?:string;
 payload?:any;reply?:string;receipt?:any;input?:any;batch_query?:string;batch_job_id?:string;
 batch_message_ids?:string[];sent_at?:string;client_message_id?:string;message_seq?:number;conversation_revision?:number;
};
export type Detail = {
 customer:Customer;state:any;risk_events?:any;risk_lock?:any;emotion_events?:any;emotion_lock?:any;
 history:any[];messages:Message[];jobs:Job[];pending:Job|null;display:any;
 pending_response?:any[];pending_message_ids?:string[];conversation_revision?:number;
 reply_phase?:'collecting'|'analyzing'|'ready_to_send'|'sending'|'committed'|'superseded'|null;
 orders:{id:string;opportunity_id:string;status:'paid'|'refunded'}[];
};
export type Config = {
 batch_wait_seconds:number;main_app_id:string;commit_app_id:string;model:string;
 product:{id:string;name:string;spec?:string|null;cycle_days?:number|null};
 scenarios:{id:string;name:string;description:string}[];
};
export type CustomerCreateOptions = {
 targets:({repurchase_target_id:string;name:string;products:({product_id:string;name:string;specification:string}&Record<string,unknown>)[];diseases:string[]}&Record<string,unknown>)[];
 sources:{value:string;label:string}[];
};
export type CustomerTarget = {
 target:{repurchase_target_id:string;name:string;products:{product_id:string;name:string;specification:string}[]}|null;
 product_usage:{product_id:string;used_days:number|null;status:string}[];
 customer_usage_max:{used_days:number|null;product_id:string|null};
 display_diseases:string[];
};
export type Enterprise = {
 enterprise_id:string;zk_ent_id?:string|null;name:string;status:string;default_repurchase_target_id?:string|null;
};
export type Employee = {
 user_id:string;enterprise_id:string;name:string;account_name?:string|null;employee_type?:string|null;
 zk_employee_id?:string|null;enterprise_name?:string|null;
};
/** Top-bar identity read straight from the business service; `reason` explains a failed read. */
export type Organization = {
 source:'api'|'partial'|'unavailable'|'unconfigured';
 enterprise:Enterprise|null;employee:Employee|null;reason:string|null;
};
export type PurchaseIntentData = {
 score:number|null;label:string;status:string;reason:string;
 components:{key:string;label:string;points:number;evidence:string;occurred_at?:string}[];
 updated_at:string|null;rules_version:string;
};
export type RepurchaseMetricData = {
 status:string;label:string;percent:number|null;reason:string;missing:string[];
 window_days:number|null;cycle_days:number|null;updated_at:string;rules_version:string;
 source:string|null;data_as_of:string|null;sample_count:number;repurchase_count:number;
 baseline_count:number;baseline_rate:number|null;smoothing_k:number|null;match_level:string|null;
 features:{purchase_count:number|null;days_since_purchase:number|null;cycle_position:string|null};
 formula:string|null;context_note?:string;source_kind?:'production'|'synthetic';dataset_version?:string;
};
export type DebugRun = {
 context_ref:string;request_id:string;event_type:string;time:string;status:string;finalized:boolean;
 response_decision:any;analysis:any;trace:any;reply:string;
 profile_before:any;profile_candidate:any;profile_after:any;input:any;receipt:any;
 score?:number;stage?:string;route?:string;response_allowed?:boolean;
};
export type DebugData = {
 customer_id:string;pending_response:any[];
 runs:DebugRun[];pagination:{limit:number;total_runs:number;has_more:boolean;next_before:number|null};
};

export class APIError extends Error {
 constructor(message:string,public status:number,public code?:string,public submission_stage?:string,public request_id?:string){super(message);this.name='APIError';}
}

export async function api<T>(path:string, body?:unknown, timeoutMs=20000, method:'POST'|'PATCH'|'DELETE'='POST'):Promise<T> {
 const controller=new AbortController();
 const timeout=window.setTimeout(()=>controller.abort(),timeoutMs);
 try {
  const response=await fetch('/api'+path,{method:body===undefined&&method!=='DELETE'?'GET':method,headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),signal:controller.signal});
  let data:any;
  try { data=await response.json(); } catch { throw new Error('服务返回了无法读取的结果，请检查本地服务。'); }
  if(!response.ok) throw new APIError(data.error || `请求失败（${response.status}）`,response.status,data.code,data.submission_stage,data.request_id);
  return data;
 } catch(error) {
  if(error instanceof DOMException && error.name==='AbortError') throw new Error('请求超时，状态待核实。页面将继续读取后台任务，请勿重复操作。');
  if(error instanceof TypeError) throw new Error('暂时无法连接本地服务，正在重新连接。');
  throw error;
 } finally { window.clearTimeout(timeout); }
}

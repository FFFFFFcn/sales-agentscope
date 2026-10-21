import type {Page,Route} from '@playwright/test';

export type StubImage={id:string;name:string;mime:string;size:number;url:string;frame_count:number};
export type StubMessage={id:string;role:'user'|'assistant'|'sales'|'system';content:string;status:string;created_at:string;job_id:string;client_message_id?:string;message_seq?:number;images?:StubImage[]};
export type StubCustomer={id:string;name:string;username:string;scenario:string;source?:string;business_customer_id?:string;created_at:string;clock:string;reception:'ai'|'human';stage?:string;last_received_at?:string;last_activity_at?:string;last_message?:{content:string;created_at:string;role:string}};
export type StubOperation={type:string;body:Record<string,any>};

export type StubState={
 customers:StubCustomer[];
 details:Record<string,any>;
 operations:StubOperation[];
 uploads:{name:string}[];
 createdPayload?:Record<string,any>;
 debug:any;
 organization?:any;
 /** true 时接待切换停在待提交窗口，复现真实后端要等 Dify 提交才写回接待状态。 */
 deferReception?:boolean;
};

const stamp=()=>new Date('2026-09-21T10:00:00+08:00').toISOString();

export function makeConfig(){
 return {
  batch_wait_seconds:3,
  main_app_id:'main-app',
  commit_app_id:'commit-app',
  model:'deepseek-flash',
  product:{id:'mock-product-a',name:'地奈德软膏',spec:'每盒10袋',cycle_days:14},
  scenarios:[
   {id:'new',name:'首次咨询',description:'空白客户，从首轮对话开始'},
   {id:'repurchase',name:'历史复购',description:'使用可信历史复购初始化场景'},
   {id:'outside_cycle',name:'周期外老客',description:'使用有效历史、周期外初始化场景'},
  ],
 };
}

export function makeCustomer(overrides:Partial<StubCustomer>={}):StubCustomer{
 return {id:'wb-stub-1',name:'小林',username:'小林',scenario:'new',created_at:stamp(),clock:stamp(),reception:'ai',stage:'Lv4',last_received_at:stamp(),last_activity_at:stamp(),...overrides};
}

export function makeDetail(customer:StubCustomer,overrides:Record<string,any>={}){
 const detail={
  customer,
  state:{products:{'mock-product-a':{current_opportunity_id:'op-1',opportunities:{'op-1':{initial_score:61,score:61,orders:[]}}}},evaluations:{}},
  history:[{round:1}],
  conversation_revision:0,pending_message_ids:[] as string[],reply_phase:null as string|null,
  messages:[{id:'m-1',role:'user',content:'我想再买一盒',status:'received',created_at:stamp(),job_id:'job-1'}],
  jobs:[],
  pending:null,
  pending_response:[],
  risk_events:[],risk_lock:{active:false},emotion_events:[],emotion_lock:{active:false},
  orders:[],
  display:{
   stage:'Lv4',score:61,progress_percent:61,opportunity_id:'op-1',
   next_stage:{stage:'Lv5',threshold:81,gap_points:20,required_condition:'确认本机会有效已支付订单'},
   profile:{preferred_name:{value:'小林'},gender:{value:'男'},age:{value:35},phone:{value:'13800000001'},diseases:[{name:'高血压',status:'confirmed',subject:'self'}]},
   concerns:[{concern_id:'E01',taxonomy_version:'skin-concerns-v1',category:'economic',topic:'价格偏高',status:'open',evidence:'我有点担心价格',message_id:'m-1',updated_at:stamp()}],
   current_intent:{need:'repurchase',evidence:'我想再买一盒'},
   sales_action_suggestion:{suggestion:'确认购买数量，核实库存与优惠'},
   sentiment:'positive',
   purchase_intent:{score:58,label:'中等',status:'scored',reason:'表达了明确购买意愿，时间信息待确认。',components:[{key:'purchase',label:'购买表达',points:40,evidence:'我想再买一盒'}],updated_at:stamp(),rules_version:'intent-v1'},
   repurchase_metric:{status:'scored',label:'预计复购率',percent:72,reason:'按相似历史样本估计。',missing:[],window_days:14,cycle_days:14,updated_at:stamp(),rules_version:'repurchase-v1',source:'本地测试商品配置',data_as_of:stamp(),sample_count:0,repurchase_count:0,baseline_count:0,baseline_rate:null,smoothing_k:null,match_level:'暂无可用样本',features:{purchase_count:1,days_since_purchase:4,cycle_position:'early'},formula:null,source_kind:'synthetic'},
   purchase_identity:{kind:'repeat',repurchase_count:1},
   product_usage:{cycle_days:14,last_order_id:'o-1',received_at:stamp(),received_source:'order_signed_at',used_days:4,remaining_days:10,status:'available',as_of:stamp(),window:{code:'early',name:'提前介入期'}},
  },
 };
 return {...detail,...overrides};
}

export function makeState():StubState{return {customers:[],details:{},operations:[],uploads:[],debug:{customer_id:'',pending_response:[],runs:[],pagination:{limit:20,total_runs:0,has_more:false,next_before:null}}};}

/** 模拟一轮接待完成：结束收集中的任务并写入一条顾问回复。 */
export function deliverReply(state:StubState,customerId:string,content:string,status='sent'){
 const detail=state.details[customerId];
 const collecting=(detail.jobs||[]).filter((job:any)=>job.status==='collecting');
 const jobId=collecting.at(-1)?.id||`job-reply-${(detail.messages||[]).length}`;
 detail.jobs=(detail.jobs||[]).map((job:any)=>job.status==='collecting'?{...job,status:'completed',phase:'committed'}:job);
 const message:StubMessage={id:`${jobId}:assistant-${(detail.messages||[]).length}`,role:'assistant',content,status,created_at:stamp(),job_id:jobId};
 detail.messages=[...(detail.messages||[]),message];
 detail.pending_message_ids=[];detail.reply_phase='committed';
 const preview={content,created_at:message.created_at,role:'assistant'};
 detail.customer={...detail.customer,last_message:preview,last_activity_at:message.created_at};
 state.customers=state.customers.map(item=>item.id===customerId?{...item,last_message:preview,last_activity_at:message.created_at}:item);
}

export function makeOrganization(){
 return {source:'api',reason:null,enterprise:{enterprise_id:'5',zk_ent_id:'stub-ent',name:'桩企业有限公司',status:'ACTIVE',default_repurchase_target_id:null},employee:{user_id:'2',enterprise_id:'5',name:'桩员工',account_name:'stub_employee',employee_type:'SALES',enterprise_name:'桩企业有限公司'}};
}

/** Network stub that mirrors the workbench API shapes for UI-only checks. */
export async function installStub(page:Page,state:StubState){
 await page.route('**/api/**',async(route:Route)=>{
  const request=route.request();
  const path=new URL(request.url()).pathname.replace(/^\/api/,'');
  const method=request.method();
  const body=request.postDataJSON?.() as Record<string,any>|undefined;
  const json=(data:unknown,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(data)});
  if(path==='/activity/events') return route.fulfill({status:204,body:''});
  if(path==='/config') return json(makeConfig());
  if(path==='/customer-create-options') return json({
   sources:[{value:'TMALL',label:'天猫店铺'},{value:'PACKAGE_CARD',label:'包裹卡'},{value:'COMMUNITY',label:'社群'}],
   targets:[{repurchase_target_id:'target-a',name:'复购目标',products:[{product_id:'sku-a',name:'地奈德软膏',specification:'每盒10袋'}]}],
  });
  if(path==='/organization') return json(state.organization??makeOrganization());
  if(path==='/customers'&&method==='GET') return json({customers:[...state.customers].sort((a,b)=>String(b.last_activity_at||'').localeCompare(String(a.last_activity_at||'')))});
  if(path==='/customers'&&method==='POST'){
   state.createdPayload=body;
   const sourceNames:Record<string,string>={TMALL:'天猫店铺',PACKAGE_CARD:'包裹卡',COMMUNITY:'社群'};
   const customer=makeCustomer({id:`wb-stub-${state.customers.length+1}`,name:String(body?.username||'客户'),username:String(body?.username||'客户'),scenario:String(body?.scenario||'new'),...(body?.user_source?{source:sourceNames[String(body.user_source)]}:{})});
   state.customers=[customer,...state.customers];
   state.details[customer.id]=makeDetail(customer,{messages:[{id:'m-opening',role:'assistant',content:`@${customer.username} 您好，我是用药顾问，想先了解哪方面？`,status:'sent',created_at:stamp(),job_id:'job-opening'}]});
   return json({customer,job:{id:'job-opening',status:'running'}},201);
  }
  const customerMatch=path.match(/^\/customers\/([^/]+)$/);
  if(customerMatch&&method==='GET'){
   const detail=state.details[customerMatch[1]];
   if(!detail) return json({error:'记录不存在'},404);
   return json(detail);
  }
  const imageMatch=path.match(/^\/customers\/([^/]+)\/images$/);
  if(imageMatch&&method==='POST'){
   state.uploads.push({name:String(body?.name||'image.png')});
   const image={id:`img-${state.uploads.length}`,name:String(body?.name||'image.png'),mime:'image/png',size:1024,url:`/api/customers/${imageMatch[1]}/images/img-${state.uploads.length}`,frame_count:1};
   return json({image},201);
  }
  const operationsMatch=path.match(/^\/customers\/([^/]+)\/operations$/);
  if(operationsMatch&&method==='POST'){
   const id=operationsMatch[1];
   const detail=state.details[id];
   const type=String(body?.type);
   state.operations.push({type,body:body||{}});
   if(type==='message'){
    const message:StubMessage={id:`m-user-${state.operations.length}`,role:'user',content:String(body?.query||''),status:'received',created_at:stamp(),job_id:`job-msg-${state.operations.length}`,client_message_id:String(body?.client_message_id||''),message_seq:(detail.conversation_revision||0)+1};
    detail.messages=[...detail.messages,message];
    detail.conversation_revision=(detail.conversation_revision||0)+1;
    detail.pending_message_ids=[...(detail.pending_message_ids||[]),message.id];
    detail.reply_phase='collecting';
    detail.jobs=[...(detail.jobs||[]),{id:message.job_id,customer_id:id,type:'message',status:'collecting',phase:'collecting',created_at:message.created_at,updated_at:message.created_at,client_message_id:message.client_message_id,message_seq:message.message_seq,conversation_revision:detail.conversation_revision}];
    const preview={content:message.content,created_at:message.created_at,role:'user'};
    detail.customer={...detail.customer,last_message:preview,last_activity_at:message.created_at};
    state.customers=state.customers.map(item=>item.id===id?{...item,last_message:preview,last_activity_at:message.created_at}:item);
    detail.pending=null;
   }
   if(type==='sales_reply'){
    // 后端在记录销售回复的同时把客户切到人工接待，这里保持同样的读数结果。
    const message:StubMessage={id:`m-sales-${state.operations.length}`,role:'sales',content:String(body?.query||''),status:'sent',created_at:stamp(),job_id:'job-sales'};
    detail.messages=[...detail.messages,message];
    detail.customer={...detail.customer,reception:'human',last_message:{content:message.content,created_at:message.created_at,role:'sales'},last_activity_at:message.created_at};
    state.customers=state.customers.map(item=>item.id===id?{...item,reception:'human',last_message:{content:message.content,created_at:message.created_at,role:'sales'},last_activity_at:message.created_at}:item);
    return json({job:{id:'job-sales',type,status:'completed',phase:'local',created_at:stamp(),updated_at:stamp()},message,handoff:{requested:true,job_id:'job-handoff'}},202);
   }
   if(type==='retry'){
    detail.pending=null;
    detail.messages=detail.messages.map((item:StubMessage)=>item.status==='send_failed'?{...item,status:'sent'}:item).concat([{id:'m-retried',role:'assistant',content:'本轮回复已重试发送成功。',status:'sent',created_at:stamp(),job_id:'job-x'}]);
    detail.jobs=[{id:'job-x',type:'retry',status:'completed',phase:'committed',created_at:stamp(),updated_at:stamp(),request_id:'wb-retry',result:{score:61,stage:'Lv4'}}];
   }
   if(type==='reception'){
    const reception=body?.reception==='human'?'human':'ai';
    if(state.deferReception){
     detail.jobs=[{id:'job-reception',type:'reception',status:'running',phase:'analyzing',created_at:stamp(),updated_at:stamp(),input:{reception}}];
    }else{
     detail.customer={...detail.customer,reception};
     state.customers=state.customers.map(item=>item.id===id?{...item,reception}:item);
    }
   }
   return json({job:{id:'job-x',status:'running',type,phase:'queued',client_message_id:body?.client_message_id,conversation_revision:detail.conversation_revision}},202);
  }
  const debugMatch=path.match(/^\/customers\/([^/]+)\/debug$/);
  if(debugMatch&&method==='GET') return json(state.debug);
  return json({error:'接口不存在'},404);
 });
}

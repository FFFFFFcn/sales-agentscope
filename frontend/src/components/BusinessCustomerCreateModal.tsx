import {useEffect,useRef,useState} from 'react';
import {App,Input,Modal,Select,Alert} from 'antd';
import {api,type CustomerCreateOptions} from '../api';
import {buildCustomerCreateBody,emptyCreateDraft,restoreCreateDraft,type CustomerCreateDraft} from '../customer-create-form';
import CustomerCreateOrderFields from './CustomerCreateOrderFields';
import {createUUID} from '../uuid';
import type {FrontendWelcome} from '../frontend-welcome';
import {sendScenarioWelcome,resumeScenarioWelcomes,scenarioWelcomes} from '../scenario-welcome';

type CreatedCustomer={customer_id:string;conversation_id:string;display_name:string;
 created_at?:string|null;welcome_status:string;user_source?:string;frontend_welcome?:FrontendWelcome|null};
const outboxKey='business-customer-create-outbox-v1';
const confirmedKey='business-customer-create-confirmed-v1';
function validReceipt(value:CreatedCustomer|undefined){return Boolean(value&&typeof value.customer_id==='string'&&value.customer_id.trim()&&typeof value.conversation_id==='string'&&value.conversation_id.trim());}
function readPending(scope:string):Record<string,unknown>|null{
 try{
  const value=JSON.parse(sessionStorage.getItem(outboxKey+':'+scope)||'null');
  if(!value||typeof value.request_id!=='string'||typeof value.username!=='string')return null;
  let confirmed;
  try{confirmed=JSON.parse(sessionStorage.getItem(confirmedKey+':'+scope)||'null');}catch{/* A malformed final marker cannot discard an unknown request. */}
  if(confirmed?.request_id===value.request_id&&validReceipt(confirmed.receipt)){clearPendingStorage(scope,value.request_id);return null;}
  return value;
 }catch{return null;}
}
function clearPendingStorage(scope:string|undefined,id:string){
 if(!scope||!id)return;
 try{const key=outboxKey+':'+scope;const value=JSON.parse(sessionStorage.getItem(key)||'null');if(value?.request_id===id)sessionStorage.removeItem(key);}catch{/* A confirmed receipt remains final even if browser storage becomes unavailable. */}
}
function saveConfirmed(storage:Storage,scope:string,id:string,receipt:CreatedCustomer){
 try{
  // Persist the final identity before removing only this request's copied outbox.
  storage.setItem(confirmedKey+':'+scope,JSON.stringify({request_id:id,receipt}));
  const key=outboxKey+':'+scope;const pending=JSON.parse(storage.getItem(key)||'null');
  if(pending?.request_id===id)storage.removeItem(key);
 }catch{/* Opening a pending form can recover the original identity with a read-only request. */}
}
/** Creates a local customer and its fixed Harness conversation. */
export default function BusinessCustomerCreateModal({open,onClose,onCreated,openChatInNewTab=false,storageScope}:{
 open:boolean;onClose:()=>void;onCreated:(customer:CreatedCustomer)=>void;openChatInNewTab?:boolean;storageScope?:string;
}){
 const [restored]=useState(()=>storageScope?readPending(storageScope):null);
 const [draft,setDraft]=useState<CustomerCreateDraft>(()=>restoreCreateDraft(restored));
 const [welcomeDrafts,setWelcomeDrafts]=useState<Partial<Record<CustomerCreateDraft['scenario'],string>>>(()=>
  typeof restored?.welcome_text==='string'?{[restoreCreateDraft(restored).scenario]:restored.welcome_text}:{});
 const welcomeContent=welcomeDrafts[draft.scenario]??scenarioWelcomes[draft.scenario](draft.user_source);
 const name=draft.nickname;
 const [options,setOptions]=useState<CustomerCreateOptions>();
 const [optionsError,setOptionsError]=useState('');
 const [optionsLoading,setOptionsLoading]=useState(false);
 useEffect(()=>{
  if(!open)return;let active=true;setOptionsLoading(true);setOptionsError('');setOptions(undefined);
  api<CustomerCreateOptions>('/customer-create-options').then(value=>{if(active){
    const targets=[...value.targets].sort((a,b)=>Number(b.name.includes('【主推】'))-Number(a.name.includes('【主推】')));
    setOptions({...value,targets});const target=targets.find(row=>row.products.length);
    setDraft(current=>pendingBody.current?current:({...current,
     ...(!current.repurchase_target_id&&!current.product_id&&target?{repurchase_target_id:target.repurchase_target_id,product_id:target.products[0].product_id}:{}),
     user_source:current.user_source||value.sources.find(row=>row.value==='短信'||row.label==='短信')?.value||'',
    }));}})
   .catch(reason=>{if(active)setOptionsError(reason instanceof Error?reason.message:'选项读取失败');})
   .finally(()=>{if(active)setOptionsLoading(false);});
  return()=>{active=false;};
 },[open]);
 const {message}=App.useApp();
 function reportCreateError(reason:unknown){
  const detail=reason instanceof Error?reason.message:'创建客户失败，请重试';
  console.warn('[customer-create]',detail);
  message.error(/超时|timeout/i.test(detail)?'创建超时，请重试':detail);
 }
 useEffect(()=>{
  if(!storageScope)return;
  void resumeScenarioWelcomes(storageScope).catch(reason=>console.warn('[customer-welcome]',reason));
 },[storageScope]);
 async function welcome(created:CreatedCustomer,body:Record<string,unknown>){
  if(!storageScope)return;
  if(['synced','queued'].includes(created.welcome_status))return;
  try{await sendScenarioWelcome(storageScope,created,body);}
  catch(reason){console.warn('[customer-welcome]',reason);}
 }
 const [creating,setCreating]=useState(false);
 const [checking,setChecking]=useState(false);
 const requestId=useRef(String(restored?.request_id||''));
 const createInFlight=useRef(false);
 const pendingBody=useRef<Record<string,unknown>|null>(restored);
 const [uncertain,setUncertain]=useState(!!restored);
 const canEdit=Boolean(storageScope)&&!creating&&!checking&&!uncertain;

 useEffect(()=>{
  const pending=pendingBody.current;
  if(!open||!storageScope||!pending||createInFlight.current)return;
  let active=true;
  const id=String(pending.request_id),scope=storageScope;
  setChecking(true);
  api<{status:string;request_id:string;receipt?:CreatedCustomer}>(`/business/demo-customers/creation-status?request_id=${encodeURIComponent(id)}`)
   .then(result=>{
    if(!active||pendingBody.current!==pending||result.status!=='confirmed'||result.request_id!==id||!validReceipt(result.receipt))return;
    setChecking(false);complete(result.receipt!,pending,scope,id);
   })
   .catch(()=>{/* An unavailable or unknown read must preserve the exact pending request. */})
   .finally(()=>{if(active)setChecking(false);});
  return()=>{active=false;setChecking(false);};
 },[open,storageScope]);

 function complete(created:CreatedCustomer,body:Record<string,unknown>,scope:string,id:string){
  saveConfirmed(sessionStorage,scope,id,created);
  void welcome(created,body);
  reset();
  try{onClose();}catch(reason){console.warn('[customer-create-close]',reason);}
  try{onCreated(created);}catch(reason){console.warn('[customer-create-selection]',reason);}
  if(openChatInNewTab){
   const chatUrl=new URL(location.href);chatUrl.hash=`/chat?customer_id=${encodeURIComponent(created.customer_id)}`;
   let opened:Window|null=null;
   try{opened=window.open(chatUrl.href,'_blank');if(opened){opened.opener=null;opened.focus();}}
   catch(reason){console.warn('[customer-create-navigation]',reason);}
   if(!opened)location.hash=chatUrl.hash;
  }
 }

 function reset(){
  setDraft(emptyCreateDraft());setWelcomeDrafts({});
  clearPendingStorage(storageScope,requestId.current);requestId.current='';
  pendingBody.current=null;setUncertain(false);
 }
 function close(){if(createInFlight.current)return;
  if(!pendingBody.current)reset();onClose();}
 async function create(){
  if(createInFlight.current||checking||!storageScope)return;
  if(!pendingBody.current){
  try{
   if(!requestId.current)requestId.current=createUUID();
   if(!welcomeContent.trim()||welcomeContent.length>8000)throw new Error('请填写欢迎语（最多 8000 个字符）');
   pendingBody.current={...buildCustomerCreateBody(draft,options,requestId.current),welcome_text:welcomeContent};
  }catch(reason){reportCreateError(reason);return;}
  }
  // Save the exact body before any write; storage failure must not send an unrecoverable request.
  try{sessionStorage.setItem(outboxKey+':'+storageScope,JSON.stringify(pendingBody.current));}catch{if(!uncertain){pendingBody.current=null;requestId.current='';}reportCreateError(new Error('无法保存创建请求，请允许浏览器存储后重试'));return;}
  const previouslyUncertain=uncertain;
  createInFlight.current=true;setCreating(true);
  if(!requestId.current)requestId.current=createUUID();
  try{
   const creationBody=pendingBody.current!;
   const {welcome_text:configuredWelcome,...customerBody}=creationBody;
   const created=await api<CreatedCustomer>('/business/demo-customers',customerBody,20000);
   if(!validReceipt(created))throw new Error('创建回执缺少客户或固定会话身份，请核对原请求');
   complete(created,creationBody,storageScope,requestId.current);
  }catch(reason){
   const details=reason as {submission_stage?:string;request_id?:string;code?:string};
   if(!previouslyUncertain&&details?.submission_stage==='not_submitted'&&details.code==='demo_create_validation'&&details.request_id===requestId.current){
    clearPendingStorage(storageScope,requestId.current);pendingBody.current=null;requestId.current='';setUncertain(false);
   }else setUncertain(!!pendingBody.current);
   reportCreateError(reason);
  }
  finally{createInFlight.current=false;setCreating(false);}
 }
 return <Modal title="新建客户" aria-label="新建客户" centered className="business-customer-create-modal"
  width={560} open={open} onCancel={close} onOk={()=>void create()} confirmLoading={creating||checking}
  okButtonProps={{disabled:checking||!storageScope||!pendingBody.current&&(!name.trim()||!draft.user_source)}}
  okText="创建客户" cancelText="取消">
  <div className="customer-create-fields">
   {optionsError&&<Alert type="warning" title={`选项读取失败：${optionsError}`}/>}
   <div className="customer-create-grid">
    <div className="form-field"><label htmlFor="business-customer-name">客户昵称 *</label>
     <Input id="business-customer-name" disabled={!canEdit} required aria-required="true" maxLength={128} value={name} onChange={event=>{if(canEdit)setDraft({...draft,nickname:event.target.value});}}/>
    </div>
    <div className="form-field"><label htmlFor="customer-create-scenario">进线场景 *</label>
     <Select id="customer-create-scenario" aria-label="进线场景" disabled={!canEdit} value={draft.scenario} onChange={scenario=>setDraft({...draft,scenario})}
      options={[{value:'new',label:'首次咨询'},{value:'repurchase',label:'历史复购'},{value:'outside_cycle',label:'周期外老客'}]}/>
    </div>
   </div>
   <div className="form-field"><label htmlFor="customer-create-source">用户来源 *</label>
    <Select id="customer-create-source" aria-label="用户来源" aria-required="true" disabled={!canEdit||!options?.sources.length}
     loading={optionsLoading} value={draft.user_source||undefined} placeholder="请选择用户来源" options={options?.sources}
     onChange={user_source=>{if(canEdit)setDraft({...draft,user_source});}}/>
    {options&&!options.sources.length&&<div className="form-hint">暂无来源选项，请联系管理员配置。</div>}
   </div>
   <div className="form-field customer-create-welcome-field"><label htmlFor="customer-create-welcome">欢迎语 *</label>
    <Input.TextArea id="customer-create-welcome" disabled={!canEdit} required aria-required="true"
     autoSize={{minRows:4,maxRows:8}} maxLength={8000} showCount value={welcomeContent}
     onChange={event=>{if(canEdit)setWelcomeDrafts({...welcomeDrafts,[draft.scenario]:event.target.value});}}/>
   </div>
   <div className="form-field"><label htmlFor="customer-create-product">目标商品 *</label>
    <Select id="customer-create-product" aria-label="目标商品" aria-required="true" disabled={!canEdit} loading={optionsLoading}
     placeholder="请选择目标商品" showSearch={{optionFilterProp:'label'}}
     value={draft.repurchase_target_id&&draft.product_id?JSON.stringify([draft.repurchase_target_id,draft.product_id]):undefined}
     onChange={value=>{if(canEdit){const [repurchase_target_id,product_id]=JSON.parse(value) as [string,string];setDraft({...draft,repurchase_target_id,product_id});}}}
     options={options?.targets.flatMap(target=>target.products.map(product=>({
      value:JSON.stringify([target.repurchase_target_id,product.product_id]),
      label:`${product.name}${product.specification?`（${product.specification}）`:''} · ${target.name}`,
     })))}/>
   </div>
   {draft.scenario!=='new'&&<CustomerCreateOrderFields disabled={!canEdit} value={draft} onChange={value=>{if(canEdit)setDraft(value);}}/>}
  </div>
 </Modal>;
}

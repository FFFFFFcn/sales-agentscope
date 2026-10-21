import {api} from './api';
import {firstConsultationWelcome} from './frontend-welcome';

const returningCustomerWelcome=`您好！欢迎老朋友😊我是您的健康顾问。
看到您之前选购过咱们筋骨相关产品，想了解下您现在恢复得怎么样？
目前还有哪里不舒服吗？有没有继续在用产品？
我帮您看看是否需要续用，老客户有专属复购套餐。`;

export const scenarioWelcomes={
 new:(_source:string)=>firstConsultationWelcome,
 repurchase:()=>returningCustomerWelcome,
 outside_cycle:()=>returningCustomerWelcome,
};
type Receipt={message_id:string;conversation_id:string;seq:number;status:string;source_kind:string};
type Welcome={customer_id:string;conversation_id:string;body:{conversation_id:string;client_message_id:string;text:string};receipt?:Receipt};
const prefix='sales-scenario-welcome-v1:';
const active=new Map<string,Promise<Receipt>>();
function key(scope:string,conversation:string){return prefix+JSON.stringify([scope,conversation]);}

async function transmit(storageKey:string,welcome:Welcome):Promise<Receipt>{
 if(welcome.receipt)return welcome.receipt;
 const running=active.get(storageKey);if(running)return running;
 const operation=(async()=>{
  const receipt=await api<Receipt>(`/business/customers/${encodeURIComponent(welcome.customer_id)}/welcome`,welcome.body);
  if(receipt.conversation_id!==welcome.conversation_id||!receipt.message_id||!Number.isInteger(receipt.seq)||receipt.seq<1||receipt.status!=='visible'||receipt.source_kind!=='business_api')
   throw new Error('欢迎语回执未确认，请核对原请求');
  localStorage.setItem(storageKey,JSON.stringify({...welcome,receipt}));
  return receipt;
 })();
 active.set(storageKey,operation);
 try{return await operation;}finally{active.delete(storageKey);}
}

export async function sendScenarioWelcome(scope:string,created:{customer_id:string;conversation_id:string},creation:Record<string,unknown>){
 if(created.customer_id.startsWith('harness-'))throw new Error('当前为本地会话，无法写入正式业务欢迎语');
 const storageKey=key(scope,created.conversation_id), saved=localStorage.getItem(storageKey);
 const scenario=String(creation.scenario||'new') as keyof typeof scenarioWelcomes;
 if(!Object.hasOwn(scenarioWelcomes,scenario))throw new Error('欢迎语进线场景无效');
 const text=typeof creation.welcome_text==='string'?creation.welcome_text:scenarioWelcomes[scenario](String(creation.user_source||'其他'));
 if(!text.trim()||text.length>8000)throw new Error('请填写欢迎语（最多 8000 个字符）');
 const welcome:Welcome=saved?JSON.parse(saved):{
  ...created,body:{conversation_id:created.conversation_id,client_message_id:`welcome-${String(creation.request_id)}`,
   text},
 };
 if(welcome.customer_id!==created.customer_id||welcome.conversation_id!==created.conversation_id)throw new Error('欢迎语缓存会话不匹配');
 localStorage.setItem(storageKey,JSON.stringify(welcome));
 return transmit(storageKey,welcome);
}

export async function resumeScenarioWelcomes(scope:string){
 const results:Promise<Receipt>[]=[];
 for(let index=0;index<localStorage.length;index++){
  const storageKey=localStorage.key(index);if(!storageKey?.startsWith(prefix))continue;
  const identity=JSON.parse(storageKey.slice(prefix.length));if(identity[0]!==scope)continue;
  const welcome:Welcome=JSON.parse(localStorage.getItem(storageKey)||'null');
  if(welcome&&!welcome.receipt&&welcome.conversation_id===identity[1])results.push(transmit(storageKey,welcome));
 }
 const settled=await Promise.allSettled(results);
 if(settled.some(row=>row.status==='rejected'))throw new Error('欢迎语发送尚未确认，请核对原请求');
}

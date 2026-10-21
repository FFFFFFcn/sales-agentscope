export type FrontendWelcome={customer_id:string;conversation_id:string;request_id:string;
 user_source:string;sent_at:string};
const KEY='ai-sales-frontend-welcome-v1:';
export const firstConsultationWelcome='您好！欢迎咨询恒古骨伤愈合剂😊\n我是您的健康顾问，专门针对骨关节、腰腿痛、骨折扭伤这类筋骨问题。\n\n方便简单说下您的情况吗？\n✅哪里不舒服？（腰 / 膝盖 / 脚踝 / 其他关节）\n✅疼痛多久了？有没有骨关节炎、腰突、骨折、类风湿这类问题？\n✅是酸痛、刺痛，还是伴随麻木僵硬？\n我帮您一对一分析，做好指导用药[玫瑰]';
const productWelcome='您好，欢迎咨询恒古骨伤愈合剂\n我是您的健康顾问，专门针对骨关节，腰腿痛，骨折这类筋骨问题\n\n方便简单说下您的情况吗\n哪里不舒服，腰，膝盖，脚踝，还是其他关节\n这次不舒服多久了，之前有过类似情况吗\n是酸痛，刺痛，还是伴随麻木僵硬\n我帮您一对一了解情况，给您参考';
export function welcomeText(source:string){
 return ['赛灵引流','SAILING','骨伤愈合剂'].includes(source)?productWelcome:'您好，很高兴为您服务。';
}
export function rememberWelcome(receipt:FrontendWelcome){
 try{localStorage.setItem(KEY+receipt.customer_id,JSON.stringify(receipt));}catch{/* API receipt restores the welcome if storage is unavailable. */}
}
export function cachedWelcome(customerId:string):FrontendWelcome|undefined{
 try{const row=JSON.parse(localStorage.getItem(KEY+customerId)||'null');
  if(row?.customer_id===customerId&&['conversation_id','request_id','user_source','sent_at'].every(key=>typeof row[key]==='string'))return row;
 }catch{/* Ignore invalid browser cache. */}
}
export function welcomeMessage(receipt?:FrontendWelcome|null){
 return receipt?[{message_id:`frontend-welcome-${receipt.conversation_id}-${receipt.request_id}`,
  seq:null,role:'ai' as const,content:welcomeText(receipt.user_source),message_type:1,
  sent_at:receipt.sent_at,is_welcome:true,source_kind:'frontend_welcome' as const}]:[];
}

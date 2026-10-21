export type HumanPending={scope:string;customerId:string;conversationId:string;
 body:{client_message_id:string;text:string;expected_control_version:number;expected_last_message_seq:number}};
const key=(scope:string,customer:string)=>`ai-sales-human-outbox-v1:${JSON.stringify([scope,customer])}`;
export function readHumanPending(scope:string,customer:string):HumanPending|null{
 const raw=sessionStorage.getItem(key(scope,customer));
 if(!raw)return null;
 const row=JSON.parse(raw);
 if(row?.scope!==scope||row?.customerId!==customer||typeof row.conversationId!=='string'||
  typeof row.body?.client_message_id!=='string'||typeof row.body?.text!=='string'||
  !Number.isInteger(row.body.expected_control_version)||!Number.isInteger(row.body.expected_last_message_seq))
  throw new Error('原人工消息记录无法读取，请核对后继续');
 return row;
}
export function saveHumanPending(row:HumanPending){sessionStorage.setItem(key(row.scope,row.customerId),JSON.stringify(row));}
export function clearHumanPending(row:HumanPending){sessionStorage.removeItem(key(row.scope,row.customerId));}
export function employeeScope(employee:{user_id:string;enterprise_id:string;connection_id?:string}){
 return JSON.stringify([location.origin,employee.connection_id||'current',employee.enterprise_id,employee.user_id]);
}

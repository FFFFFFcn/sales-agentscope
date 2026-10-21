export type ChatCustomer={customer_id:string};
export type ChatConversationIdentity={customer_id:string;conversation_id:string;source_kind?:string;delivery_channel?:string;is_demo?:boolean};

/** Null means the URL did not request a customer; an empty value stays explicit. */
export function requestedChatCustomer(hash:string):string|null{
 const query=hash.indexOf('?');
 const params=new URLSearchParams(query<0?'':hash.slice(query+1));
 return params.has('customer_id')?params.get('customer_id')!.trim():null;
}

export function selectedChatCustomer(
 requested:string|null,current:string,customers:ChatCustomer[],isVisible:(id:string)=>boolean,allowUnlisted=false,
):string{
 if(requested!==null)return requested&&isVisible(requested)&&(allowUnlisted||customers.some(row=>row.customer_id===requested))?requested:'';
 if(current&&isVisible(current)&&(allowUnlisted||customers.some(row=>row.customer_id===current)))return current;
 return customers.find(row=>isVisible(row.customer_id))?.customer_id||'';
}

/** Sending must check the live URL as well as the verified server identity. */
export function canSendBusinessChat(
 selected:string,requested:string|null,conversation:ChatConversationIdentity|null|undefined,
):boolean{
 return Boolean(selected&&conversation?.conversation_id&&conversation.customer_id===selected&&
  (conversation.delivery_channel==='web'||conversation.source_kind!=='business_api'||conversation.is_demo===true)&&
  (requested===null||requested===selected));
}

export type GeneratedReplySyncState='pending'|'failed'|'confirmed';
type PreviewMessage={message_id:string;role:string;seq:number|null;source_kind?:string;is_welcome?:boolean;
 reply_preview_message_id?:string;preview_after_seq?:number;content?:string|null;
 delivery_part?:{text?:string;title?:string;body?:string}|null};
export const containsThinking=(text:unknown)=>typeof text==='string'&&/<\s*\/?\s*think\b/i.test(text);

/** Chat logs contain formal records and the established fixed welcome receipts only. */
export function visibleConversationMessages<T extends PreviewMessage>(messages:T[]):T[]{
 return messages.filter(row=>row.source_kind!=='generated_reply_preview'&&
  (row.role==='customer'||typeof row.seq==='number'||row.is_welcome===true||row.source_kind==='frontend_welcome'||row.source_kind==='local_agent_opening'))
  .filter((row,index,rows)=>rows.findIndex(other=>other.message_id===row.message_id)===index);
}

export function generatedReplySyncNotice(state:GeneratedReplySyncState|undefined):string{
 return state==='pending'?'同步中':state==='failed'?'同步未确认':'';
}

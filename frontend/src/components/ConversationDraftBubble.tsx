/** One transient reply bubble, shared by the workbench and customer chat. */
export function TypingContent({speaker}:{speaker:'AI'|'人工'|'顾问'}){
 return <span role="status"
  aria-label={`${speaker}正在输入`}>
  正在输入中<span className="typing-dots" aria-hidden="true"><span>.</span><span>.</span><span>.</span></span>
 </span>;
}

export default function ConversationDraftBubble({speaker}:{speaker:'AI'|'人工'|'顾问'}){
 return <div className="message-bubble typing-bubble"><TypingContent speaker={speaker}/></div>;
}

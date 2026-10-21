import {StaffAvatar} from './Avatars';
import type {GeneratedReplySyncState} from '../generated-reply-preview';
import {messageLineBreaks} from '../message-line-breaks';

/** A single live bubble, replaced by the saved whole message after completion. */
export default function StreamingReplyBubble({text,requestId,sales=false,generating=true}:{text:string;requestId?:string;sales?:boolean;generating?:boolean;businessSyncState?:GeneratedReplySyncState}){
 return <div className={`chat-message${sales?' business-preview-message outgoing':''}`} data-reply-stream={requestId}>
  <StaffAvatar/><div className="message-content">
   <div className="message-bubble" style={{whiteSpace:'pre-wrap'}}>{messageLineBreaks(text)}</div>
   {generating&&<div className="message-meta">正在回复…</div>}
  </div>
 </div>;
}

import {deliveredMessageBlock,type DeliveryPart} from '../chatflow-preview';
import {messageTextParts} from '../business-message-links';
import {salesMessageDisplay} from '../sales-message-display';
import {messageLineBreaks} from '../message-line-breaks';

export default function DeliveredMessageContent({content,part,approvedUrls,sales=false,sentence=false}:{content:string|null;part?:DeliveryPart|null;approvedUrls?:string[];sales?:boolean;sentence?:boolean}){
 const block=deliveredMessageBlock(content,part);
 const text=messageLineBreaks(block.text);
 return <div className={block.type==='content'?'delivery-content-block':'delivery-chat-text'}>
  <div>{messageTextParts(sentence?text.trim():text,approvedUrls).map((segment,index)=>segment.href?
   <a key={index} href={segment.href} target="_blank" rel="noopener noreferrer">{segment.text}</a>:
   sales?salesMessageDisplay(segment.text):segment.text)}</div>
 </div>;
}

import {useId,useRef} from 'react';
import {CloseOutlined} from '@ant-design/icons';
import type {DeliveryPart} from '../chatflow-preview';
import {asset,StaffAvatar} from './Avatars';
import './reply-image-message.css';

export type ReplyImageSource={message_id:string;role:string;message_type:number;content:string|null;delivery_part?:DeliveryPart|null};
type ReplyImage={kind:'product'|'consultation';path:string;title:string;alt:string;width:number;height:number};

/** A display-only companion to a reply; never enters business history or the send queue. */
export default function ReplyImageMessage({row,image,sales=false}:{row:ReplyImageSource;image:ReplyImage;sales?:boolean}){
 const previewRef=useRef<HTMLDialogElement>(null);
 const previewId=useId();
 const imageUrl=asset(image.path);
 return <div className={`chat-message reply-image-message ${image.kind}-image-message${sales?' business-preview-message outgoing':''}`}
  data-message-id={`${row.message_id}:${image.kind}-image`} data-source-message-id={row.message_id}
  data-message-role={row.role} data-message-type="image" data-frontend-simulated="true">
  <StaffAvatar/>
  <div className="message-content"><div className="message-bubble reply-image-bubble">
   <button type="button" className="reply-image-preview" aria-label={`预览${image.title}`}
    aria-haspopup="dialog" aria-controls={previewId} onClick={()=>previewRef.current?.showModal()}>
    <img src={imageUrl} alt={image.alt} width={image.width} height={image.height}/>
   </button>
  </div></div>
  <dialog ref={previewRef} id={previewId} className="reply-image-viewer" aria-label={`${image.title}预览`}
   onClick={event=>{if(event.target===event.currentTarget)event.currentTarget.close();}}>
   <div className="reply-image-viewer-surface">
    <header className="reply-image-viewer-header"><span>{image.title}</span>
     <button type="button" className="reply-image-viewer-close" aria-label="关闭图片预览"
      onClick={()=>previewRef.current?.close()}><CloseOutlined/></button>
    </header>
    <div className="reply-image-viewer-body">
     <img src={imageUrl} alt={image.alt} width={image.width} height={image.height}/>
    </div>
   </div>
  </dialog>
 </div>;
}

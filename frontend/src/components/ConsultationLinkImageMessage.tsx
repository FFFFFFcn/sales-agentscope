import {deliveredMessageBlock} from '../chatflow-preview';
import {messageTextParts} from '../business-message-links';
import ReplyImageMessage,{type ReplyImageSource} from './ReplyImageMessage';

export const DOCTOR_INTRODUCTION_MESSAGE='好的，我先把曹医生的介绍发您，您可以了解一下。';
export const CONSULTATION_ENTRY='https://m.xcjk.com/package-studio/pages/doctor/index?doctorId=865&m=&clientId=LSKV0E&safeguardPageReload=1';
const doctorImage={kind:'consultation',path:'doctors/cao-yi-introduction.jpeg',title:'医生介绍图片',
 alt:'曹毅医生介绍',width:1242,height:2200} as const;

export default function ConsultationLinkImageMessage({row,sales=false}:{row:ReplyImageSource;sales?:boolean}){
 if(row.message_type!==1||!['ai','human'].includes(row.role))return null;
 const text=deliveredMessageBlock(row.content,row.delivery_part).text;
 const introduction=text.trim()===DOCTOR_INTRODUCTION_MESSAGE||text.trim().endsWith(`\n${DOCTOR_INTRODUCTION_MESSAGE}`);
 if(!introduction&&!messageTextParts(text).some(part=>part.href===CONSULTATION_ENTRY))return null;
 return <ReplyImageMessage row={row} image={doctorImage} sales={sales}/>;
}

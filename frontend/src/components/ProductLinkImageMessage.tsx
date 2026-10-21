import {messageTextParts} from '../business-message-links';
import {deliveredMessageBlock} from '../chatflow-preview';
import ReplyImageMessage,{type ReplyImageSource} from './ReplyImageMessage';

export const PRODUCT_PURCHASE_URL='https://m.xcjk.com/pages/prod/prod?prodid=274967&clientId=LSKV0E&m=';
const productImage={kind:'product',path:'products/henggu-gushangyu-poster.jpg',title:'商品图片',
 alt:'恒古骨伤愈合剂商品图片',width:1152,height:2048} as const;

export default function ProductLinkImageMessage({row,sales=false}:{row:ReplyImageSource;sales?:boolean}){
 if(row.message_type!==1||!['ai','human'].includes(row.role))return null;
 const text=deliveredMessageBlock(row.content,row.delivery_part).text;
 if(!messageTextParts(text).some(part=>part.href===PRODUCT_PURCHASE_URL))return null;
 return <ReplyImageMessage row={row} image={productImage} sales={sales}/>;
}

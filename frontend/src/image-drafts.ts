import {api,type ImageAttachment} from './api';

/** 工作台与客户对话页共用的图片草稿规则：格式、大小、每批张数与上传接口。 */
export const MAX_IMAGE_BYTES=10*1024*1024;
export const MAX_IMAGES_PER_MESSAGE=4;
const ACCEPTED_TYPES=['image/jpeg','image/png','image/gif','image/webp'];
const ACCEPTED_SUFFIX=/\.(jpe?g|png|gif|webp)$/i;

/** 校验单张图片；通过时返回空字符串，否则返回可直接展示给用户的原因。 */
export function imageRejectReason(file:File):string {
 if(!ACCEPTED_TYPES.includes(file.type)&&!(file.type===''&&ACCEPTED_SUFFIX.test(file.name))) return '请选择 JPEG、PNG、GIF 或 WebP 图片。';
 if(file.size>MAX_IMAGE_BYTES) return `“${file.name}”超过 10 MB，请选择较小的图片。`;
 return '';
}
/** 读取本地图片为不带前缀的 Base64 字符串。 */
export function readImageBase64(file:File):Promise<string> {
 return new Promise<string>((resolve,reject)=>{
  const reader=new FileReader();
  reader.onload=()=>resolve(String(reader.result).split(',')[1]||'');
  reader.onerror=()=>reject(new Error('无法读取图片，请重新选择。'));
  reader.readAsDataURL(file);
 });
}
/** 上传到后端图片接口，返回可随消息发送的附件。 */
export async function uploadImageFile(customerId:string,file:File):Promise<ImageAttachment> {
 if(!customerId) throw new Error('请先选择客户。');
 const data=await readImageBase64(file);
 const result=await api<{image:ImageAttachment}>(`/customers/${encodeURIComponent(customerId)}/images`,{name:file.name,data_base64:data},30000);
 return result.image;
}
/** 把上传失败转成一句可展示的原因，超时单独提示。 */
export function uploadFailureText(file:File,reason:unknown):string {
 const message=reason instanceof Error&&reason.message?reason.message:String(reason);
 const detail=message.startsWith('请求超时')?'上传超时，请重新选择图片上传。':message;
 return `“${file.name}”上传失败：${detail}`;
}

import {useCallback,useEffect,useRef,useState} from 'react';
import {Button,Divider,Flex,Image,Input,Layout,Space,Tag,Typography,Upload} from 'antd';
import {CloseOutlined,CustomerServiceOutlined,LoadingOutlined,PictureOutlined,SendOutlined} from '@ant-design/icons';
import {asset,CustomerAvatar,StaffAvatar} from './Avatars';
import {time} from '../view-model';
import {createUUID} from '../uuid';
import {api,type Config,type Customer,type Detail,type ImageAttachment,type Job} from '../api';
import {useErrorMessage} from '../useErrorMessage';
import {subscribeActivity} from '../activity-events';
import {conversationPreview,customerDisplayName,customerViewMessages,isWaitingForReply,scenarioName} from '../customer-chat';
import {MAX_IMAGES_PER_MESSAGE,imageRejectReason,uploadFailureText,uploadImageFile} from '../image-drafts';
import ConversationDraftBubble from './ConversationDraftBubble';

const {Text,Title}=Typography;
/** 客户视角里只出现接待顾问这一个对话对象，不展示内部状态。 */
const CONSULTANT='用药顾问';
type DraftImage={uid:string;name:string;image?:ImageAttachment};
type OptimisticMessage={customerId:string;clientMessageId:string;content:string;images:ImageAttachment[];createdAt:string};
const OUTBOX_KEY='ai-sales-customer-outbox-v1';
function readOutbox():OptimisticMessage[]{
 try{
  const value=JSON.parse(sessionStorage.getItem(OUTBOX_KEY)||'[]');
  return Array.isArray(value)?value.filter(row=>row&&typeof row.customerId==='string'&&typeof row.clientMessageId==='string'&&typeof row.content==='string'&&typeof row.createdAt==='string'&&Array.isArray(row.images)&&row.images.every((image:ImageAttachment)=>image&&typeof image.id==='string')):[];
 }catch{return [];}
}

/**
 * 客户对话页：客户视角模拟器，工作台创建的客户在这里发消息。
 * 消息走 `/api/customers/{id}/operations` 的 message 操作进入接待流程，
 * AI 回复与工作台的销售回复都从 `messages` 读回，挂在顾问一侧。
 */
export default function ChatPage(){
 const [config,setConfig]=useState<Config>();
 const [customers,setCustomers]=useState<Customer[]>([]);
 const [selected,setSelected]=useState('');
 const selectedRef=useRef(selected);
 selectedRef.current=selected;
 const [detail,setDetail]=useState<Detail>();
 const [loading,setLoading]=useState(false);
 const [drafts,setDrafts]=useState<Record<string,string>>({});
 const [imageDrafts,setImageDrafts]=useState<Record<string,DraftImage[]>>({});
 const imageDraftsRef=useRef<Record<string,DraftImage[]>>({});
 const [imageErrors,setImageErrors]=useState<Record<string,string>>({});
 const [connectionError,setConnectionError]=useState('');
 const [error,setError]=useState('');
 useErrorMessage(connectionError,'暂时无法连接，正在重试');
 useErrorMessage(error);
 useErrorMessage(imageErrors[selected]||'');
 const [outbox,setOutbox]=useState<OptimisticMessage[]>(readOutbox);
 const outboxRef=useRef(outbox);
 const [optimistic,setOptimistic]=useState<OptimisticMessage[]>(outbox);
 const inFlightRef=useRef(new Set<string>());
 const [inFlight,setInFlight]=useState<string[]>([]);
 const dispatching=useRef(false);
 const [displayPendingIds,setDisplayPendingIds]=useState<string[]>([]);
 const activitySignal=useRef<Record<string,string>>({});
 const listRequestSeq=useRef(0);
 const detailRequestSeq=useRef(0);
 const chatEnd=useRef<HTMLDivElement>(null);

 const updateOutbox=useCallback((update:(rows:OptimisticMessage[])=>OptimisticMessage[])=>{
  const next=update(outboxRef.current);outboxRef.current=next;setOutbox(next);
  try{sessionStorage.setItem(OUTBOX_KEY,JSON.stringify(next));}catch{/* UI still retains this tab's messages. */}
 },[]);

 const loadList=useCallback(async()=>{
  const seq=++listRequestSeq.current;
  const result=await api<{customers:Customer[]}>('/customers');
  if(seq===listRequestSeq.current)setCustomers(result.customers);
  return result.customers;
 },[]);
 const loadDetail=useCallback(async(id:string)=>{
  const seq=++detailRequestSeq.current;
  const result=await api<Detail>(`/customers/${encodeURIComponent(id)}`);
  if(seq!==detailRequestSeq.current)return result;
  const signal=result.messages.map(message=>`${message.id}:${message.status}`).join('|');
  if(activitySignal.current[id]!==signal){activitySignal.current[id]=signal;void loadList().catch(()=>{});}
  if(selectedRef.current===id){setDetail(result);setConnectionError('');}
  const confirmed=new Set(result.messages.map(message=>message.client_message_id).filter(Boolean));
  if(outboxRef.current.some(row=>row.customerId===id&&confirmed.has(row.clientMessageId)))
   updateOutbox(rows=>rows.filter(row=>row.customerId!==id||!confirmed.has(row.clientMessageId)));
  setOptimistic(rows=>rows.filter(row=>row.customerId!==id||!confirmed.has(row.clientMessageId)));
  return result;
 },[loadList,updateOutbox]);

 useEffect(()=>{
  let stopped=false;let retry:number|undefined;
  async function connect(){
   try{
    const [configuration,list]=await Promise.all([api<Config>('/config'),loadList()]);
    if(stopped) return;
    setConfig(configuration);setConnectionError('');
    if(!selectedRef.current&&list[0]) setSelected(list[0].id);
   }catch(reason:any){
    if(!stopped){setConnectionError(reason.message);retry=window.setTimeout(connect,3000);}
   }
  }
  void connect();
  return()=>{stopped=true;window.clearTimeout(retry);};
 },[loadList]);
 useEffect(()=>{
  // 后台标签页不轮询：看不到的页面不产生业务读取，切回来由定时器自动补齐。
  const timer=window.setInterval(()=>{if(document.hidden)return;loadList().catch(()=>{});},5000);
  return()=>window.clearInterval(timer);
 },[loadList]);
 useEffect(()=>subscribeActivity(customerId=>{
  if(document.hidden)return;
  void loadList().catch(()=>{});
  const current=selectedRef.current;
  if(current&&(!customerId||customerId===current))void loadDetail(current).catch(()=>{});
 }),[loadList,loadDetail]);
 useEffect(()=>{
  setDetail(undefined);setError('');
  if(!selected) return;
  setLoading(true);
  loadDetail(selected).catch(reason=>{if(selectedRef.current===selected)setConnectionError(reason.message);})
   .finally(()=>{if(selectedRef.current===selected)setLoading(false);});
  const timer=window.setInterval(()=>{if(document.hidden)return;loadDetail(selected).catch(reason=>{if(selectedRef.current===selected)setConnectionError(reason.message);});},2500);
  return()=>window.clearInterval(timer);
 },[selected,loadDetail]);
 useEffect(()=>{chatEnd.current?.scrollIntoView({behavior:'instant',block:'end'});},[detail?.messages.length,detail?.jobs.length,selected]);
 useEffect(()=>{
  const timer=window.setTimeout(()=>setDisplayPendingIds(detail?.pending_message_ids||[]),650);
  return()=>window.clearTimeout(timer);
 },[detail?.conversation_revision,detail?.pending_message_ids?.join('|'),selected]);

 const confirmed=new Set(detail?.messages.map(message=>message.client_message_id).filter(Boolean));
 const localMessages=optimistic.filter(row=>row.customerId===selected&&!confirmed.has(row.clientMessageId));
 const rows=[...customerViewMessages(detail),...localMessages.map(row=>({id:row.clientMessageId,side:'out' as const,content:row.content,created_at:row.createdAt,images:row.images}))];
 const pendingCount=Math.max(displayPendingIds.length,localMessages.length);
 const waiting=isWaitingForReply(detail)&&
  (detail?.customer.reception==='human'||pendingCount===0);
 const draft=drafts[selected]||'';
 const draftImages=imageDrafts[selected]||[];
 const uploading=draftImages.some(row=>!row.image);
 const canSend=!!selected&&!uploading&&(!!draft.trim()||draftImages.length>0);
 const unconfirmed=outbox.filter(row=>row.customerId===selected);

 function choose(id:string){
  setSelected(id);
  setDisplayPendingIds([]);
  setError('');
 }
 function updateImages(id:string,update:(rows:DraftImage[])=>DraftImage[]){
  const next={...imageDraftsRef.current,[id]:update(imageDraftsRef.current[id]||[])};
  imageDraftsRef.current=next;setImageDrafts(next);
 }
 async function uploadImage(file:File,id:string){
  if(!id) return;
  const reason=imageRejectReason(file);
  if(reason){setImageErrors(rows=>({...rows,[id]:reason}));return;}
  if((imageDraftsRef.current[id]||[]).length>=MAX_IMAGES_PER_MESSAGE){setImageErrors(rows=>({...rows,[id]:`每条消息最多 ${MAX_IMAGES_PER_MESSAGE} 张图片，请发送后再添加。`}));return;}
  const uid=createUUID();
  updateImages(id,rows=>[...rows,{uid,name:file.name}]);
  setImageErrors(rows=>({...rows,[id]:''}));
  try{
   const image=await uploadImageFile(id,file);
   updateImages(id,rows=>rows.map(row=>row.uid===uid?{...row,image}:row));
  }catch(failure:any){
   updateImages(id,rows=>rows.filter(row=>row.uid!==uid));
   setImageErrors(rows=>({...rows,[id]:uploadFailureText(file,failure)}));
  }
 }
 async function transmit(message:OptimisticMessage,retry=false){
  if(inFlightRef.current.has(message.clientMessageId))return;
  inFlightRef.current.add(message.clientMessageId);setInFlight([...inFlightRef.current]);
  try{
   await api<{job:Job}>(`/customers/${encodeURIComponent(message.customerId)}/operations`,{
    type:'message',idempotency_key:message.clientMessageId,client_message_id:message.clientMessageId,
    query:message.content,image_ids:message.images.map(image=>image.id),
   });
   updateOutbox(rows=>rows.filter(row=>row.clientMessageId!==message.clientMessageId));
   if(retry)setDrafts(rows=>rows[message.customerId]?.trim()===message.content?{...rows,[message.customerId]:''}:rows);
   void Promise.allSettled([loadDetail(message.customerId),loadList()]);
  }catch{
   // The request may have reached the server. Keep its exact ID and body for retry.
   setDrafts(rows=>rows[message.customerId]?rows:{...rows,[message.customerId]:message.content});
   setError('消息发送失败，请稍后重试。');
  }finally{
   inFlightRef.current.delete(message.clientMessageId);setInFlight([...inFlightRef.current]);
  }
 }
 function send(){
  if(!canSend||dispatching.current)return;
  dispatching.current=true;
  const id=selected;const text=draft.trim();
  const images=draftImages.flatMap(row=>row.image?[row.image]:[]);
  const retry=outboxRef.current.find(row=>row.customerId===id&&row.content===text&&
   JSON.stringify(row.images.map(image=>image.id))===JSON.stringify(images.map(image=>image.id)));
  const message=retry||{customerId:id,clientMessageId:createUUID(),content:text,images,createdAt:new Date().toISOString()};
  if(!retry){updateOutbox(rows=>[...rows,message]);setOptimistic(rows=>[...rows,message]);}
  updateImages(id,()=>[]);setDrafts(rows=>({...rows,[id]:''}));setError('');
  void transmit(message,!!retry);
  queueMicrotask(()=>{dispatching.current=false;});
 }

 return <Layout className="app-shell chat-page">
  <Layout.Header className="topbar">
   <Flex align="center" gap={12}>
    <img className="brand-logo" src={asset('brand/ai-sales-logo.png')} alt="AI 销售 Logo"/>
    <Title level={4} style={{margin:0}}>AI 销售</Title><Divider vertical/><Text className="workspace-name">客户对话</Text>
   </Flex>
  </Layout.Header>
  <Layout.Content className="chat-body">
   <aside className="panel chat-sessions" aria-label="客户列表">
    <div className="panel-heading"><Title level={5} style={{margin:0}}>对话列表</Title></div>
    <div className="customer-list">
     {customers.map(item=><button className={`customer-row${item.id===selected?' selected':''}`} key={item.id}
      aria-label={`以${customerDisplayName(item)}的身份对话`} aria-pressed={item.id===selected} onClick={()=>choose(item.id)}>
      <CustomerAvatar/>
      <div className="customer-copy">
       <Flex justify="space-between" align="center" gap={5}>
        <span className="customer-title"><Text strong className="customer-name">{customerDisplayName(item)}</Text><Tag variant="filled">{scenarioName(config,item.scenario)}</Tag></span>
        <Text type="secondary" className="customer-time">{item.last_activity_at?time(item.last_activity_at):''}</Text>
       </Flex>
       <Text type="secondary" ellipsis className="customer-preview">{conversationPreview(item)}</Text>
      </div>
     </button>)}
     {!customers.length&&<div className="chat-list-empty">
      <Text type="secondary">还没有客户，请先在销售工作台新建测试客户。</Text>
     </div>}
    </div>
   </aside>
   <section className="panel chat-main" aria-label="客户视角会话">
    {selected?<>
     <header className="chat-header">
      <StaffAvatar/>
      <div className="chat-person">
       <Title level={5} style={{margin:0}}>{CONSULTANT}</Title>
      </div>
     </header>
     <div className="messages" role="log" aria-label="客户视角消息" aria-live="polite">
      {loading&&!rows.length?<div className="empty-chat"><LoadingOutlined/><p>正在读取会话</p></div>
       :!rows.length?<div className="empty-chat">
        <div className="empty-chat-icon"><CustomerServiceOutlined/></div>
        <h3>还没有消息</h3>
        <p>发一条消息，顾问会在这里回复你。</p>
       </div>
       :rows.map(item=><div className={`chat-message${item.side==='out'?' outgoing':''}`} key={item.id}>
        {item.side==='out'?<CustomerAvatar size={34}/>:<StaffAvatar/>}
        <div className="message-content">
         <div className="message-bubble">
          {item.content&&<span>{item.content}</span>}
          {!!item.images.length&&<div className="sent-attachment"><Image.PreviewGroup>{item.images.map(image=><Image key={image.id} src={image.url} alt={image.name} width={160}/>)}</Image.PreviewGroup></div>}
         </div>
         <div className="message-meta"><Text type="secondary">{time(item.created_at)}</Text></div>
        </div>
       </div>)}
      {waiting&&<div className="chat-message typing-message">
       <StaffAvatar/>
       <div className="message-content"><ConversationDraftBubble speaker="顾问"/></div>
      </div>}
      {pendingCount>0&&<div className="pending-group" role="status">{pendingCount} 条消息待统一回复，正在按最新内容处理</div>}
      <div ref={chatEnd}/>
     </div>
     <div className="composer">
      {!!draftImages.length&&<div className="pending-attachment"><Image.PreviewGroup>{draftImages.map(row=><div className="draft-image" key={row.uid}>
       {row.image?<Image src={row.image.url} alt={row.name} width={64} height={64}/>:<div className="image-uploading"><LoadingOutlined/><span>上传中</span></div>}
       <Button className="remove-image" type="text" size="small" aria-label={`移除图片 ${row.name}`} icon={<CloseOutlined/>} onClick={()=>updateImages(selected,rows=>rows.filter(image=>image.uid!==row.uid))}/>
      </div>)}</Image.PreviewGroup></div>}
      {unconfirmed.length>0&&<Button type="link" disabled={unconfirmed.every(row=>inFlight.includes(row.clientMessageId))}
       onClick={()=>{for(const row of unconfirmed)void transmit(row,true);}}>重试未确认消息（{unconfirmed.length}）</Button>}
      <Input.TextArea aria-label="客户消息内容" value={draft} onChange={event=>setDrafts(rows=>({...rows,[selected]:event.target.value}))}
       placeholder="与AI销售聊聊" variant="borderless" autoSize={{minRows:3,maxRows:5}}
       onKeyDown={event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.nativeEvent.isComposing){event.preventDefault();void send();}}}/>
      <Flex align="center" justify="space-between" className="composer-bottom">
       <Space size={10} className="composer-tools">
        <Upload accept=".jpg,.jpeg,.png,.gif,.webp,image/jpeg,image/png,image/gif,image/webp" multiple showUploadList={false}
         beforeUpload={file=>{void uploadImage(file,selected);return false;}} disabled={draftImages.length>=MAX_IMAGES_PER_MESSAGE}>
         <Button type="text" icon={<PictureOutlined/>} disabled={draftImages.length>=MAX_IMAGES_PER_MESSAGE}>添加图片</Button>
        </Upload>
       </Space>
       <Button type="primary" icon={<SendOutlined/>} disabled={!canSend} onClick={send}>发送</Button>
      </Flex>
     </div>
    </>:<div className="empty-chat">
     <div className="empty-chat-icon"><CustomerServiceOutlined/></div>
     <h3>选择一个客户</h3>
     <p>左侧选择工作台创建的客户，即可用该客户的视角与{CONSULTANT}对话。</p>
    </div>}
   </section>
  </Layout.Content>
 </Layout>;
}

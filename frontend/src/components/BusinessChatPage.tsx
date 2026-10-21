import {readChatCache,saveChatCache} from '../customer-chat-cache';
import {useCustomerUnread} from '../useCustomerUnread';
import {chatExportText,downloadChatText,readExportMessages} from '../chat-export';
import JumpToLatest from './JumpToLatest';
import {useEffect,useMemo,useRef,useState,type CSSProperties} from 'react';
import {useMobileChatViewport} from '../useMobileChatViewport';
import {useLazyCustomerRows} from '../useLazyCustomerRows';
import {useLazyMessageHistory} from '../useLazyMessageHistory';
import {Badge,Button,Divider,Empty,Flex,Input,Layout,Menu,Select,Typography} from 'antd';
import {DownloadOutlined,ReloadOutlined,SearchOutlined} from '@ant-design/icons';
import {api} from '../api';
import {createChatReadScheduler} from '../chat-read-scheduler';
import {createConversationReads,createDirectoryEntryUpdates,conversationIsBusy,affectsDirectoryRow,affectsConversation,type BusinessIdentity,type BusinessSnapshot} from '../conversation-reads';
import {employeeScope} from '../human-outbox';
import {isCustomerVisible,visibleCustomerPage,readLoadedCustomerPages} from '../customer-visibility';
import {useDiagnosticMessage} from '../useErrorMessage';
import {subscribeActivity} from '../activity-events';
import {createUUID} from '../uuid';
import {stageKeys,stageNames,time} from '../view-model';
import {latestCustomerFirst} from '../customer-list-order';
import {asset,CustomerAvatar,StaffAvatar} from './Avatars';
import BusinessConnectionModal from './BusinessConnectionModal';
import {HoverHintsDisabled} from './HoverHints';
import {businessReplyState,replyRevisionRegressed,type BusinessReplyProgress} from '../business-reply-state';
import {canSendBusinessChat,requestedChatCustomer,selectedChatCustomer} from '../business-chat-identity';
import type {DeliveryPart} from '../chatflow-preview';
import DeliveredMessageContent from './DeliveredMessageContent';
import ProductLinkImageMessage from './ProductLinkImageMessage';
import ConsultationLinkImageMessage from './ConsultationLinkImageMessage';
import MessageCopyButton from './MessageCopyButton';
import {deliveredMessageBlock} from '../chatflow-preview';
import {visibleConversationMessages} from '../generated-reply-preview';

import {welcomeMessage,type FrontendWelcome} from '../frontend-welcome';

const {Text,Title}=Typography;
const OUTBOX_KEY='ai-sales-business-customer-outbox-v1';
type Customer={customer_id:string;display_name:string;avatar_url?:string|null;
 created_at?:string|null;current_stage?:string|null;reception_mode?:'ai'|'human'|null;unread_count?:number;
 last_message?:{preview:string|null;sent_at?:string|null}|null};
const businessStages=stageKeys.map(key=>`${stageNames[key]}期`);
const directoryTimeFormatter=new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
function directoryTime(value?:string|null){
 const parsed=new Date(value||'');
 return Number.isNaN(parsed.getTime())?'':directoryTimeFormatter.format(parsed);
}
type Message={message_id:string;seq:number|null;role:'customer'|'human'|'ai';content:string|null;
 message_type:number;sent_at?:string|null;approved_urls?:string[];delivery_part?:DeliveryPart|null;is_welcome?:boolean;reply_preview_message_id?:string;preview_after_seq?:number;sync_status?:'pending'|'syncing'|'synced'|'conflict';source_kind?:'local_agent_opening'|'demo_local_visible'|'frontend_welcome'|'generated_reply_preview'};
type Conversation={source_kind?:string;delivery_channel?:string;is_demo?:boolean;customer_id:string;conversation_id:string;control_version?:number;reception_mode:'ai'|'human';last_message_seq:number;
 frontend_welcome?:FrontendWelcome|null;items:Message[];local_visible:Message[];has_more:boolean;next_before_seq:number|null};
type OlderPage={conversationId:string;items:Message[];hasMore:boolean;nextBeforeSeq:number|null};
type Pending={customerId:string;conversationId?:string;clientMessageId:string;text:string;createdAt:string;
 ackMessageId?:string;ackSeq?:number};

function readOutbox():Pending[]{
 try{
  const rows=JSON.parse(sessionStorage.getItem(OUTBOX_KEY)||'[]');
  return Array.isArray(rows)?rows.filter(row=>row&&typeof row.customerId==='string'&&
   typeof row.clientMessageId==='string'&&typeof row.text==='string'&&
   typeof row.createdAt==='string'):[];
 }catch{return [];}
}

function AdvisorMessages({row}:{row:Message}){
 const text=deliveredMessageBlock(row.content,row.delivery_part).text;
 return <><div className="chat-message" data-message-id={row.message_id} data-message-seq={row.seq??undefined} data-message-role={row.role} data-streaming-delivery={row.delivery_part?.streaming_delivery||undefined} data-sentence-index={row.delivery_part?.sentence_index}>
   <StaffAvatar/><div className="message-content"><div className="message-bubble"><DeliveredMessageContent content={row.content}
    part={row.delivery_part} approvedUrls={row.role==='ai'?(row.approved_urls||[]):undefined}/></div>
    <div className="message-meta">
     {row.sent_at&&<Text type="secondary">{time(row.sent_at)}</Text>}{text&&<MessageCopyButton content={text}/>}</div>
   </div>
  </div><ProductLinkImageMessage row={row}/><ConsultationLinkImageMessage row={row}/></>;
}

/** Customer-facing view of the same fixed business conversation used by the sales desk. */
export default function BusinessChatPage(){
 const {mobile,height:viewportHeight}=useMobileChatViewport();
 const mobileRef=useRef(mobile);mobileRef.current=mobile;
 const [customers,setCustomers]=useState<Customer[]>([]);
 const [storageScope,setStorageScope]=useState<string>();
 const storageScopeRef=useRef<string|undefined>(undefined);

 const notifyConversationRead=useRef<(()=>void)|undefined>(undefined);
 const updateDirectoryRowRef=useRef<((id:string)=>void)|null>(null);
 const [customerSearch,setCustomerSearch]=useState('');
 const [stageFilter,setStageFilter]=useState('all');
 const [addedDays,setAddedDays]=useState('all');
 const [receptionFilter,setReceptionFilter]=useState('all');
 const [customerTotal,setCustomerTotal]=useState(0);
 const directoryFilterActive=Boolean(customerSearch.trim()||stageFilter!=='all'||addedDays!=='all'||receptionFilter!=='all');
 const directoryFilterRef=useRef(directoryFilterActive);directoryFilterRef.current=directoryFilterActive;
 const customerTotalRef=useRef(customerTotal);customerTotalRef.current=customerTotal;
 const hiddenCustomerIds=useRef(new Set<string>());
 const [customerPage,setCustomerPage]=useState(0);
 const customerPageRef=useRef(customerPage);customerPageRef.current=customerPage;
 const directoryGeneration=useRef(0);
 const directoryFirstPageOnly=useRef(false);
 const directoryRunning=useRef(false);
 const loadingMoreRef=useRef(false);
 const directoryRead=useRef<(()=>void)|undefined>(undefined);
 const conversationRead=useRef<(()=>Promise<Conversation|undefined>)|undefined>(undefined);
 const [loadingMore,setLoadingMore]=useState(false);
 const [selected,setSelected]=useState('');
 const {acceptSnapshot:markCustomerRead,unreadCount}=useCustomerUnread(storageScope,selected);
 const [exporting,setExporting]=useState(false);
 const exportBusy=useRef(false);
 const [requested,setRequested]=useState(()=>requestedChatCustomer(location.hash));
 const requestedRef=useRef(requested);
 const customersRef=useRef(customers);customersRef.current=customers;
 const routeEpoch=useRef(0);
 const conversationReadSequence=useRef(0);
 const acceptedReadSequence=useRef(0);
 const conversationRef=useRef<Conversation|undefined>(undefined);
 const [conversationError,setConversationError]=useState('');
 const [conversation,setConversation]=useState<Conversation>();
 const [cachedConversation,setCachedConversation]=useState<{scope:string;customer:string;value:Conversation}|null>(null);
 const [replyProgress,setReplyProgress]=useState<BusinessReplyProgress|null>(null);
 const [replyProgressError,setReplyProgressError]=useState(false);
 const [outbox,setOutbox]=useState<Pending[]>(readOutbox);
 const [olderPage,setOlderPage]=useState<OlderPage>();
 const [loadingOlder,setLoadingOlder]=useState(false);
 const [olderError,setOlderError]=useState('');
 const [draft,setDraft]=useState('');
 const sendingIds=useRef(new Set<string>());
 const sentClientIds=useRef(new Map<string,string>());
 const outboxRef=useRef(outbox);
 const [error,setError]=useState('');
 useDiagnosticMessage(error,'customer-chat');
 useDiagnosticMessage(olderError,'customer-chat-history');
 const syncRetryCounts=useRef<Record<string,number>>({});
 const nextRetryAt=useRef<Record<string,number>>({});
 const current=customers.find(row=>row.customer_id===selected);
 const selectedRef=useRef(selected);
 selectedRef.current=selected;
 useEffect(()=>()=>{
  routeEpoch.current+=1;conversationRef.current=undefined;
 },[]);

 function updateOutbox(update:(rows:Pending[])=>Pending[]){
  const next=update(outboxRef.current);
  outboxRef.current=next;
  sessionStorage.setItem(OUTBOX_KEY,JSON.stringify(next));
  setOutbox(next);
 }

 function applySelected(customerId:string){
  if(selectedRef.current===customerId)return;
  routeEpoch.current+=1;
  selectedRef.current=customerId;conversationRef.current=undefined;
  setSelected(customerId);setConversation(undefined);setReplyProgress(null);
  setConversationError('');setDraft('');setError('');
 }

 function selectForViewport(customerId:string|null,currentId:string,rows:Customer[],allowUnlisted:boolean){
  if(mobileRef.current&&!customerId)return '';
  return selectedChatCustomer(customerId,currentId,rows,isCustomerVisible,allowUnlisted);
 }

 function applyRoute(){
  const customerId=requestedChatCustomer(location.hash);
  requestedRef.current=customerId;setRequested(customerId);
  applySelected(selectForViewport(customerId,selectedRef.current,customersRef.current,customersRef.current.length<customerTotalRef.current));
 }

 function chooseCustomer(customerId:string){
  const hash=`#/chat?customer_id=${encodeURIComponent(customerId)}`;
  if(mobileRef.current)history.pushState({customerChatFromList:true},'',hash);
  else location.hash=hash;
  applyRoute();
 }

 function returnToCustomers(){
  if(history.state?.customerChatFromList){history.back();return;}
  history.replaceState(null,'','#/chat');
  applyRoute();
 }

 useEffect(()=>{applyRoute();},[mobile]);

 useEffect(()=>{
  window.addEventListener('hashchange',applyRoute);
  window.addEventListener('popstate',applyRoute);
  return()=>{
   window.removeEventListener('hashchange',applyRoute);
   window.removeEventListener('popstate',applyRoute);
  };
 },[]);

 function acceptConversation(customerId:string,result:Conversation,epoch:number,readSequence:number){
  if(routeEpoch.current!==epoch||selectedRef.current!==customerId||readSequence<acceptedReadSequence.current)return false;
  if(result.customer_id!==customerId||!result.conversation_id)throw new Error('会话归属无法确认，请刷新后重试');
  const prior=conversationRef.current;
  if(prior&&prior.customer_id===customerId&&prior.conversation_id!==result.conversation_id)
   throw new Error('会话归属无法确认，请刷新后重试');
  if(prior&&prior.customer_id===customerId&&prior.conversation_id===result.conversation_id&&
   result.last_message_seq<prior.last_message_seq)return false;
  acceptedReadSequence.current=readSequence;
  conversationRef.current=result;setConversation(result);
  saveChatCache(storageScopeRef.current||'',customerId,result);
  setCachedConversation({scope:storageScopeRef.current||'',customer:customerId,value:result});
  return true;
 }

 useEffect(()=>{
  const updates=createDirectoryEntryUpdates<Customer>(
   ()=>({rows:customersRef.current,scope:storageScopeRef.current||''}),
   id=>api<{identity:BusinessIdentity;customer:Customer}>(`/business/customers/${encodeURIComponent(id)}/directory-entry`),
   row=>setCustomers(rows=>rows.map(current=>current.customer_id===row.customer_id?row:current)),
   reason=>setError(reason instanceof Error?reason.message:'客户列表读取失败'),
  );
  updateDirectoryRowRef.current=updates.notify;
  return()=>{updates.dispose();updateDirectoryRowRef.current=null;};
 },[]);

 useEffect(()=>{
  let active=true;
  const scheduler=createChatReadScheduler(async()=>{
   directoryRunning.current=true;directoryGeneration.current+=1;
   try{
   const pages=directoryFirstPageOnly.current&&!directoryFilterRef.current?1:Math.max(1,customerPageRef.current,directoryFilterRef.current?Math.ceil(customerTotalRef.current/50):1);
   directoryFirstPageOnly.current=false;
   const result=await readLoadedCustomerPages(page=>api<{customers:Customer[];total?:number;identity?:BusinessIdentity}>(`/business/customers?page=${page}&page_size=50`),pages);
   const identity=result.identity;
   if(!identity)throw new Error('会话归属无法确认，请刷新后重试');
    if(!active)return;
    const nextScope=identity&&typeof identity.user_id==='string'&&typeof identity.enterprise_id==='string'?employeeScope(identity):undefined;
    const identityChanged=Boolean(storageScopeRef.current&&storageScopeRef.current!==nextScope);
    if(identityChanged){routeEpoch.current+=1;conversationRef.current=undefined;}
    storageScopeRef.current=nextScope;setStorageScope(nextScope);
    const visible=visibleCustomerPage(result,hiddenCustomerIds.current);
    const available=visible.customers;
    const combined=available;
    customersRef.current=combined;setCustomers(combined);
    setCustomerTotal(visible.total);
    setCustomerPage(result.pages);
    applySelected(selectForViewport(requestedRef.current,selectedRef.current,combined,combined.length<visible.total));
    setError('');
   }finally{directoryRunning.current=false;}
  });
  const refresh=()=>{void scheduler.request().catch(reason=>{if(active)setError(reason instanceof Error?reason.message:'客户列表读取失败');});};
  directoryRead.current=refresh;refresh();
  return()=>{active=false;scheduler.dispose();directoryRead.current=undefined;};
 },[]);



 // Search/filter requests complete the directory only when the user needs it.
 useEffect(()=>{
  if(!directoryFilterActive||customers.length>=customerTotal)return;
  const timer=window.setTimeout(()=>directoryRead.current?.(),250);
  return()=>window.clearTimeout(timer);
 },[customerSearch,stageFilter,addedDays,receptionFilter,customerTotal]);

 async function loadMoreCustomers(){
  if(loadingMoreRef.current||directoryRunning.current||customerPage<1||customers.length>=customerTotal)return;
  const generation=directoryGeneration.current;
  loadingMoreRef.current=true;setLoadingMore(true);
  try{
   const result=await api<{customers:Customer[];total?:number}>(
    `/business/customers?page=${customerPage+1}&page_size=50`);
   if(generation!==directoryGeneration.current)return;
   const visible=visibleCustomerPage(result,hiddenCustomerIds.current,customers.length+hiddenCustomerIds.current.size+result.customers.length);
   const existing=new Set(customersRef.current.map(row=>row.customer_id));
   const combined=[...customersRef.current,...visible.customers.filter(row=>!existing.has(row.customer_id))];
   customersRef.current=combined;setCustomers(combined);
   applySelected(selectForViewport(requestedRef.current,selectedRef.current,combined,combined.length<visible.total));
   setCustomerTotal(visible.total);
   setCustomerPage(customerPage+1);
   setError('');
  }catch(reason){setError(reason instanceof Error?reason.message:'客户列表读取失败');}
  finally{loadingMoreRef.current=false;setLoadingMore(false);}
 }

 useEffect(()=>{
  if(!selected){setConversation(undefined);setOlderPage(undefined);return;}
  let active=true;
  const epoch=routeEpoch.current;
  let acceptedRevision=-1;
  let acceptedLastSeq=-1;
  let acceptedProgress:BusinessReplyProgress|null=null;
  let boundConversationId:string|undefined;
  setConversation(undefined);conversationRef.current=undefined;
  const cached=readChatCache<Conversation>(storageScope||'',selected);
  setCachedConversation(cached?{scope:storageScope||'',customer:selected,value:cached}:null);
  setConversationError('');
  setReplyProgress(null);setReplyProgressError(false);
  setOlderPage(undefined);
  setLoadingOlder(false);
  setOlderError('');
  async function refresh(){
   const readSequence=++conversationReadSequence.current;
   try{
    const snapshot=api<BusinessSnapshot<Conversation,BusinessReplyProgress>>(
     `/business/customers/${encodeURIComponent(selected)}/snapshot?include_panel=false`).then(value=>{
      if(!value.identity||storageScopeRef.current&&employeeScope(value.identity)!==storageScopeRef.current)
       throw new Error('会话归属无法确认，请刷新后重试');
      if(!value.messages||!value.analysis)throw new Error('会话归属无法确认，请刷新后重试');
      return value;
     });
    const [messagesResult,progressResult]=await Promise.allSettled([
     snapshot.then(value=>value.messages),snapshot.then(value=>value.analysis),
    ]);
    if(!active||routeEpoch.current!==epoch||readSequence<acceptedReadSequence.current)return;
    if(messagesResult.status==='rejected')throw messagesResult.reason;
    const result=messagesResult.value;
    if(boundConversationId&&result.conversation_id!==boundConversationId)throw new Error('会话归属无法确认，请刷新后重试');
    if(!Number.isInteger(result.last_message_seq)||result.last_message_seq<0)throw new Error('会话消息序号无法确认，请刷新后重试');
    if(result.last_message_seq<acceptedLastSeq)return;
    if(!acceptConversation(selected,result,epoch,readSequence))return;
    boundConversationId=result.conversation_id;acceptedLastSeq=result.last_message_seq;
    const progress=progressResult.status==='fulfilled'?progressResult.value:null;
    const metadata=progress as (BusinessReplyProgress&{customer_id?:string;conversation_id?:string;analysis_revision?:number|null})|null;
    const owned=Boolean(progress&&(!metadata?.customer_id||metadata.customer_id===selected)&&
     (!metadata?.conversation_id||metadata.conversation_id===result.conversation_id)&&
     (!progress.reply||(progress.reply.customer_id===selected&&progress.reply.conversation_id===result.conversation_id))&&
     (!progress.sentence_stream||(progress.sentence_stream.conversation_id===result.conversation_id)));
    const revision=metadata?.analysis_revision;
    const monotonic=revision===undefined||revision===null&&acceptedRevision<0||typeof revision==='number'&&Number.isInteger(revision)&&revision>=0&&revision>=acceptedRevision;
    if(owned&&monotonic&&!replyRevisionRegressed(progress!,acceptedProgress)){
     if(typeof revision==='number')acceptedRevision=revision;
     acceptedProgress=progress;setReplyProgress(progress);setReplyProgressError(false);
    }else if(!owned){setReplyProgress(null);setReplyProgressError(true);}
    const directoryRow=(await snapshot).customer as Customer|undefined;
    if(directoryRow?.customer_id===selected&&active&&routeEpoch.current===epoch&&selectedRef.current===selected){
     setCustomers(rows=>rows.some(row=>row.customer_id===selected)?
      rows.map(row=>row.customer_id===selected?directoryRow:row):[directoryRow,...rows]);
     markCustomerRead(directoryRow);
    }
    setConversationError('');
    setOlderPage(current=>{
     if(!current||current.conversationId!==result.conversation_id)return undefined;
     const first=result.items[0]?.seq;
     const last=current.items.at(-1)?.seq;
     return typeof first==='number'&&typeof last==='number'&&first>last+1?undefined:current;
    });
    const confirmed=new Set(result.items.map(row=>row.message_id));
    updateOutbox(rows=>rows.filter(row=>row.customerId!==selected||
     !(row.conversationId===result.conversation_id&&row.ackMessageId&&confirmed.has(row.ackMessageId))));
    setError('');
    return result;
   }catch(reason){if(active&&routeEpoch.current===epoch&&readSequence>=acceptedReadSequence.current){
    conversationRef.current=undefined;setConversation(undefined);setReplyProgressError(true);
    setConversationError(reason instanceof Error?reason.message:'会话暂时无法读取');
   }throw reason;}
  }
  const scheduler=createConversationReads(refresh,()=>conversationIsBusy(acceptedProgress));
  const requestRead=()=>scheduler.request();
  conversationRead.current=requestRead;
  notifyConversationRead.current=()=>scheduler.notify();
  scheduler.start();
  return()=>{active=false;scheduler.dispose();if(conversationRead.current===requestRead){conversationRead.current=undefined;notifyConversationRead.current=undefined;}};
 },[selected,storageScope]);

 useEffect(()=>subscribeActivity((customerId,kind)=>{
  if(!customerId){if(!document.hidden)directoryRead.current?.();notifyConversationRead.current?.();return;}
  if(kind==='created'||kind==='customer_created'){directoryFirstPageOnly.current=true;directoryRead.current?.();return;}
  if(customerId===selectedRef.current){if(affectsConversation(kind))notifyConversationRead.current?.();}
  else if(affectsDirectoryRow(kind))updateDirectoryRowRef.current?.(customerId);
 },undefined,{reconcileOnInitialConnection:false,reconcileOnVisibility:false,fallbackIntervalMs:false}),[]);

 async function exportChat(){
  if(!conversation||!current||exportBusy.current)return;
  const customerId=selected,conversationId=conversation.conversation_id,name=current.display_name;
  exportBusy.current=true;setExporting(true);
  try{
   const history=await readExportMessages<Message>(customerId,conversationId,cursor=>api<Conversation>(
    `/business/customers/${encodeURIComponent(customerId)}/messages?limit=100${cursor===undefined?'':`&before_seq=${cursor}`}`));
   const rows=visibleConversationMessages([...welcomeMessage(conversation.frontend_welcome),...history]);
   downloadChatText(name,chatExportText(name,customerId,conversationId,rows));
  }catch(reason){setError(reason instanceof Error?reason.message:'聊天记录导出失败，请重试。');}
  finally{exportBusy.current=false;setExporting(false);}
 }

 async function loadOlder(){
  if(!selected||!conversation||loadingOlder)return;
  const cursor=olderPage?.nextBeforeSeq??conversation.next_before_seq;
  if(typeof cursor!=='number'||!(olderPage?.hasMore??conversation.has_more))return;
  const customerId=selected;
  const conversationId=conversation.conversation_id;
  const epoch=routeEpoch.current;
  setLoadingOlder(true);setOlderError('');
  try{
   const page=await api<Conversation>(
    `/business/customers/${encodeURIComponent(customerId)}/messages?before_seq=${cursor}&limit=30`);
   if(routeEpoch.current!==epoch||selectedRef.current!==customerId||page.customer_id!==customerId||page.conversation_id!==conversationId)return;
   setOlderPage(current=>{
    const prior=current?.conversationId===conversationId?current.items:[];
    const ids=new Set(prior.map(item=>item.message_id));
    return {conversationId,items:[...page.items.filter(item=>!ids.has(item.message_id)),...prior],
     hasMore:page.has_more,nextBeforeSeq:page.next_before_seq};
   });
   return page.items[0]?.message_id;
  }catch(reason){
   if(routeEpoch.current===epoch&&selectedRef.current===customerId)
    setOlderError(reason instanceof Error?reason.message:'更早消息读取失败');
  }finally{if(routeEpoch.current===epoch&&selectedRef.current===customerId)setLoadingOlder(false);}
 }

 async function transmit(row:Pending){
  const customerId=selectedRef.current;
  const epoch=routeEpoch.current;
  const currentConversation=conversationRef.current;
  const isCurrent=()=>routeEpoch.current===epoch&&selectedRef.current===row.customerId&&
   (requestedChatCustomer(location.hash)===null||requestedChatCustomer(location.hash)===row.customerId);
  if(customerId!==row.customerId||!canSendBusinessChat(customerId,requestedChatCustomer(location.hash),currentConversation)||
   !row.conversationId||row.conversationId!==currentConversation?.conversation_id){
   if(customerId===row.customerId)setError('待确认消息的会话归属不匹配，请核对原会话后重试');
   return;
  }
  if(sendingIds.current.has(row.clientMessageId))return;
  sendingIds.current.add(row.clientMessageId);
  setError('');
  try{
   let acknowledged=row;
   if(!row.ackMessageId){
    const receipt=await api<{conversation_id:string;message_id:string;seq:number}>(
     `/business/customers/${encodeURIComponent(row.customerId)}/demo-customer-messages`,
     {client_message_id:row.clientMessageId,conversation_id:row.conversationId,text:row.text},20000);
    if(receipt.conversation_id!==row.conversationId)throw new Error('发送回执的会话归属不匹配，请核对原会话');
    acknowledged={...row,ackMessageId:receipt.message_id,ackSeq:receipt.seq};
    sentClientIds.current.set(`${row.customerId}:${row.conversationId}:${receipt.message_id}`,row.clientMessageId);
    updateOutbox(rows=>rows.map(item=>item.clientMessageId===row.clientMessageId?acknowledged:item));
   }
   if(!isCurrent())return;
   const result=await conversationRead.current?.();
   if(!result||!isCurrent())return;
   if(result.customer_id!==row.customerId||result.conversation_id!==row.conversationId)
    throw new Error('回读会话归属不匹配，请核对原会话');
   if(result.items.some(item=>item.message_id===acknowledged.ackMessageId)||
      (typeof acknowledged.ackSeq==='number'&&result.items.length>0&&typeof result.items[0].seq==='number'&&
       result.items[0].seq>acknowledged.ackSeq))
    updateOutbox(rows=>rows.filter(item=>item.clientMessageId!==row.clientMessageId));
   if(isCurrent()){setError('');directoryRead.current?.();}
   if(outboxRef.current.some(item=>item.clientMessageId===row.clientMessageId)){
    nextRetryAt.current[row.clientMessageId]=Date.now()+2200;
   }else{
    delete syncRetryCounts.current[row.clientMessageId];
    delete nextRetryAt.current[row.clientMessageId];
   }
  }catch(reason){
   if(!isCurrent())return;
   const message=reason instanceof Error?reason.message:'发送状态待确认，请重试';
   setError(message);
   const count=(syncRetryCounts.current[row.clientMessageId]||0)+1;
   syncRetryCounts.current[row.clientMessageId]=count;
   // Invalid ownership must never be retried into a different conversation.
   nextRetryAt.current[row.clientMessageId]=message.includes('归属不匹配')?Infinity:
    Date.now()+Math.min(2200*2**Math.min(count-1,4),30000);

  }finally{
   sendingIds.current.delete(row.clientMessageId);
  }
 }

 // Resume persisted pending messages only after the selected conversation is verified.
 // Retry one at a time and reuse its original idempotency key; receipts only need a read.
 useEffect(()=>{
  const timer=window.setInterval(()=>{
   const customerId=selectedRef.current;
   const verified=conversationRef.current;
   if(!canSendBusinessChat(customerId,requestedChatCustomer(location.hash),verified))return;
   const pending=outboxRef.current.filter(row=>row.customerId===customerId&&
    row.conversationId===verified?.conversation_id);
   if(pending.some(row=>sendingIds.current.has(row.clientMessageId)))return;
   const row=pending[0];
   if(row&&Date.now()>=(nextRetryAt.current[row.clientMessageId]||0))void transmit(row);
  },1000);
  return()=>window.clearInterval(timer);
 },[]);

 function send(){
  const text=draft.trim();
  const customerId=selectedRef.current;
  const verified=conversationRef.current;
  if(!text||text.length>32768||verified?.customer_id!==customerId||
   !canSendBusinessChat(customerId,requestedChatCustomer(location.hash),verified))return;
  const row:Pending={customerId,conversationId:verified!.conversation_id,clientMessageId:createUUID(),text,createdAt:new Date().toISOString()};
  updateOutbox(rows=>[...rows,row]);setDraft('');
  void transmit(row);
 }

 const displayConversation=conversation??(cachedConversation&&cachedConversation.scope===storageScope&&cachedConversation.customer===selected?cachedConversation.value:undefined);
 const pending=outbox.filter(row=>row.customerId===selected);
 const known=new Set(displayConversation?.items.map(row=>row.message_id)||[]);
 const welcome=displayConversation?.frontend_welcome;
 const messages=visibleConversationMessages([...welcomeMessage(welcome),...(displayConversation?.local_visible||[]).filter(row=>row.source_kind==='local_agent_opening'),
  ...(olderPage&&olderPage.conversationId===displayConversation?.conversation_id?olderPage.items:[]),
  ...(displayConversation?.items||[]),...(displayConversation?.local_visible||[]).filter(row=>row.source_kind!=='local_agent_opening')]
  .filter((row,index,rows)=>rows.findIndex(item=>item.message_id===row.message_id)===index));
 const messageHistory=useLazyMessageHistory(messages,JSON.stringify([storageScope,selected,displayConversation?.conversation_id]),{
  hasMore:olderPage?.hasMore??displayConversation?.has_more??false,loading:loadingOlder,loadOlder,
  tailKey:JSON.stringify([outbox.length,mobile?viewportHeight:0]),
 });
 const pendingVisible=pending.filter(row=>!row.ackMessageId||!known.has(row.ackMessageId));
 const latestMessage=messages.at(-1);
 const latestCustomerSeq=Math.max(0,...messages.filter(row=>row.role==='customer').map(row=>row.seq||0));
 const lifecycle=replyProgress?.reply;
 // Expose the original durable reply identity only for this exact customer turn.
 // Internal confirmation requests are not reply jobs and must not replace it.
 const observedReply=conversation&&!replyProgressError&&!conversationError&&pendingVisible.length===0&&conversation.customer_id===selected&&
  latestCustomerSeq>0&&conversation.last_message_seq>=latestCustomerSeq&&
  Number.isInteger(conversation.control_version)&&(conversation.control_version??0)>=0&&
  lifecycle?.customer_id===selected&&lifecycle.conversation_id===conversation?.conversation_id&&
  lifecycle.control_version===conversation.control_version&&Number.isInteger(lifecycle.through_seq)&&lifecycle.through_seq===latestCustomerSeq&&
  typeof lifecycle.request_id==='string'&&lifecycle.request_id.length>0?lifecycle:null;
 const replyState=businessReplyState(latestMessage?.role,replyProgress,replyProgressError,conversation?{
  customerId:selected,conversationId:conversation.conversation_id,controlVersion:conversation.control_version,
  latestCustomerSeq,
 }:undefined);
 useDiagnosticMessage(conversationError,'customer-chat-read');
 useDiagnosticMessage(replyState.notice,'customer-chat-reply');
 useDiagnosticMessage(replyProgress?.reply_error||'','customer-chat-model');
 const canSend=Boolean(current&&canSendBusinessChat(selected,requested,conversation));
 const listedCustomers=useMemo(()=>latestCustomerFirst(customers.filter(row=>{
  const query=customerSearch.trim().toLocaleLowerCase();
  const matchesQuery=!query||row.display_name.toLocaleLowerCase().includes(query);
  const matchesStage=stageFilter==='all'||row.current_stage?.toUpperCase()===stageFilter;
  const matchesReception=receptionFilter==='all'||row.reception_mode===receptionFilter;
  const addedAt=row.created_at?Date.parse(row.created_at):NaN;
  const matchesDays=addedDays==='all'||Number.isFinite(addedAt)&&addedAt<=Date.now()&&Date.now()-addedAt<Number(addedDays)*86_400_000;
  return matchesQuery&&matchesStage&&matchesReception&&matchesDays;
 })),[customers,customerSearch,stageFilter,receptionFilter,addedDays]);
 const customerRows=useLazyCustomerRows(listedCustomers,JSON.stringify([storageScope,customerSearch,stageFilter,receptionFilter,addedDays]),loadMoreCustomers);
 const conversationLoading=Boolean(selected&&!displayConversation&&!conversationError);
 return <HoverHintsDisabled><Layout className="app-shell chat-page"
  data-mobile-view={requested?'conversation':'list'} style={{'--chat-viewport-height':`${viewportHeight}px`} as CSSProperties}>
  <Layout.Header className="topbar business-workbench-topbar"><Flex align="center" gap={12}>
   <BusinessConnectionModal/>
   <Title level={4} style={{margin:0}}><a className="chat-workbench-link" href="#/" target="_blank" rel="noopener noreferrer">AI销冠</a></Title><Divider vertical/>
   <span className="workspace-name" style={{fontSize:14}}>企微私域单品复购智能销售</span>
  </Flex></Layout.Header>
  <Layout.Content className="chat-body">
   <aside className="panel conversations chat-sessions" aria-label="客户列表">
    <div className="panel-heading"><Title level={5} style={{margin:0}}>客户会话</Title>
    </div>
    <div className="list-controls">
     <Input prefix={<SearchOutlined/>} aria-label="搜索微信名" placeholder="搜索微信名"
      allowClear value={customerSearch} onChange={event=>setCustomerSearch(event.target.value)}/>
     <Flex gap={8} className="filter-row">
      <Select aria-label="客户阶段" value={stageFilter} onChange={setStageFilter}
       options={[{value:'all',label:'全部阶段'},...businessStages.map((name,index)=>({value:`LV${index+1}`,label:name}))]}/>
      <Select aria-label="添加时间" value={addedDays} onChange={setAddedDays}
       options={[{value:'all',label:'添加时间'},{value:'1',label:'最近 24 小时'},{value:'7',label:'最近 7 天'},{value:'30',label:'最近 30 天'}]}/>
     </Flex>
     <div className="reception-nav-row"><Menu className="reception-nav" mode="horizontal"
      aria-label="接待状态筛选" selectedKeys={[receptionFilter]} onClick={({key})=>setReceptionFilter(key)}
      items={[{key:'all',label:`全部 ${customerTotal}`},{key:'ai',label:'AI 接待'},{key:'human',label:'人工接待'}]}/></div>
    </div>
    <div className="customer-list" ref={customerRows.listRef} onScroll={customerRows.onScroll}>
     {customerRows.rows.map(row=><button type="button" key={row.customer_id} className={`customer-row${selected===row.customer_id?' selected':''}`}
      aria-label={`以${row.display_name}的身份对话`} aria-pressed={selected===row.customer_id}
      onClick={()=>chooseCustomer(row.customer_id)}>
      <Badge count={unreadCount(row)} size="small" offset={[-2,5]}>
       <CustomerAvatar size={40} src={row.avatar_url}/>
      </Badge><div className="customer-copy"><span className="customer-row-top">
       <Text strong className="customer-name">{row.display_name}</Text>
       <Text type="secondary" className="customer-time">{directoryTime(row.last_message?.sent_at)}</Text>
      </span><span className="customer-row-bottom">
       <Text type="secondary" className="customer-preview" ellipsis>{row.last_message?.preview||'等待开始会话'}</Text>
       {row.reception_mode==='human'&&<span className="reception-badge" role="img" aria-label="人工接待"><img className="sketch-icon" src={asset('sales-panel/icon-reception-ai.svg')} alt=""/></span>}
      </span></div>
     </button>)}
     {!listedCustomers.length&&<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={customers.length?'没有符合筛选条件的客户':'暂无客户会话'}>
      {customers.length>0&&<Button onClick={()=>{setCustomerSearch('');setStageFilter('all');setAddedDays('all');setReceptionFilter('all');}}>重置筛选</Button>}
     </Empty>}
     {loadingMore&&<div className="customer-list-loading" role="status"><Text type="secondary">正在加载客户…</Text></div>}
    </div>
   </aside>
   <section className="panel chat-main" aria-label="客户视角会话">
     <header className="chat-header">
      <button type="button" className="chat-mobile-back" aria-label="返回会话列表" onClick={returnToCustomers}>
       <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m14.5 5-7 7 7 7" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"/></svg>
      </button><div className="chat-person">
      <Title level={5} style={{margin:0}}><span className="chat-header-name">{current?.display_name||'选择一个客户'}</span>
       {mobile&&(conversation?.reception_mode??current?.reception_mode)==='human'&&<span className="reception-badge" role="img" aria-label="人工接待">
        <img className="sketch-icon" src={asset('sales-panel/icon-reception-ai.svg')} alt=""/>
       </span>}
      </Title>
     </div><Flex className="chat-header-actions" gap={8} align="center"><Button aria-label="导出聊天记录" icon={<DownloadOutlined/>} loading={exporting} disabled={!conversation||!current} onClick={()=>void exportChat()}>{mobile?null:'导出记录'}</Button><Button type="text" aria-label="刷新状态" icon={<ReloadOutlined/>}
      onClick={()=>void conversationRead.current?.().catch(()=>{})}/></Flex></header>
    <div className="chat-main-content" inert={conversationLoading||!selected} aria-hidden={conversationLoading||!selected}>
    {selected?<>
     <div className="chat-message-viewport">
     <div className="messages" ref={messageHistory.listRef} onScroll={messageHistory.onScroll} role="log" aria-label="客户视角消息" aria-live="polite" data-customer-id={selected} data-conversation-id={displayConversation?.conversation_id}
      data-sales-request-id={observedReply?.request_id} data-sales-through-seq={observedReply?.through_seq}
      data-sales-control-version={observedReply?.control_version} data-sales-phase={observedReply?.phase}
      data-sales-local-visible={observedReply?.local_visible} data-sales-business-synced={observedReply?.business_synced}
      data-sales-score-submission={observedReply?.score_submission}>
      {messageHistory.hasMore&&<Button type="link" loading={loadingOlder} onClick={()=>void messageHistory.loadMore()}>加载更早消息</Button>}
      {messageHistory.rows.map(row=>row.role==='customer'?<div className="chat-message outgoing" key={row.message_id} data-message-id={row.message_id} data-message-seq={row.seq??undefined} data-message-role={row.role} data-client-message-id={sentClientIds.current.get(`${selected}:${conversation?.conversation_id}:${row.message_id}`)}>
        <CustomerAvatar size={34}/><div className="message-content">
         <div className="message-bubble"><DeliveredMessageContent content={row.content||''}/></div>
         <div className="message-meta">{row.sent_at&&<Text type="secondary">{time(row.sent_at)}</Text>}{row.content&&<MessageCopyButton content={row.content}/>}</div>
        </div>
       </div>:<AdvisorMessages key={row.message_id} row={row}/>)}
      {pendingVisible.map(row=><div
       className="chat-message outgoing" key={row.clientMessageId} data-client-message-id={row.clientMessageId} data-message-role="customer">
       <CustomerAvatar size={34}/><div className="message-content"><div className="message-bubble"><DeliveredMessageContent content={row.text}/></div>
        <div className="message-meta"><MessageCopyButton content={row.text}/></div>
       </div></div>)}
     </div>
     <JumpToLatest visible={messageHistory.showJumpToLatest} onClick={messageHistory.jumpToLatest}/>
     </div>
     <div className="composer">
      <Input.TextArea aria-label="客户消息内容" disabled={!canSend} value={draft} onChange={event=>setDraft(event.target.value)}
       placeholder={conversation?.source_kind==='business_api'&&conversation.delivery_channel!=='web'&&!conversation.is_demo?'通过业务渠道与客户联系':'与AI销售聊聊'} variant="borderless" autoSize={{minRows:mobile?1:3,maxRows:mobile?4:5}}
       onKeyDown={event=>{if(!mobile&&event.key==='Enter'&&!event.shiftKey&&!event.nativeEvent.isComposing){event.preventDefault();send();}}}/>
      <Flex align="center" justify="end" className="composer-bottom">
       <Button type="primary" disabled={!draft.trim()||draft.length>32768||!canSend}
        onClick={send}>发送</Button>
      </Flex>
     </div>
    </>:<div className="empty-chat"/>}
    </div>
    {(conversationLoading||!selected)&&<div className="customer-selection-mask" role="status"
     aria-label={conversationLoading?'正在加载，请稍后...':'选择客户会话，查看具体内容'}>
     <p>{conversationLoading?<>正在加载，请稍后<span className="loading-ellipsis" aria-hidden="true"><span>.</span><span>.</span><span>.</span></span></>:'选择客户会话，查看具体内容'}</p>
    </div>}
   </section>
  </Layout.Content>
 </Layout></HoverHintsDisabled>;
}

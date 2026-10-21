import {readChatCache,saveChatCache} from '../customer-chat-cache';
import {targetOrderUsage} from '../target-order-usage';
import JumpToLatest from './JumpToLatest';
import {welcomeMessage,type FrontendWelcome} from '../frontend-welcome';
import {Fragment,useEffect,useMemo,useRef,useState} from 'react';
import {useLazyCustomerRows} from '../useLazyCustomerRows';
import {useLazyMessageHistory} from '../useLazyMessageHistory';
import {useSalesPanelSnapshot} from '../useSalesPanelSnapshot';
import {useAnalysisPreview} from '../useAnalysisPreview';
import {currentRuntimeProgress} from '../runtime-progress';
import {currentAnalysisPreview} from '../analysis-preview';
import {salesMessageDisplay} from '../sales-message-display';
import {Tooltip} from './HoverHints';
import {Alert,App,Badge,Button,Card,Descriptions,Drawer,Empty,Flex,Input,Menu,Modal,Select,Space,Tabs,Tag,Typography} from 'antd';
import {CommentOutlined,FileTextOutlined,PlusOutlined,ReloadOutlined,RobotOutlined,SearchOutlined} from '@ant-design/icons';
import {api} from '../api';
import {singleFlight} from '../workbench-reads';
import {createConversationReads,createDirectoryEntryUpdates,conversationIsBusy,affectsDirectoryRow,affectsConversation,type BusinessIdentity,type BusinessSnapshot} from '../conversation-reads';
import {employeeScope,readHumanPending,saveHumanPending,clearHumanPending,type HumanPending} from '../human-outbox';
import {useCustomerUnread} from '../useCustomerUnread';
import {requestedChatCustomer} from '../business-chat-identity';
import {isCustomerVisible,visibleCustomerPage,readLoadedCustomerPages} from '../customer-visibility';
import {useDiagnosticMessage,useErrorMessage} from '../useErrorMessage';
import {createUUID} from '../uuid';
import {subscribeActivity,type ChatflowProgress} from '../activity-events';
import {stageKeys,stageNames} from '../view-model';
import {metricTier} from '../view-model';
import {confirmedTargetScore,previewTargetScore} from '../target-score-display';
import {matchesEmotionScope,resolveCurrentEmotion,type EmotionClassification,type EmotionReference} from '../emotion-display';
import {purchaseIntentDisplay,currentPurchaseIntentScore,currentCustomerAnalysisBinding,type CustomerAnalysisBinding} from '../purchase-intent-display';
import BusinessKnowledgeDrawer from './BusinessKnowledgeDrawer';
import BusinessCustomerCreateModal from './BusinessCustomerCreateModal';
import CreateCustomerEntry from './CreateCustomerEntry';
import {useWorkbenchNotices} from '../useWorkbenchNotices';
import {useHumanHandoffNotifications} from '../useHumanHandoffNotifications';
import type {HandoffCustomer} from '../human-handoff-notifications';
import FieldOrigin from './FieldOrigin';
import ConcernTransition from './ConcernTransition';
import UpdatingText,{ANALYSIS_FALLBACK_TEXT} from './UpdatingText';
import {analysisDisplayText} from '../analysis-display';
import {asset,CustomerAvatar,StaffAvatar} from './Avatars';
import {visibleConversationMessages} from '../generated-reply-preview';
import {activeResultReconciliation,businessReplyState,isReplyExecution,currentGeneratedReply,replyRevisionRegressed,pendingScoreNotice,type BusinessReplyProgress} from '../business-reply-state';
import {customerAnalysisState} from '../customer-analysis-state';
import {candidateDeliveryStatus,verifiedPreviewReport,type ChatflowPreviewReport,type DeliveryPart} from '../chatflow-preview';
import SystemOperationLogModal from './SystemOperationLogModal';
import DeliveredMessageContent from './DeliveredMessageContent';
import ProductLinkImageMessage from './ProductLinkImageMessage';
import ConsultationLinkImageMessage from './ConsultationLinkImageMessage';
import MessageCopyButton from './MessageCopyButton';
import AgentWorkSummary from './AgentWorkSummary';
import ReceptionComposer from './ReceptionComposer';
import {currentWorkSummary,type WorkSummary,type WorkSummaryEvidence} from '../work-summary';
import {latestCustomerFirst} from '../customer-list-order';
import '../business-preview.css';

type PreviewSource='business_api'|'local_fixture'|'unavailable';
type DiseaseSource='target'|'business'|'conversation'|'manual';
type DiseaseDetail={name:string;sources:DiseaseSource[]};
type BusinessOrder={order_id?:string|null;order_status?:string|null;paid_at?:string|null;received_at?:string|null;
 source_scope?:string|null;source_updated_at?:string|null;products:{external_line_id?:string|null;product_id?:string|null;
 name?:string|null;specification?:string|null;quantity?:string|number|null}[]};
type Dynamics={customer_analysis_binding?:CustomerAnalysisBinding|null;customer_concern_binding?:CustomerAnalysisBinding|null;profile_id:string;analysis_status:'READY'|'STALE'|'NOT_ANALYZED';analyzed_at?:string|null;
 sync_context?:{profile_id?:string|null;conversation_id?:string|null;through_message_key?:string|null;analysis_revision?:number|null}|null;
 analysis_revision?:number|null;
 current_round_score?:number|null;initial_stage?:string|null;current_stage?:string|null;next_stage?:string|null;
 score_commit_revision?:number|null;score_update_status?:'updated'|'pending'|'not_updated';
 business_score_binding?:{request_id?:string}|null;current_score_binding?:{request_id?:string}|null;
 customer_states?:{state:string;evidence:string}[];concern?:{type:string;description:string;evidence:string}|null;
 intent?:string|null;ai_action_suggestion?:string|null;recommended_script?:string|null;

 emotion_score?:number|null;purchase_intent_score?:number|null;predicted_repurchase_rate?:number|null};
type PreviewPanel={
 customer_concern_binding?:CustomerAnalysisBinding|null;
 emotion_classification?:EmotionClassification|null;
 source_kind:string;
 fallback_reason?:string;
 sources:Record<string,PreviewSource>;
 customer:{customer_id:string;display_name?:string;name?:string;nickname?:string;age?:number|null;
  avatar_url?:string|null;gender?:number|null;user_source?:string|null;acquisition_source?:string|null;
  mobile?:string|null;diseases?:string[];display_diseases?:string[];target_diseases?:string[];
  business_diseases?:string[];conversation_diseases?:string[];manual_diseases?:string[];disease_details?:DiseaseDetail[];
  target_diseases_status?:'configured'|'not_configured'|'unavailable';target_diseases_source?:string;
  created_at?:string|null};
 profile?:{profile_id?:string|null;initial_stage?:string|null;current_stage?:string|null;version_no?:number|null}|null;
 orders?:BusinessOrder[]|null;orders_status?:string;
 target?:{repurchase_target_id:string;name:string;products:{product_id:string;name:string;specification:string}[];
  core_product_id:string;cycle_product_id:string;version_no?:number|null}|null;
 product_usage:{product_id:string;name:string;specification:string;used_days:number|null;status:string;received_at?:string|null}[];
 customer_usage_max:{used_days:number|null;product_id:string|null};
 cycle_product_usage?:{used_days:number|null;product_id:string}|null;
 dynamics?:Dynamics|null;dynamics_status?:string;
 metric_reasons?:{purchase_intent_score?:string;predicted_repurchase_rate?:string;ai_action_suggestion?:string};
 analysis_context:{scoring_scope:string;repurchase_target_id:string;target_snapshot_key:string;core_product_id:string;
  cycle_product_id:string;target_source:string;trusted_target:boolean;commit_ready:boolean;commit_blockers:string[]}|null;
};
type CustomerOption={customer_id:string;display_name:string;avatar_url?:string|null;
 created_at?:string|null;current_stage?:string|null;reception_mode?:'ai'|'human'|null;
 last_message?:{preview:string|null;sent_at?:string|null;sender_type?:number|null}|null;
 unread_count?:number};
type BusinessMessage={seq:number|null;message_id:string;message_key?:string;role:'customer'|'human'|'ai';
 content:string|null;message_type:number;sent_at?:string|null;delivery_part?:DeliveryPart|null;approved_urls?:string[];
 reply_preview_message_id?:string;preview_after_seq?:number;source_kind?:'demo_local_visible'|'local_agent_opening'|'frontend_welcome'|'generated_reply_preview';sync_status?:'pending'|'syncing'|'synced'|'conflict'};
type BusinessMessages={source_kind:'business_api';customer_id?:string;conversation_id:string;
 emotion_reference?:EmotionReference|null;latest_customer_message?:{through_message_key:string;through_message_seq:number}|null;
 reception_mode:'ai'|'human';control_version:number;business_control_version?:number;last_message_seq:number;
 frontend_welcome?:FrontendWelcome|null;items:BusinessMessage[];local_visible:BusinessMessage[];has_more:boolean;next_before_seq:number|null};
type OlderMessages={selection:string;conversationId:string;items:BusinessMessage[];
 hasMore:boolean;nextBeforeSeq:number|null};
type AnalysisProgress=BusinessReplyProgress&{working_summary?:WorkSummary|null;full_analysis?:{persistence_status?:string};execution_owner?:'upstream'|'harness';analysis_owner?:'upstream';emotion_classification?:EmotionClassification|null;customer_id?:string;profile_id?:string;conversation_id:string;analysis_revision:number|null;
 analyzed_through_seq:number|null;through_message_key?:string|null;pending:{request_id:string;resolution:string}|null;
 chatflow_insight?:{real_name:string|null;real_name_evidence:string|null;
  disease_mentions:{name:string;subject:string;assertion:string;evidence:string}[];
  concerns:{description:string;evidence:string}[];primary_intent:string|null;
  emotion_score:number|null;emotion_evidence:string|null;report?:ChatflowPreviewReport|null}|null;
 disease_observations?:{observation_id:string;analysis_revision:number;through_seq:number;
  name:string;subject:'self'|'other'|'unknown';assertion:'affirmed'|'suspected'|'denied';
  evidence:string;source_message_ids:string[]}[]};
type TurnResult={status:string;safety_reason?:string;analysis?:{intents:{evidence:string;type:string;target_product_id:string|null;candidate_rule_ids:string[]}[];
 primary_intent?:string;emotion_score?:number;emotion_evidence?:string;
 concerns?:{type:string;description:string;evidence:string;target_product_id:string|null}[];
 disease_mentions?:{name:string;subject:string;assertion:string;evidence:string}[];_validation_warnings?:string[]};
 evaluation?:{decision:{score:number;level:string;pending_product_attribution?:{reason:string}[]}};
 reply_messages:string[];reply_status:string;sales_action_suggestion?:string|null};

const sourceNames:Record<string,string>={business_api:'业务 API',local_fixture:'本地 mock',unavailable:'暂无数据'};
function SourceTag({source}:{source?:string}){
 return <Tag color={source==='business_api'?'green':source==='local_fixture'?'gold':'default'}>
  {sourceNames[source||'unavailable']||source}
 </Tag>;
}
function text(value:unknown){return value===null||value===undefined||value===''?'待补充':String(value);}
const intentLabels:Record<string,string>={product_question:'咨询产品',usage_information:'说明使用情况',value_recognition:'认可产品价值',positive_experience:'反馈使用改善',stock_status:'说明余量',purchase:'准备购买',transaction_detail:'确认购买细节',purchase_report:'反馈购买情况',price_objection:'顾虑价格',purchase_postponed:'暂缓购买',effect_problem:'顾虑效果',trust_rejection:'存在信任顾虑',marketing_opt_out:'不希望继续联系',discomfort:'反馈身体不适',after_sales:'咨询售后',neutral:'一般交流',unclear:ANALYSIS_FALLBACK_TEXT};
function intentText(value:unknown){return analysisDisplayText(value==null?null:typeof value==='string'?intentLabels[value]||value:String(value));}
function customerDiseaseLabels(customer?:PreviewPanel['customer']){
 const rows=new Map<string,{name:string;path:string}>();
 const add=(value:unknown,path:string)=>{
  const name=typeof value==='string'?value.trim():'';
  if(name&&!rows.has(name))rows.set(name,{name,path});
 };
 for(const key of ['target_diseases','manual_diseases','conversation_diseases','business_diseases','diseases','display_diseases'] as const){
  for(const name of customer?.[key]||[]){
   add(name,`panel.customer.${key}[]`);
  }
 }
 for(const detail of customer?.disease_details||[])add(detail.name,'panel.customer.disease_details[]');
 return [...rows.values()];
}
const businessDateFormatter=new Intl.DateTimeFormat('en-GB',{
 timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',
 hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23',
});
function displayDateTime(value?:string|null){
 if(!value)return '待补充';
 const parsed=new Date(value);
 if(Number.isNaN(parsed.getTime()))return value;
 const parts=Object.fromEntries(businessDateFormatter.formatToParts(parsed).map(part=>[part.type,part.value]));
 return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
}
function orderScope(value?:string|null){return value==='demo_mock'?'业务演示数据':value==='local_fixture'?'本地 mock':text(value);}
function orderQuantity(value?:string|number|null){
 const raw=text(value);
 return /^\d+\.\d+$/.test(raw)?raw.replace(/0+$/,'').replace(/\.$/,''):raw;
}
const concernNames:Record<string,string>={price:'价格',effect:'效果',safety:'安全',trust:'信任',timing:'购买时机',other:'其他'};
const diseaseSubjectNames:Record<string,string>={self:'客户本人',other:'他人',unknown:'主体待核查'};
const diseaseAssertionNames:Record<string,string>={affirmed:'自述患有',suspected:'疑似或担心',denied:'明确否认'};
const businessStages=stageKeys.map(key=>`${stageNames[key]}期`);
const stageTrackWidths=[102.3,105.3,105.3,108.7,100.8];
const stageTrackColors=['#abcbfa','#f8c5a2','#f9e1a1','#f5b2cb','#d3f3e0'];
const stageTrackLabels=['#024bd5','#ff873e','#ecb91b','#f187ac','#268c58'];
const stageTrackTotal=stageTrackWidths.reduce((sum,width)=>sum+width,0);
const stageTrackOffsets=stageTrackWidths.reduce<number[]>((rows,width)=>[...rows,rows.at(-1)!+width],[0])
 .map(offset=>offset/stageTrackTotal*100);
function stageSegmentFill(index:number,progress:number){
 const stop=`${Math.max(0,Math.min(100,(progress-index*20)*5))}%`;
 return `linear-gradient(90deg, ${stageTrackColors[index]} 0 ${stop}, #f3f3f3 ${stop} 100%)`;
}
function stageProgressWidth(progress:number){
 return stageTrackWidths.reduce((sum,width,index)=>sum+width*Math.max(0,Math.min(1,(progress-index*20)/20)),0)/stageTrackTotal*100;
}
function stageIndex(value?:string|null){
 if(!value)return -1;
 const match=/^LV([1-5])$/i.exec(value);
 return match?Number(match[1])-1:-1;
}
function businessStageName(value?:string|null){
 const index=stageIndex(value);
 return index<0?text(value):businessStages[index];
}
function nextBusinessStage(value?:string|null){
 const index=stageIndex(value);
 return index<0?'待了解':index===businessStages.length-1?'已到成交期':businessStages[index+1];
}
function customerSource(customer?:PreviewPanel['customer']|null){
 const source=customer?.user_source || customer?.acquisition_source;
 const names:Record<string,string>={TMALL:'天猫店铺',PACKAGE_CARD:'包裹卡',COMMUNITY:'社群',SAILING:'赛灵引流'};
 return source?names[source]||source:'待补充';
}

export default function BusinessPreview({strict=false}:{strict?:boolean}){
 const {message}=App.useApp();
 const [identity,setIdentity]=useState<{user_id:string;enterprise_id:string;name?:string;demo_customer_id?:string;connection_id?:string}|null>(null);
 const [customers,setCustomers]=useState<CustomerOption[]>([]);
 const customersRef=useRef(customers);customersRef.current=customers;
 const notifyReadsRef=useRef<(()=>void)|null>(null);
 const updateDirectoryRowRef=useRef<((id:string)=>void)|null>(null);
 const [selected,setSelected]=useState(strict?'':'sample');
 const [customerSearch,setCustomerSearch]=useState('');
 const [stageFilter,setStageFilter]=useState('all');
 const [addedDays,setAddedDays]=useState('all');
 const [receptionFilter,setReceptionFilter]=useState('all');
 const [panelState,setPanelState]=useState<{selection:string;revision:number;businessRefresh:number;value:PreviewPanel}|null>(null);
 const [directoryError,setDirectoryError]=useState('');
 const [customerTotal,setCustomerTotal]=useState(0);
 const directoryFilterActive=Boolean(customerSearch.trim()||stageFilter!=='all'||addedDays!=='all'||receptionFilter!=='all');
 const directoryFilterRef=useRef(directoryFilterActive);directoryFilterRef.current=directoryFilterActive;
 const customerTotalRef=useRef(customerTotal);customerTotalRef.current=customerTotal;
 const hiddenCustomerIds=useRef(new Set<string>());
 const refreshDirectoryRef=useRef<(()=>void)|null>(null);
 const [customerPage,setCustomerPage]=useState(0);
 const customerPageRef=useRef(customerPage);customerPageRef.current=customerPage;
 const directoryGeneration=useRef(0);
 const directoryFirstPageOnly=useRef(false);
 const directoryRunning=useRef(false);
 const loadingMoreRef=useRef(false);
 const [loadingMore,setLoadingMore]=useState(false);
 const [panelError,setPanelError]=useState('');
 const [loading,setLoading]=useState(false);
 const [revision,setRevision]=useState(0);
 const [businessRefresh,setBusinessRefresh]=useState(0);
 const [directoryRefresh,setDirectoryRefresh]=useState(0);
 const [workflowProgress,setWorkflowProgress]=useState<string>('');
 const [sampleQuery,setSampleQuery]=useState('');
 const [recentHistory,setRecentHistory]=useState<{role:'user';content:string}[]>([]);
 const [turnResult,setTurnResult]=useState<TurnResult|null>(null);
 const [turnError,setTurnError]=useState('');
 const [analyzing,setAnalyzing]=useState(false);
 const [messagesState,setMessagesState]=useState<{selection:string;revision:number;businessRefresh:number;value:BusinessMessages}|null>(null);
 const [cachedMessages,setCachedMessages]=useState<{scope:string;selection:string;value:BusinessMessages}|null>(null);
 const [olderMessages,setOlderMessages]=useState<OlderMessages|null>(null);
 const [loadingOlderMessages,setLoadingOlderMessages]=useState(false);
 const [olderMessagesError,setOlderMessagesError]=useState('');
 const [messagesError,setMessagesError]=useState('');
 const [analysisState,setAnalysisState]=useState<{scope:string;selection:string;revision:number;businessRefresh:number;readStartedAt:number;value:AnalysisProgress}|null>(null);
 const [analysisError,setAnalysisError]=useState('');
 const [recovering,setRecovering]=useState(false);
 const [recoveryError,setRecoveryError]=useState('');
 const [draft,setDraft]=useState('');
 const [humanPending,setHumanPending]=useState<HumanPending|null>(null);
 const pendingHumanRef=useRef<HumanPending|null>(null);
 const scope=identity?employeeScope(identity):'';
 const {acceptSnapshot:acceptUnreadSnapshot,unreadCount}=useCustomerUnread(scope,selected);
 const scopeRef=useRef(scope);scopeRef.current=scope;
 const refreshReadsRef=useRef<(()=>void)|null>(null);
 const currentMessagesRef=useRef<{selection:string;scope:string;accepted?:BusinessMessages;read:()=>Promise<BusinessMessages>}|null>(null);
 const selectionEpoch=useRef(0);
 const [sendError,setSendError]=useState('');
 useErrorMessage(directoryError);
 useErrorMessage(panelError);
 useErrorMessage(messagesError);
 useErrorMessage(olderMessagesError);
 useErrorMessage(analysisError);
 useDiagnosticMessage(sendError,'workbench-human-message');
 useErrorMessage(recoveryError);
 useErrorMessage(turnError);
 const [sending,setSending]=useState(false);
 const [takeover,setTakeover]=useState<{kind:'script'|'send'|'manual';text?:string}|null>(null);
 const [knowledgeOpen,setKnowledgeOpen]=useState<'scripts'|'products'|null>(null);
 useEffect(()=>{
  if(!knowledgeOpen)return;
  const dismissOutside=(event:MouseEvent)=>{
   const inside=event.composedPath().some(target=>target instanceof Element&&
    target.classList.contains('business-knowledge-drawer'));
   if(!inside)setKnowledgeOpen(null);
  };
  document.addEventListener('click',dismissOutside,true);
  return()=>document.removeEventListener('click',dismissOutside,true);
 },[knowledgeOpen]);
 const [ordersOpen,setOrdersOpen]=useState(false);
 const [logsOpen,setLogsOpen]=useState(false);
 const [operationEvents,setOperationEvents]=useState<(ChatflowProgress&{receivedAt:string})[]>([]);
 const [addDiseaseOpen,setAddDiseaseOpen]=useState(false);
 const [diseaseName,setDiseaseName]=useState('');
 const [diseaseError,setDiseaseError]=useState('');
 useDiagnosticMessage(diseaseError,'workbench-disease');
 const [savingDisease,setSavingDisease]=useState(false);
 const [createOpen,setCreateOpen]=useState(()=>strict&&new URLSearchParams(location.hash.split('?')[1]||'').get('create')==='1');
 const selectedRef=useRef(selected);
 const messageListRef=useRef<HTMLDivElement>(null);
 const acceptedCandidateReports=useRef(new Map<string,{requestId:string;revision:number;throughSeq:number}>());
 selectedRef.current=selected;
 useHumanHandoffNotifications({enabled:strict,identity,onOpen:openHandoffCustomer,
  customerName:id=>customersRef.current.find(row=>row.customer_id===id)?.display_name});
 const panel=panelState?.selection===selected?panelState.value:null;
 const previewEnvelope=useAnalysisPreview(scope||'',selected,strict,conversationIsBusy(analysisState?.selection===selected?analysisState.value:null),messagesState?.selection===selected?messagesState.value.conversation_id:undefined);
 const customer=panel?.customer;
 useErrorMessage(panel?.orders_status==='invalid_response'?'业务订单结构暂不可读':'');
 const businessMessages=messagesState?.selection===selected?messagesState.value:null;
 const currentOlder=olderMessages?.selection===selected&&
  olderMessages.conversationId===businessMessages?.conversation_id?olderMessages:null;
 const analysisProgress=analysisState?.selection===selected?analysisState.value:null;
 const displayDiseases=customerDiseaseLabels(customer).map(row=>row.name);
 const listedCustomers=useMemo(()=>latestCustomerFirst(customers.filter(row=>{
  const query=customerSearch.trim().toLocaleLowerCase();
  const matchesQuery=!query||row.display_name.toLocaleLowerCase().includes(query);
  const matchesStage=stageFilter==='all'||row.current_stage?.toUpperCase()===stageFilter;
  const matchesReception=receptionFilter==='all'||row.reception_mode===receptionFilter;
  const addedAt=row.created_at?Date.parse(row.created_at):NaN;
  const matchesDays=addedDays==='all'||Number.isFinite(addedAt)&&
   addedAt<=Date.now()&&Date.now()-addedAt<Number(addedDays)*86_400_000;
  return matchesQuery&&matchesStage&&matchesReception&&matchesDays;
 })),[customers,customerSearch,stageFilter,receptionFilter,addedDays]);
 const customerRows=useLazyCustomerRows(listedCustomers,JSON.stringify([scope,customerSearch,stageFilter,receptionFilter,addedDays]),loadMoreCustomers);

 function openHandoffCustomer(customer:HandoffCustomer){
  setCustomerSearch('');setStageFilter('all');setAddedDays('all');setReceptionFilter('all');
  setCustomers(rows=>rows.some(row=>row.customer_id===customer.customer_id)
   ?rows.map(row=>row.customer_id===customer.customer_id?{...row,...customer}:row):[customer,...rows]);
  const params=new URLSearchParams(location.hash.split('?')[1]||'');params.set('customer_id',customer.customer_id);
  history.replaceState(null,'',`${location.pathname}${location.search}#/?${params}`);
  selectCustomer(customer.customer_id);notifyReadsRef.current?.();
 }

 function selectCustomer(value:string){
  if(value===selectedRef.current)return;
  const params=new URLSearchParams(location.hash.split('?')[1]||'');
  if(params.has('customer_id')){params.set('customer_id',value);history.replaceState(null,'',`${location.pathname}${location.search}#/?${params}`);}
  setPanelState(null);setLoading(true);setSelected(value);setTurnResult(null);setTurnError('');
  selectionEpoch.current++;setRecentHistory([]);setSampleQuery('');setDraft('');setHumanPending(null);pendingHumanRef.current=null;
  setDirectoryError('');setSendError('');setRecoveryError('');setTakeover(null);setOrdersOpen(false);setAddDiseaseOpen(false);
 }

 async function addDisease(){
  const name=diseaseName.trim();
  if(!name||/[\r\n]/.test(name)){setDiseaseError('请输入单行疾病名称');return;}
  if(Array.from(name).length>40){setDiseaseError('疾病名称最多 40 个字符');return;}
  if(!strict||!selected||savingDisease)return;
  const customerId=selected;
  setSavingDisease(true);setDiseaseError('');
  try{
   const saved=await api<{display_diseases:string[];disease_details:DiseaseDetail[];manual_diseases:string[]}>(
    `/business/customers/${encodeURIComponent(customerId)}/diseases`,{name});
   if(selectedRef.current===customerId){
    setPanelState(current=>current?.selection===customerId?{
     ...current,value:{...current.value,customer:{...current.value.customer,
      display_diseases:saved.display_diseases,disease_details:saved.disease_details,
      manual_diseases:saved.manual_diseases}}}:current);
    setBusinessRefresh(value=>value+1);
   }
   setAddDiseaseOpen(false);setDiseaseName('');
  }catch(reason){setDiseaseError(reason instanceof Error?reason.message:'添加疾病失败');}
  finally{setSavingDisease(false);}
 }

 async function loadOlderMessages(){
  if(!businessMessages||!selected||loadingOlderMessages)return;
  const cursor=currentOlder?.nextBeforeSeq??businessMessages.next_before_seq;
  if(typeof cursor!=='number'||!(currentOlder?.hasMore??businessMessages?.has_more))return;
  const selection=selected,epoch=selectionEpoch.current;
  const conversationId=businessMessages.conversation_id;
  setLoadingOlderMessages(true);setOlderMessagesError('');
  try{
   const page=await api<BusinessMessages>(
    `/business/customers/${encodeURIComponent(selection)}/messages?before_seq=${cursor}&limit=30`);
   if(selectedRef.current!==selection||selectionEpoch.current!==epoch||page.conversation_id!==conversationId)return;
   setOlderMessages(current=>{
    const prior=current?.selection===selection&&current.conversationId===conversationId?current.items:[];
    const ids=new Set(prior.map(item=>item.message_id));
    return {selection,conversationId,
     items:[...page.items.filter(item=>!ids.has(item.message_id)),...prior],
     hasMore:page.has_more,nextBeforeSeq:page.next_before_seq};
   });
   return page.items[0]?.message_id;
  }catch(reason){
   if(selectedRef.current===selection)
    setOlderMessagesError(reason instanceof Error?reason.message:'更早消息读取失败');
  }finally{if(selectedRef.current===selection)setLoadingOlderMessages(false);}
 }

 async function readCurrentMessages(customerId:string){
  const reader=currentMessagesRef.current;
  if(reader?.selection!==customerId)throw new Error('客户已变化，请重新核对会话');
  const epoch=selectionEpoch.current,readScope=scopeRef.current;
  if(reader.scope!==readScope)throw new Error('业务身份已变化，请重新核对');
  const latest=await reader.read();
  if(selectedRef.current!==customerId||selectionEpoch.current!==epoch||scopeRef.current!==readScope)
   throw new Error('客户已变化，请重新核对会话');
  if(latest.customer_id!==undefined&&latest.customer_id!==customerId)
   throw new Error('消息客户归属不一致');
  if(reader.accepted&&(latest.conversation_id!==reader.accepted.conversation_id||latest.last_message_seq<reader.accepted.last_message_seq||latest.control_version<reader.accepted.control_version))
   throw new Error('会话身份或消息版本发生回退，请核对');
  // Preflight shares the in-flight read, but only complete batches publish UI state.
  return latest;
 }

 async function sendHuman(){
  if(!selected||!scope)return;
  const customerId=selected,originalScope=scope,content=draft;
  let pending=pendingHumanRef.current||readHumanPending(originalScope,customerId);
  const recoveringOriginal=Boolean(pending);
  const latest=await readCurrentMessages(customerId);
  if(scopeRef.current!==originalScope)throw new Error('业务身份已变化，请重新核对');
  if(pending&&pending.conversationId!==latest.conversation_id)
   throw new Error('原人工消息会话已变化，请核对原会话');
  if(!pending){
   if(!content.trim())return;
   if(latest.reception_mode!=='human')throw new Error('当前为 AI 接待，请先切换人工接待');
   pending={scope:originalScope,customerId,conversationId:latest.conversation_id,body:{
    client_message_id:createUUID(),text:content,expected_control_version:latest.control_version,
    expected_last_message_seq:latest.last_message_seq}};
   // Storage must succeed before POST; an unknown write always remains recoverable.
   saveHumanPending(pending);pendingHumanRef.current=pending;setHumanPending(pending);
  }
  for(let attempt=0;attempt<2;attempt++){
   if(scopeRef.current!==pending.scope||selectedRef.current!==customerId)throw new Error('业务身份或客户已变化，请核对原消息');
   try{
    const result=await api<{conversation_id?:string;message_id:string}>(
     `/business/customers/${encodeURIComponent(customerId)}/messages`,pending.body);
    if(result.conversation_id!==undefined&&result.conversation_id!==pending.conversationId)
     throw new Error('人工消息回执会话不一致');
    if(!result.message_id)throw new Error('人工消息回执缺少消息身份');
    clearHumanPending(pending);
    if(selectedRef.current===customerId&&scopeRef.current===originalScope){
     pendingHumanRef.current=null;setHumanPending(null);
     setDraft(value=>value===pending!.body.text?'':value);setSendError('');
    }
    setBusinessRefresh(value=>value+1);return;
   }catch(reason){
    // The BFF checks the existing delivery before this CAS rejection. Only a
    // definite first-attempt CAS refusal allows refreshing preconditions.
    if(recoveringOriginal||attempt===1||!(reason instanceof Error)||!reason.message.includes('会话模式或消息已变化'))throw reason;
    const current=await readCurrentMessages(customerId);
    if(scopeRef.current!==originalScope||current.conversation_id!==pending.conversationId||current.reception_mode!=='human')throw reason;
    pending={...pending,body:{...pending.body,expected_control_version:current.control_version,
     expected_last_message_seq:current.last_message_seq}};
    saveHumanPending(pending);pendingHumanRef.current=pending;setHumanPending(pending);
   }
  }
 }
 async function submitHuman(){
  if(!businessMessages||!selected||(!draft.trim()&&!humanPending))return;
  if(businessMessages.reception_mode==='ai'&&!humanPending){
   setTakeover({kind:'send'});return;
  }
  setSending(true);setSendError('');
  try{await sendHuman();}
  catch(reason){setSendError(reason instanceof Error?reason.message:'人工消息发送状态待核实');}
  finally{setSending(false);}
 }

 function useScript(value:string){
  if(!strict)return;
  if(!businessMessages){setSendError('先读取客户会话，再选择话术。');return;}
  if(businessMessages.reception_mode==='ai')setTakeover({kind:'script',text:value});
  else{setDraft(value);setSendError('');}
 }

 async function confirmTakeover(){
  if(!takeover||!businessMessages||!selected)return;
  const epoch=selectionEpoch.current,operationScope=scope;
  setSending(true);setSendError('');
  try{
   const latest=await readCurrentMessages(selected);
   const changed=latest.reception_mode==='human'?latest:await api<{control_version:number}>(
    `/business/customers/${encodeURIComponent(selected)}/reception`,{
     reception_mode:'HUMAN',expected_control_version:latest.control_version,
     reason:takeover.kind==='script'?'销售选择人工快捷话术':takeover.kind==='manual'?'销售主动接管':'销售确认发送人工消息',
    },20000,'PATCH');
   if(selectedRef.current!==selected||scopeRef.current!==operationScope||selectionEpoch.current!==epoch)throw new Error('业务身份或客户已变化，请核对原操作');
   if(currentMessagesRef.current)currentMessagesRef.current.accepted={...latest,reception_mode:'human',control_version:changed.control_version};
   setMessagesState(current=>current?.selection===selected?{
    ...current,value:{...current.value,reception_mode:'human',
     control_version:changed.control_version}}:current);
   setTakeover(null);
   if(takeover.kind==='script')setDraft(takeover.text||'');
   if(takeover.kind==='send')await sendHuman();
   setBusinessRefresh(value=>value+1);
   setDirectoryRefresh(value=>value+1);
  }catch(reason){setSendError(reason instanceof Error?reason.message:'接待切换状态待核实');}
  finally{setSending(false);}
 }

 async function returnToAi(){
  if(!businessMessages||!selected||sending)return;
  const epoch=selectionEpoch.current,operationScope=scope;
  setSending(true);setSendError('');
  try{
   const latest=await readCurrentMessages(selected);
   const changed=latest.reception_mode==='ai'?latest:await api<{control_version:number}>(
    `/business/customers/${encodeURIComponent(selected)}/reception`,{
     reception_mode:'AUTO',expected_control_version:latest.control_version,
     reason:'销售交还 AI 接待',
    },20000,'PATCH');
   if(selectedRef.current!==selected||scopeRef.current!==operationScope||selectionEpoch.current!==epoch)throw new Error('业务身份或客户已变化，请核对原操作');
   if(currentMessagesRef.current)currentMessagesRef.current.accepted={...latest,reception_mode:'ai',control_version:changed.control_version};
   setMessagesState(current=>current?.selection===selected?{
    ...current,value:{...current.value,reception_mode:'ai',
     control_version:changed.control_version}}:current);
   setBusinessRefresh(value=>value+1);
   setDirectoryRefresh(value=>value+1);
  }catch(reason){setSendError(reason instanceof Error?reason.message:'交还 AI 状态待核实');}
  finally{setSending(false);}
 }

 async function analyzeTarget(){
  if(strict||!panel||loading||!sampleQuery.trim())return;
  setAnalyzing(true);setTurnError('');setTurnResult(null);
 try{
   const query=sampleQuery.trim();
   const path=selected==='sample'?'/business/sample/turn/evaluate':
    `/business/customers/${encodeURIComponent(selected)}/turn/evaluate`;
   const result=await api<TurnResult>(path,
    {request_id:`preview-${Date.now()}-${Math.random().toString(36).slice(2,10)}`,query,
     ...(selected==='sample'?{recent_history:recentHistory}:{}),
     ...(selected==='sample'?{}:{expected_target_snapshot_key:panel.analysis_context?.target_snapshot_key})},90000);
   setTurnResult(result);
   if(selected==='sample')setRecentHistory(history=>[...history,{role:'user' as const,content:query}].slice(-6));
   setSampleQuery('');
  }catch(reason){setTurnError(reason instanceof Error?reason.message:'分析失败');}
  finally{setAnalyzing(false);}
 }

 useEffect(()=>{
  const updates=createDirectoryEntryUpdates<CustomerOption>(
   ()=>({rows:customersRef.current,scope:scopeRef.current}),
   id=>api<{identity:BusinessIdentity;customer:CustomerOption}>(`/business/customers/${encodeURIComponent(id)}/directory-entry`),
   row=>setCustomers(rows=>rows.map(current=>current.customer_id===row.customer_id?row:current)),
   reason=>setDirectoryError(reason instanceof Error?reason.message:'客户列表读取失败'),
  );
  updateDirectoryRowRef.current=updates.notify;
  return()=>{updates.dispose();updateDirectoryRowRef.current=null;};
 },[]);

 useEffect(()=>{
  let active=true;
  // Notifications queue one follow-up read instead of cancelling a slow load.
  let running=false;
  let queued=false;
  let retryTimer:ReturnType<typeof setTimeout>|undefined;
  const clearRetry=()=>{if(retryTimer!==undefined){clearTimeout(retryTimer);retryTimer=undefined;}};
  function refreshDirectory(){
  if(!active)return;
  if(running){queued=true;return;}
  clearRetry();running=true;queued=false;directoryRunning.current=true;directoryGeneration.current+=1;
  setDirectoryError('');
  const pages=directoryFirstPageOnly.current&&!directoryFilterRef.current?1:Math.max(1,customerPageRef.current,directoryFilterRef.current?Math.ceil(customerTotalRef.current/50):1);
  directoryFirstPageOnly.current=false;
  readLoadedCustomerPages(page=>api<{customers:CustomerOption[];total?:number;identity?:BusinessIdentity}>(`/business/customers?page=${page}&page_size=50`),pages)
  .then(async result=>{
   const employee=result.identity;
   if(!employee)throw new Error('读取客户归属不一致');
   return {employee,result};
  }).then(({employee,result})=>{if(active){
    clearRetry();
    const nextScope=employeeScope(employee),identityChanged=Boolean(scopeRef.current&&scopeRef.current!==nextScope);
    setIdentity(employee);
    hiddenCustomerIds.current=new Set();
    const list=visibleCustomerPage(result,hiddenCustomerIds.current);
    setCustomers(list.customers);setCustomerTotal(list.total??list.customers.length);setCustomerPage(result.pages);
    if(strict)setSelected(current=>{
     const explicit=requestedChatCustomer(location.hash);
     const remembered=sessionStorage.getItem(`ai-sales-selected-v1:${nextScope}`);
     const desired=explicit!==null?explicit:identityChanged?(remembered||''):(current||remembered||'');
     if(desired){
      if(list.customers.some(row=>row.customer_id===desired))return desired;
      if(list.customers.length<list.total)return desired;
      setDirectoryError('所选客户在当前账号下不可用，请重新选择客户');return '';
     }
     if(explicit!==null)return '';
     const latest=list.customers.reduce<CustomerOption|null>((best,row)=>{
      const sent=Date.parse(row.last_message?.sent_at||'');
      const previous=Date.parse(best?.last_message?.sent_at||'');
      return !best||Number.isFinite(sent)&&(!Number.isFinite(previous)||sent>previous)?row:best;
     },null);
     return latest?.customer_id||'';
    });
   }})
   .catch(reason=>{if(active){
    setDirectoryError(`客户列表读取失败：${reason.message}`);
    clearRetry();retryTimer=setTimeout(()=>{retryTimer=undefined;refreshDirectory();},10000);
   }})
   .finally(()=>{running=false;directoryRunning.current=false;if(active&&queued)refreshDirectory();});
  }
  refreshDirectoryRef.current=refreshDirectory;
  return()=>{active=false;clearRetry();refreshDirectoryRef.current=null;};
 },[strict]);
 useEffect(()=>{refreshDirectoryRef.current?.();},[revision,directoryRefresh,strict]);
 useEffect(()=>{
  if(strict&&scope&&selected&&customers.some(row=>row.customer_id===selected))
   sessionStorage.setItem(`ai-sales-selected-v1:${scope}`,selected);
 },[scope,selected,strict,customers]);
 useEffect(()=>{
  pendingHumanRef.current=null;setHumanPending(null);
  if(!scope||!selected)return;
  try{const pending=readHumanPending(scope,selected);pendingHumanRef.current=pending;setHumanPending(pending);}
  catch(reason){setSendError(reason instanceof Error?reason.message:'原人工消息读取失败');}
 },[scope,selected]);
 useEffect(()=>{
  let active=true,batch=0;
  let acceptedMessages:BusinessMessages|null=null,acceptedAnalysis:AnalysisProgress|null=null;
  setPanelState(null);setMessagesState(null);setAnalysisState(null);
  const cached=strict?readChatCache<BusinessMessages>(scope,selected):null;
  setCachedMessages(cached?{scope,selection:selected,value:cached}:null);
  setOlderMessages(null);setOlderMessagesError('');setLoadingOlderMessages(false);
  setPanelError('');setMessagesError('');setAnalysisError('');
  if(!selected){setLoading(false);return;}
  setLoading(true);
  const messageReader=singleFlight(()=>api<BusinessMessages>(`/business/customers/${encodeURIComponent(selected)}/messages`));
  currentMessagesRef.current={selection:selected,scope,read:messageReader};
  const scheduler=createConversationReads(async()=>{
   const generation=++batch,readStartedAt=Date.now();
   const path=selected==='sample'?'/business/sample':`/business/customers/${encodeURIComponent(selected)}/${strict?'workbench-read':'panel'}`;
   let directoryRow:CustomerOption|undefined;
   const snapshot=strict?api<BusinessSnapshot<BusinessMessages,AnalysisProgress,PreviewPanel>&{customer?:CustomerOption}>(
    `/business/customers/${encodeURIComponent(selected)}/snapshot?include_panel=true`).then(value=>{
     if(!value.identity||employeeScope(value.identity)!==scope)throw new Error('读取客户归属不一致');
     if(!value.panel||!value.messages||!value.analysis)throw new Error('读取客户归属不一致');
     directoryRow=value.customer;return value;
    }):null;
   const [panelRead,messagesRead,statusRead]=await Promise.allSettled([
    snapshot?snapshot.then(value=>value.panel!):api<PreviewPanel>(path),
    snapshot?snapshot.then(value=>value.messages):Promise.resolve(null),
    snapshot?snapshot.then(value=>value.analysis):Promise.resolve(null),
   ]);
   if(!active||selectedRef.current!==selected)return;
   const nextPanel=panelRead.status==='fulfilled'?panelRead.value:null;
   const nextMessages=messagesRead.status==='fulfilled'?messagesRead.value:null;
   const nextAnalysis=statusRead.status==='fulfilled'?statusRead.value:null;
   const failure=(read:PromiseSettledResult<unknown>)=>read.status==='rejected'?(read.reason instanceof Error?read.reason.message:'读取失败'):'';
   let invalid='';
   if(nextPanel&&selected!=='sample'&&nextPanel.customer.customer_id!==selected||
     nextMessages?.customer_id!==undefined&&nextMessages.customer_id!==selected||
     nextAnalysis?.customer_id!==undefined&&nextAnalysis.customer_id!==selected)invalid='读取客户归属不一致';
   if(nextMessages&&nextAnalysis&&nextMessages.conversation_id!==nextAnalysis.conversation_id)invalid='读取会话归属不一致';
   acceptedMessages=currentMessagesRef.current?.accepted||acceptedMessages;
   if(nextMessages&&acceptedMessages&&(nextMessages.conversation_id!==acceptedMessages.conversation_id||
     nextMessages.last_message_seq<acceptedMessages.last_message_seq||nextMessages.control_version<acceptedMessages.control_version))invalid='会话身份或消息版本发生回退，请核对';
   if(nextAnalysis&&acceptedAnalysis&&((nextAnalysis.analysis_revision??0)<(acceptedAnalysis.analysis_revision??0)||
     (nextAnalysis.analyzed_through_seq??0)<(acceptedAnalysis.analyzed_through_seq??0)))invalid='分析版本发生回退，请核对';
   if(nextAnalysis&&replyRevisionRegressed(nextAnalysis,acceptedAnalysis))return;
   if(nextAnalysis?.profile_id&&nextPanel?.profile?.profile_id&&nextAnalysis.profile_id!==nextPanel.profile.profile_id)invalid='读取画像归属不一致';
   if(invalid){setAnalysisError(invalid);setLoading(false);return;}
   if(directoryRow&&directoryRow.customer_id===selected)setCustomers(rows=>rows.map(row=>row.customer_id===selected?directoryRow!:row));
   setPanelError(failure(panelRead));setMessagesError(failure(messagesRead));setAnalysisError(failure(statusRead));
   if(nextPanel)setPanelState({selection:selected,revision:generation,businessRefresh:generation,value:nextPanel});
   if(nextMessages){saveChatCache(scope,selected,nextMessages);setCachedMessages({scope,selection:selected,value:nextMessages});acceptedMessages=nextMessages;if(currentMessagesRef.current)currentMessagesRef.current.accepted=nextMessages;setMessagesState({selection:selected,revision:generation,businessRefresh:generation,value:nextMessages});
    if(directoryRow?.customer_id===selected)acceptUnreadSnapshot(directoryRow);
    setOlderMessages(current=>current?.selection===selected&&current.conversationId===nextMessages.conversation_id?current:null);}
   if(nextAnalysis){acceptedAnalysis=nextAnalysis;setAnalysisState({scope,selection:selected,revision:generation,businessRefresh:generation,readStartedAt,value:nextAnalysis});}
   setLoading(false);
  },()=>conversationIsBusy(acceptedAnalysis));
  refreshReadsRef.current=()=>{void scheduler.request().catch(()=>{});};
  notifyReadsRef.current=()=>scheduler.notify();
  return()=>{active=false;scheduler.dispose();refreshReadsRef.current=null;notifyReadsRef.current=null;currentMessagesRef.current=null;};
 },[selected,strict,scope]);
 useEffect(()=>{refreshReadsRef.current?.();},[selected,strict,scope,revision,businessRefresh]);
 useEffect(()=>{
  if(!strict)return;
 return subscribeActivity((customerId,kind)=>{
   if(!customerId){
    if(!document.hidden)setDirectoryRefresh(value=>value+1);
    notifyReadsRef.current?.();return;
   }
   if(kind==='created'||kind==='customer_created'){directoryFirstPageOnly.current=true;setDirectoryRefresh(value=>value+1);return;}
   if(customerId===selectedRef.current){
    if(affectsConversation(kind)){notifyReadsRef.current?.();if(kind!=='emotion_classification')setWorkflowProgress('');}
   }else if(affectsDirectoryRow(kind))updateDirectoryRowRef.current?.(customerId);
  },progress=>{
   if(progress.customer_id!==selectedRef.current)return;
   if(['workflow_started','workflow_finished','workflow_failed','node_started','node_finished'].includes(progress.event))
    setOperationEvents(rows=>[...rows,{customer_id:progress.customer_id,event:progress.event,
     request_id:progress.request_id,node_title:progress.node_title,status:progress.status,
     receivedAt:new Date().toISOString()}].slice(-200));
   if(progress.event==='workflow_finished'){setWorkflowProgress('');return;}
   if(progress.event==='node_started'&&progress.node_title)
    setWorkflowProgress(`正在处理：${progress.node_title}`);
   else if(progress.event==='workflow_started'){
    setWorkflowProgress('正在分析客户消息');
   }
  },{reconcileOnInitialConnection:false,reconcileOnVisibility:false,fallbackIntervalMs:false});
 },[strict]);


 // Search/filter requests complete the directory only when the user needs it.
 useEffect(()=>{
  if(!directoryFilterActive||customers.length>=customerTotal)return;
  const timer=window.setTimeout(()=>refreshDirectoryRef.current?.(),250);
  return()=>window.clearTimeout(timer);
 },[customerSearch,stageFilter,addedDays,receptionFilter,customerTotal]);

 async function loadMoreCustomers(){
  if(loadingMoreRef.current||directoryRunning.current||customerPage<1||customers.length>=customerTotal)return;
  const generation=directoryGeneration.current;
  loadingMoreRef.current=true;setLoadingMore(true);
  try{
   const nextPage=customerPage+1;
   const result=await api<{customers:CustomerOption[];total?:number}>(`/business/customers?page=${nextPage}&page_size=50`);
   if(generation!==directoryGeneration.current)return;
   const list=visibleCustomerPage(result,hiddenCustomerIds.current,customerTotal+hiddenCustomerIds.current.size);
   setCustomers(rows=>[...rows,...list.customers.filter(item=>!rows.some(row=>row.customer_id===item.customer_id))]);
   setCustomerTotal(list.total??customerTotal);
   setCustomerPage(nextPage);
  }catch(reason){setDirectoryError(`更多客户读取失败：${reason instanceof Error?reason.message:'未知错误'}`);}
  finally{loadingMoreRef.current=false;setLoadingMore(false);}
 }

 const panelFresh=panelState?.selection===selected;
 const messagesFresh=messagesState?.selection===selected&&messagesState.revision===panelState?.revision;
 const analysisFresh=analysisState?.selection===selected&&analysisState.revision===panelState?.revision;
 const target=panel?.target;
 const dynamics=panel?.dynamics;
 const sources=panel?.sources||{};
 const orders=panel?.orders||[];
 const ordersSource=sources.orders|| (selected==='sample'?'local_fixture':Array.isArray(panel?.orders)?'business_api':'unavailable');
 const usageIsMock=selected!=='sample'&&sources.product_usage==='local_fixture';
 const dynamicsIsMock=selected!=='sample'&&sources.dynamics==='local_fixture';
 const customerAnalysis=customerAnalysisState(businessMessages?[...businessMessages.items,...businessMessages.local_visible]:[],
  analysisProgress?.analyzed_through_seq??0,businessMessages?.latest_customer_message);
 const upstreamDataOnly=analysisProgress?.execution_owner==='upstream';
 const businessDataOnly=upstreamDataOnly||analysisProgress?.analysis_owner==='upstream';
 const analysisBehind=Boolean(!businessDataOnly&&analysisProgress&&businessMessages&&customerAnalysis.behind);
 const localSyncConflict=Boolean(businessMessages?.local_visible.some(
  message=>message.source_kind!=='generated_reply_preview'&&message.sync_status==='conflict'));
 const localSyncPending=Boolean(businessMessages?.local_visible.some(
  message=>message.source_kind!=='generated_reply_preview'&&(message.sync_status==='pending'||message.sync_status==='syncing')));
 const processingIssue=analysisProgress?.processing_issue||
  (localSyncConflict?'visible_message_sync_conflict':
   localSyncPending?'visible_message_sync_pending':null);
 const pendingScoreMessage=processingIssue==='missing_initialization'||processingIssue==='migration_required'?
  pendingScoreNotice(processingIssue):'';
 const progressVerified=Boolean(panelFresh&&messagesFresh&&analysisFresh&&analysisProgress&&businessMessages&&
  !analysisError&&!messagesError);
 const baselineMismatch=Boolean(strict&&analysisProgress&&!analysisProgress.pending&&
  typeof dynamics?.analysis_revision==='number'&&dynamics.analysis_revision>0&&
  dynamics.analysis_revision!==analysisProgress.analysis_revision);
 const displayMessages=businessMessages??(cachedMessages?.scope===scope&&cachedMessages.selection===selected?cachedMessages.value:null);
 const initialWelcome=welcomeMessage(displayMessages?.frontend_welcome);
 const visibleMessages:BusinessMessage[]=visibleConversationMessages(displayMessages?[
  ...initialWelcome,
  ...displayMessages.local_visible.filter(message=>message.source_kind==='local_agent_opening'),
  ...[...(currentOlder?.items||[]),...displayMessages.items,...displayMessages.local_visible]
   .filter(message=>typeof message.seq==='number'&&message.source_kind!=='local_agent_opening')
   .filter((message,index,rows)=>rows.findIndex(item=>item.message_id===message.message_id)===index)
   .sort((left,right)=>(left.seq as number)-(right.seq as number)),
  ...displayMessages.local_visible.filter(message=>message.seq===null&&message.source_kind!=='local_agent_opening')
 ].filter((message,index,rows)=>rows.findIndex(item=>item.message_id===message.message_id)===index):initialWelcome);
 const aiReception=businessMessages?.reception_mode==='ai';
 const customerMessages=visibleMessages.filter(message=>message.role==='customer');
 const latestCustomerSeq=customerMessages.reduce<number|null>((latest,message)=>
  typeof message.seq==='number'?Math.max(latest??message.seq,message.seq):latest,null);
 const replyScope=businessMessages?{customerId:selected,conversationId:businessMessages.conversation_id,
  latestCustomerSeq:latestCustomerSeq??0,controlVersion:businessMessages.control_version,
  lastMessageSeq:businessMessages.last_message_seq}:undefined;
 const reconciling=Boolean(progressVerified&&activeResultReconciliation(analysisProgress,replyScope));
 const replyState=businessReplyState(visibleMessages.at(-1)?.role,
  analysisProgress?{...analysisProgress,processing_issue:processingIssue}:null,Boolean(analysisError||messagesError),
  replyScope);
 useDiagnosticMessage(replyState.notice,'workbench-reply');
 const generatedReply=messagesFresh&&analysisFresh&&!messagesError&&!analysisError?currentGeneratedReply(analysisProgress,replyScope):null;
 const replyExecution=isReplyExecution(analysisProgress);
 const messageHistory=useLazyMessageHistory(visibleMessages,JSON.stringify([scope,selected,businessMessages?.conversation_id]),{
  hasMore:currentOlder?.hasMore??businessMessages?.has_more??false,loading:loadingOlderMessages,
  loadOlder:loadOlderMessages,
 },messageListRef);
 const reviewRequired=!replyExecution&&progressVerified&&analysisProgress?.conversation_id===businessMessages?.conversation_id&&Boolean((!reconciling&&analysisProgress?.target_chatflow?.status==='needs_review')||
  analysisProgress?.pending?.resolution==='needs_review'||(!reconciling&&analysisProgress?.reply?.phase==='review')||
  analysisProgress?.reply?.score_submission==='review');
 const analysisPaused=reviewRequired||!reconciling&&processingIssue==='analysis_failed'&&!replyState.waiting;
 const salesThinking=Boolean(!generatedReply&&!analysisPaused&&!reviewRequired&&(workflowProgress||replyState.waiting));
 const pendingAnalysisLabel=businessDataOnly?'待更新':panel?.source_kind==='local_harness'?'—':reconciling?'核对中':reviewRequired?'待核对':analysisPaused?'待恢复分析':'正在思考中…';
 const emptyCustomerAnalysis=progressVerified&&!customerAnalysis.hasCustomerTurn&&
  !analysisProgress?.pending&&!analysisProgress?.reply?.active&&!processingIssue&&
  (analysisProgress?.analysis_revision??0)===0&&dynamics?.analysis_status==='NOT_ANALYZED';
 const latestCustomerMessage=customerMessages.find(message=>message.seq===latestCustomerSeq);
 const trustedCustomer=businessMessages?.latest_customer_message;
 const emotionScope={reference:businessMessages?.emotion_reference,customerId:selected,profileId:panel?.profile?.profile_id,profileVersion:panel?.profile?.version_no,
  conversationId:businessMessages?.conversation_id||'',latestCustomerSeq,
  latestCustomerKey:trustedCustomer?.through_message_seq===latestCustomerSeq?trustedCustomer.through_message_key:
   latestCustomerMessage?.message_key??null,
  hasUnsequencedCustomerMessage:Boolean(messagesError)||customerMessages.some(message=>message.seq===null)};
 const purchaseIntentScope=trustedCustomer&&trustedCustomer.through_message_seq>=(latestCustomerSeq??0)?
  {...emotionScope,latestCustomerSeq:trustedCustomer.through_message_seq,latestCustomerKey:trustedCustomer.through_message_key}:emotionScope;
 const runtimeProgress=currentRuntimeProgress(previewEnvelope,{scope:scope||'',customerId:selected,conversationId:businessMessages?.conversation_id,
  profileId:panel?.profile?.profile_id,controlVersion:businessMessages?.control_version,
  businessControlVersion:businessMessages?.business_control_version??businessMessages?.control_version,
  inputRevision:analysisProgress?.reply?.input_revision,requestId:analysisProgress?.reply?.request_id,
  messageSeq:purchaseIntentScope.latestCustomerSeq,messageKey:purchaseIntentScope.latestCustomerKey,hasUnsequencedMessage:emotionScope.hasUnsequencedCustomerMessage});
 const previewMessage=runtimeProgress?.binding.through_message_key?
  {key:runtimeProgress.binding.through_message_key,seq:runtimeProgress.binding.through_message_seq}:
  {key:purchaseIntentScope.latestCustomerKey,seq:purchaseIntentScope.latestCustomerSeq};
 const workSummaryScope={
  verified:progressVerified&&!panelError&&analysisState?.scope===scope,customerId:selected,conversationId:businessMessages?.conversation_id,profileId:panel?.profile?.profile_id,
  messageKey:previewMessage.key,messageSeq:previewMessage.seq,
  controlVersion:businessMessages?.control_version,businessControlVersion:businessMessages?.business_control_version??businessMessages?.control_version,
  targetId:panel?.target?.repurchase_target_id,requestId:analysisProgress?.reply?.request_id,analysisRevision:analysisProgress?.analysis_revision,
  inputRevision:analysisProgress?.reply?.input_revision,
  hasUnsequencedMessage:emotionScope.hasUnsequencedCustomerMessage,
 };
 const workSummary=runtimeProgress?currentWorkSummary(runtimeProgress.working_summary,{...workSummaryScope,
  requestId:runtimeProgress.binding.request_id,inputRevision:runtimeProgress.input_revision,analysisRevision:runtimeProgress.working_summary?.binding.analysis_revision}):
  currentWorkSummary(analysisProgress?.working_summary,workSummaryScope);
 const evidenceMessage=(evidence:WorkSummaryEvidence)=>messageHistory.rows.find(row=>row.role==='customer'&&
  (evidence.message_key?row.message_key===evidence.message_key:Boolean(evidence.quote&&row.content?.includes(evidence.quote))));
 function locateWorkEvidence(evidence:WorkSummaryEvidence){
  const message=evidenceMessage(evidence);if(!message)return;
  const node=messageListRef.current?.querySelector(`[data-message-id="${CSS.escape(message.message_id)}"]`);
  if(node instanceof HTMLElement){node.scrollIntoView({block:'center',behavior:'smooth'});node.tabIndex=-1;node.focus({preventScroll:true});}
 }
 const fastAnalysis=currentAnalysisPreview(previewEnvelope,{scope:scope||'',customerId:selected,profileId:panel?.profile?.profile_id,profileVersion:panel?.profile?.version_no,
  conversationId:businessMessages?.conversation_id,targetId:panel?.target?.repurchase_target_id,
  target:panel?.target,targetKey:panel?.analysis_context?.target_snapshot_key,messageKey:previewMessage.key||undefined,
  messageSeq:previewMessage.seq??undefined,controlVersion:businessMessages?.business_control_version??businessMessages?.control_version,localControlVersion:businessMessages?.control_version,revision:analysisProgress?.analysis_revision});
 useEffect(()=>{
  if(!fastAnalysis||typeof performance.mark!=='function')return;
  const value=fastAnalysis;
  const frame=requestAnimationFrame(()=>performance.mark(`sales-panel-preview:${value.binding.request_id}:${value.persistence_status}:${value.preview_revision??0}`,{
   detail:{request_id:value.binding.request_id,ready_at:value.ready_at,updated_at:value.updated_at,preview_revision:value.preview_revision,displayed_at:new Date().toISOString(),
    ready_to_display_ms:Date.now()-Date.parse(value.ready_at),updated_to_display_ms:Date.now()-Date.parse(value.updated_at||value.ready_at),persistence_status:value.persistence_status},
  }));
  return()=>cancelAnimationFrame(frame);
 },[fastAnalysis?.binding.request_id,fastAnalysis?.persistence_status,fastAnalysis?.preview_revision]);
 const savedAnalysisPersistenceReady=analysisProgress?.full_analysis?.persistence_status==null||
  analysisProgress.full_analysis.persistence_status==='saved';
 const savedAnalysisBindingReady=!dynamics?.customer_analysis_binding||currentCustomerAnalysisBinding(
  dynamics,analysisProgress,purchaseIntentScope,progressVerified&&!panelError&&!baselineMismatch,sources.dynamics);
 const projectedCurrentAnalysis=dynamics?.analysis_status==='STALE'&&currentCustomerAnalysisBinding(dynamics,analysisProgress,purchaseIntentScope,
  progressVerified&&!panelError&&!baselineMismatch,sources.dynamics);
 const projectedCurrentConcern=savedAnalysisPersistenceReady&&dynamics?.analysis_status==='STALE'&&currentCustomerAnalysisBinding(
  {...dynamics,customer_analysis_binding:Object.prototype.hasOwnProperty.call(dynamics,'customer_concern_binding')?
   dynamics.customer_concern_binding:panel?.customer_concern_binding},
  analysisProgress,purchaseIntentScope,progressVerified&&!panelError&&!baselineMismatch,sources.dynamics);
 const dynamicsReady=(dynamics?.analysis_status==='READY'||projectedCurrentAnalysis||emptyCustomerAnalysis)&&!baselineMismatch&&
  !(strict&&(!progressVerified||analysisBehind||analysisProgress?.pending||processingIssue||reviewRequired||reconciling));
 const savedAnalysisDisplayReady=Boolean(progressVerified&&!panelError&&sources.dynamics==='business_api'&&
  savedAnalysisPersistenceReady&&savedAnalysisBindingReady&&
  panel?.customer.customer_id===selected&&panel.profile?.profile_id&&dynamics?.profile_id===panel.profile.profile_id&&
  dynamics.sync_context?.profile_id===panel.profile.profile_id&&dynamics.sync_context.conversation_id===businessMessages?.conversation_id&&
  analysisProgress?.customer_id===selected&&analysisProgress.profile_id===panel.profile.profile_id&&
  analysisProgress.conversation_id===businessMessages?.conversation_id&&
  ['READY','STALE'].includes(dynamics.analysis_status)&&Number.isInteger(dynamics.analysis_revision)&&(dynamics.analysis_revision??0)>0&&
  dynamics.analysis_revision===analysisProgress.analysis_revision&&
  dynamics.sync_context.analysis_revision===dynamics.analysis_revision);
 const reportScopeKey=`${selected}:${businessMessages?.conversation_id||''}`;
 const candidateReport=analysisFresh&&messagesFresh&&panelFresh&&!analysisError&&!messagesError&&
  !(analysisProgress?.target_chatflow?.status==='superseded'&&
   analysisProgress.target_chatflow.request_id===analysisProgress.chatflow_insight?.report?.request_id)&&
  analysisProgress?.conversation_id===businessMessages?.conversation_id&&!customerMessages.some(message=>message.seq===null)?
  verifiedPreviewReport(analysisProgress?.chatflow_insight?.report,{
   customerId:selected,conversationId:businessMessages?.conversation_id||'',latestCustomerSeq:latestCustomerSeq??0,
   profileId:panel?.profile?.profile_id,profileVersion:panel?.profile?.version_no,
   expectedRequestId:analysisProgress?.reply?.active?analysisProgress.reply.request_id:null,
   previous:acceptedCandidateReports.current.get(reportScopeKey),
  }):null;
 useEffect(()=>{
  if(candidateReport)acceptedCandidateReports.current.set(reportScopeKey,{requestId:candidateReport.request_id,
   revision:candidateReport.analysis_revision,throughSeq:candidateReport.through_seq});
 },[candidateReport?.request_id,candidateReport?.analysis_revision,candidateReport?.through_seq,reportScopeKey]);
 // Display the persisted business API projection after coherent panel/status reads.
 const emotionClassification=analysisFresh&&messagesFresh&&panelFresh&&!analysisError&&!messagesError?
  (analysisProgress?.emotion_classification??panel?.emotion_classification??null):null;
 const resolvedEmotion=resolveCurrentEmotion(emotionClassification,emotionScope);
 const emotion=resolvedEmotion.label==='—'?{label:'平静',tone:'calm' as const}:resolvedEmotion;
 const purchaseIntentScore=fastAnalysis?fastAnalysis.analysis.purchase_intent_score??null:currentPurchaseIntentScore(dynamics,analysisProgress,purchaseIntentScope,
  progressVerified&&!panelError&&!baselineMismatch,sources.dynamics);
 const analysisProcessing=reconciling?'正在核对原工作流结果':reviewRequired?'工作流结果待核对，自动分析已暂停':
  analysisProgress?.pending?'分析提交中':
  pendingScoreMessage?pendingScoreMessage:
  processingIssue==='analysis_failed'?replyState.notice||'AI 回复处理失败，请核对后恢复分析':
  processingIssue==='visible_message_sync_pending'?'已发送消息正在同步业务会话':
  processingIssue==='visible_message_sync_conflict'?'已发送消息同步失败，需人工核对':
  processingIssue==='visible_message_order_conflict'?'业务会话消息顺序待核对':
  !progressVerified?'业务会话或分析进度待核实':baselineMismatch?
   (analysisProgress?.analysis_revision===null?
    '业务已有分析，工作台缺少规则基线；新消息需迁移后分析':
    '业务分析修订与本地规则基线不一致，需核对'):
  analysisBehind?'有新消息待分析':
  analysisProgress?.analysis_revision!==null&&analysisProgress?.analysis_revision!==undefined?
   `已确认分析修订 ${analysisProgress.analysis_revision}`:
   dynamics?.analysis_status==='READY'?'业务已有分析，工作台尚无本地提交记录':'暂无已确认分析';
 const committedAnalysisReady=currentCustomerAnalysisBinding(dynamics,analysisProgress,purchaseIntentScope,
  progressVerified&&!panelError&&!baselineMismatch&&!processingIssue&&!reviewRequired&&!reconciling,sources.dynamics);
 const recommendationReady=committedAnalysisReady&&savedAnalysisPersistenceReady&&Object.prototype.hasOwnProperty.call(dynamics??{},'recommended_script');
 const savedRecommendedScript=recommendationReady?dynamics?.recommended_script?.trim()||null:null;
 const purchaseResultReady=fastAnalysis?Object.prototype.hasOwnProperty.call(fastAnalysis.analysis,'purchase_intent_score'):
  strict?savedAnalysisDisplayReady&&Object.prototype.hasOwnProperty.call(dynamics??{},'purchase_intent_score'):
  savedAnalysisPersistenceReady&&(purchaseIntentScore!==null||committedAnalysisReady&&Object.prototype.hasOwnProperty.call(dynamics??{},'purchase_intent_score'));
 const verifiedSalesScore=confirmedTargetScore(dynamics,panel?.profile?.profile_id,analysisProgress?.analysis_revision,progressVerified);
 const committedSalesScore=verifiedSalesScore&&businessDataOnly&&dynamics?.analysis_status==='STALE'&&!projectedCurrentAnalysis?{...verifiedSalesScore,historical:true}:verifiedSalesScore;
 const concernScope=JSON.stringify([scope,selected,panel?.profile?.profile_id,
  businessMessages?.conversation_id,target?.repurchase_target_id,target?.version_no]);
 const liveSalesValue=useMemo(()=>{
  const currentPanel=fastAnalysis&&panel?{...panel,dynamics:{...panel.dynamics!,...fastAnalysis.analysis,
   current_round_score:panel.dynamics?.current_round_score}}:panel;
  const currentDynamicsReady=Boolean(fastAnalysis)||dynamicsReady||Boolean(committedSalesScore);
  const fromPreview=(key:string)=>Boolean(fastAnalysis&&Object.prototype.hasOwnProperty.call(fastAnalysis.analysis,key.split('.')[0]));
  const savedDisplayReady=savedAnalysisDisplayReady||!strict&&dynamicsReady&&!emptyCustomerAnalysis;
  const fieldReady=(key:string)=>fromPreview(key)||savedDisplayReady&&Object.prototype.hasOwnProperty.call(dynamics??{},key);
  const concernValue=currentPanel?.dynamics?.concern?.description;
  const fieldPath=(key:string)=>fromPreview(key)?`analysis-preview.analysis.${key}`:`panel.dynamics.${key}`;
  const purchaseValue=fieldReady('purchase_intent_score')?currentPanel?.dynamics?.purchase_intent_score:purchaseIntentScore;
  const displayPurchaseScore=typeof purchaseValue==='number'&&Number.isFinite(purchaseValue)&&purchaseValue>=0&&purchaseValue<=100?purchaseValue:null;
  const purchaseReady=purchaseResultReady||fieldReady('purchase_intent_score');
  const recommendationValue=generatedReply?.text??(replyExecution?null:fieldReady('recommended_script')?currentPanel?.dynamics?.recommended_script?.trim()||null:savedRecommendedScript);
  return {
  panel:currentPanel,analysisProgress,emotion,emotionClassification,emotionScope,
  dynamicsReady:currentDynamicsReady,
  concern:{scope:concernScope,ready:fieldReady('concern')||!fastAnalysis&&projectedCurrentConcern,
   text:analysisDisplayText(concernValue),value:concernValue,path:fieldPath('concern.description')},
  intent:{ready:fieldReady('intent'),text:intentText(currentPanel?.dynamics?.intent),value:currentPanel?.dynamics?.intent,path:fieldPath('intent')},
  action:{ready:fieldReady('ai_action_suggestion'),text:analysisDisplayText(currentPanel?.dynamics?.ai_action_suggestion),
   value:currentPanel?.dynamics?.ai_action_suggestion,path:fieldPath('ai_action_suggestion')},
  purchase:{ready:purchaseReady,text:analysisDisplayText(purchaseIntentDisplay(displayPurchaseScore),purchaseReady?'未评分':ANALYSIS_FALLBACK_TEXT),value:displayPurchaseScore,
   path:fieldPath('purchase_intent_score'),hint:currentDynamicsReady?currentPanel?.metric_reasons?.purchase_intent_score||'缺少已确认的购买相关证据':'等待本轮分析'},
  emotionReady:matchesEmotionScope(emotionClassification,emotionScope)&&emotionClassification?.task_status==='completed',
  recommendation:{ready:Boolean(generatedReply)||!replyExecution&&(recommendationReady||fieldReady('recommended_script')),path:generatedReply?'analysis.generated_reply.text':'panel.dynamics.recommended_script',text:analysisDisplayText(recommendationValue?salesMessageDisplay(recommendationValue):null),value:recommendationValue},
  confirmedScore:committedSalesScore,
  stageAwaitingConfirmation:!progressVerified||Boolean(analysisProgress?.pending)||baselineMismatch||Boolean(pendingScoreMessage),
  pendingScoreMessage,processingIssue,
 };},[panel,fastAnalysis,analysisProgress,emotion.label,emotionClassification,emotionScope.customerId,emotionScope.profileId,
  emotionScope.reference,emotionScope.conversationId,emotionScope.latestCustomerSeq,emotionScope.latestCustomerKey,emotionScope.hasUnsequencedCustomerMessage,
  dynamicsReady,savedAnalysisDisplayReady,emptyCustomerAnalysis,projectedCurrentConcern,concernScope,progressVerified,baselineMismatch,pendingScoreMessage,processingIssue,recommendationReady,savedRecommendedScript,purchaseIntentScore,purchaseResultReady,generatedReply,replyExecution]);
 const salesSnapshot=useSalesPanelSnapshot(concernScope,
  liveSalesValue,Boolean(panel),Boolean(strict&&panelFresh&&messagesFresh&&analysisFresh&&!panelError),analysisProgress?.analysis_revision??null);
 useWorkbenchNotices({
  scope:null,
  messages:businessMessages?[...businessMessages.items,...businessMessages.local_visible]:null,
  panelContent:panel?{customer:panel.customer,
   profile:{initial_stage:panel.profile?.initial_stage,current_stage:panel.profile?.current_stage},
   target:panel.target,orders:panel.orders,product_usage:panel.product_usage,
   customer_usage_max:panel.customer_usage_max,dynamics:panel.dynamics}:null,
  panelReady:panelFresh&&messagesFresh&&analysisFresh&&progressVerified&&!analysisBehind&&
   !analysisProgress?.pending&&!processingIssue&&!reviewRequired&&!reconciling&&!baselineMismatch&&
   !panelError&&!messagesError&&!analysisError,
 });
 if(strict){
  const {panel,analysisProgress:salesAnalysisProgress,emotion,emotionClassification,emotionScope,
   dynamicsReady,concern,intent,action,purchase,emotionReady,recommendation:cachedRecommendation,confirmedScore,stageAwaitingConfirmation,pendingScoreMessage,processingIssue}=salesSnapshot.value;
  const recommendation=replyExecution?liveSalesValue.recommendation:cachedRecommendation;
  const recommendationScope=replyExecution?JSON.stringify([concernScope,latestCustomerSeq,businessMessages?.control_version,
   analysisProgress?.reply?.input_revision,analysisProgress?.reply?.request_id]):salesSnapshot.scope;
  const displayedScore=previewTargetScore(fastAnalysis)??confirmedScore;
  // Cached/list state keeps the reception display stable; actions still require live messages.
  const receptionMode=displayMessages?.reception_mode??customers.find(row=>row.customer_id===selected)?.reception_mode;
  const humanReception=receptionMode==='human';
  const receptionTitle=humanReception?'AI销售推荐回复':receptionMode==='ai'?'AI销售自动接待中':ANALYSIS_FALLBACK_TEXT;
  const customer=panel?.customer,dynamics=panel?.dynamics,target=panel?.target;
  const diseaseDetails=customerDiseaseLabels(customer);
  const displayDiseases=diseaseDetails.map(row=>row.name);
  const purchaseMetricClass=`metric metric-action metric-${purchase.value!=null?metricTier(purchase.value)||'low':'empty'}`;
  const orders=panel?.orders||[];
  const windowStates=dynamicsReady?(dynamics?.customer_states||[])
   .map(row=>row.state.trim()).filter(state=>state&&!['待了解','购买窗口待了解'].includes(state)):[];
  const currentStage=displayedScore?.stageIndex??(stageAwaitingConfirmation?-1:stageIndex(panel?.profile?.current_stage));
  const currentStageSource=displayedScore?.preview?'analysis-preview.stage_assessment.current_stage':displayedScore?'panel.dynamics.current_stage':'panel.profile.current_stage';
  const currentStageValue=displayedScore?`LV${displayedScore.stageIndex+1}`:panel?.profile?.current_stage;
  const initialStageValue=displayedScore?.preview?.initialStage??panel?.profile?.initial_stage;
  const initialStageSource=displayedScore?.preview?.initialStage?'analysis-preview.stage_assessment.initial_stage':'panel.profile.initial_stage';
  const initialStage=stageIndex(initialStageValue);
  const progress=displayedScore?.score??null;
  const scoreStatus=panelError||analysisError||messagesError?'积分读取失败，待核实':
   displayedScore?.preview?.persistence==='failed'?'积分已计算，保存失败':
   displayedScore?.preview?.persistence==='pending'?'积分已计算，待保存':
   displayedScore?(displayedScore.historical?'本轮未更新':'已更新'):
   analysisProgress?.pending||analysisBehind||processingIssue||reviewRequired||reconciling||!progressVerified||baselineMismatch?analysisProcessing:
   dynamics?.current_round_score==null?'暂无已确认积分':'积分与阶段待核实';
  const orderUsage=targetOrderUsage(target,panel?.orders);
  // Mask the first read for a selection; background polling keeps existing content visible.
  const detailLoading=Boolean(selected&&(loading||!panel&&!panelError||
   !businessMessages&&!messagesError||!analysisProgress&&!analysisError));
  const detailMaskActive=!selected||(detailLoading&&!displayMessages);
  return <>
   <div className={`business-preview workbench business-live-workbench${detailMaskActive?' has-detail-mask':''}`}>
    <aside className="panel conversations" aria-label="客户会话列表">
     <div className="panel-heading">
      <Typography.Title level={5} style={{margin:0}}><button type="button" className="operation-log-entry"
       aria-label="客户会话：查看系统操作日志" onClick={()=>setLogsOpen(true)}>客户会话</button></Typography.Title>
      <CreateCustomerEntry createOpen={createOpen} onCreate={()=>setCreateOpen(true)}/>
     </div>
     <div className="list-controls">
      <Input prefix={<SearchOutlined/>} aria-label="搜索微信名" placeholder="搜索微信名"
       allowClear value={customerSearch} onChange={event=>setCustomerSearch(event.target.value)}/>
      <Flex gap={8} className="filter-row">
       <Select aria-label="客户阶段" value={stageFilter} onChange={setStageFilter}
        options={[{value:'all',label:'全部阶段'},...businessStages.map((name,index)=>({value:`LV${index+1}`,label:name}))]}/>
       <Select aria-label="添加时间" value={addedDays} onChange={setAddedDays}
        options={[{value:'all',label:'添加时间'},{value:'1',label:'最近 24 小时'},
         {value:'7',label:'最近 7 天'},{value:'30',label:'最近 30 天'}]}/>
      </Flex>
      <div className="reception-nav-row"><Menu className="reception-nav" mode="horizontal"
       aria-label="接待状态筛选" selectedKeys={[receptionFilter]}
       onClick={({key})=>setReceptionFilter(key)}
       items={[{key:'all',label:`全部 ${customerTotal}`},{key:'ai',label:'AI 接待'},
        {key:'human',label:'人工接待'}]}/></div>
     </div>
     <div className="customer-list" ref={customerRows.listRef} onScroll={customerRows.onScroll}>
      {customerRows.rows.map(row=><button type="button" key={row.customer_id}
       className={`customer-row${selected===row.customer_id?' selected':''}`}
       aria-label={`查看${row.display_name}的会话`} aria-pressed={selected===row.customer_id}
       disabled={analyzing||sending||recovering} onClick={()=>selectCustomer(row.customer_id)}>
       <Badge count={unreadCount(row)} size="small" offset={[-2,5]}>
        <CustomerAvatar size={40} src={row.avatar_url}/>
       </Badge>
       <span className="customer-copy">
        <span className="customer-row-top"><Typography.Text strong className="customer-name"><FieldOrigin path="customers[].display_name" value={row.display_name}>{row.display_name}</FieldOrigin></Typography.Text>
         <Typography.Text type="secondary" className="customer-time"><FieldOrigin path="customers[].last_message.sent_at" value={row.last_message?.sent_at}>{row.last_message?.sent_at?displayDateTime(row.last_message.sent_at).split(' ')[1]?.slice(0,5):''}</FieldOrigin></Typography.Text></span>
        <span className="customer-row-bottom">
         {stageIndex(row.current_stage)>=0&&<Tag className="customer-stage"
          style={{background:stageTrackColors[stageIndex(row.current_stage)],color:stageTrackLabels[stageIndex(row.current_stage)],border:0}}>
          <FieldOrigin path="customers[].current_stage" value={row.current_stage}>{businessStageName(row.current_stage)}</FieldOrigin></Tag>}
         <Typography.Text type="secondary" ellipsis className="customer-preview"
          ><FieldOrigin path="customers[].last_message.preview" value={row.last_message?.preview}>{row.last_message?.preview||'等待开始会话'}</FieldOrigin></Typography.Text>
         {row.reception_mode==='human'&&<span className="reception-badge" role="img" aria-label="人工接待">
          <img className="sketch-icon" src={asset('sales-panel/icon-reception-ai.svg')} alt=""/></span>}
        </span>
       </span>
      </button>)}
      {!listedCustomers.length&&<Empty image={Empty.PRESENTED_IMAGE_SIMPLE}
       description={customers.length?'没有符合筛选条件的客户':'暂无客户会话'}>
       {customers.length?<Button onClick={()=>{setCustomerSearch('');setStageFilter('all');setAddedDays('all');setReceptionFilter('all');}}>重置筛选</Button>:
        <Button onClick={()=>setCreateOpen(true)}>新建客户</Button>}
      </Empty>}
      {loadingMore&&<div className="customer-list-loading" role="status"><Typography.Text type="secondary">正在加载客户…</Typography.Text></div>}
     </div>
    </aside>
    <section className="panel conversation business-preview-messages" aria-label="当前客户聊天" inert={detailMaskActive} aria-hidden={detailMaskActive}>
     <header className="chat-header">
      <div className="chat-person">
       <Typography.Title level={5} style={{margin:0}}><FieldOrigin path="panel.customer.name / display_name" value={{name:customer?.name,display_name:customer?.display_name}}>{customer?.name||customer?.display_name||customers.find(row=>row.customer_id===selected)?.display_name||'选择一个客户'}</FieldOrigin></Typography.Title>
      </div>
      <Space><Button href={`#/chat?customer_id=${encodeURIComponent(selected)}`} target="_blank" rel="noopener noreferrer" disabled={!businessMessages}>客户对话</Button>
       <Button type="text" aria-label="刷新状态" icon={<ReloadOutlined/>} onClick={()=>setRevision(value=>value+1)}/></Space>
     </header>
     <div className="chat-message-viewport">
     <div ref={messageListRef} onScroll={messageHistory.onScroll} className="messages business-preview-message-list" role="log" aria-label="客户消息" aria-live="polite">
      {messagesError&&!displayMessages?<div className="empty-chat">暂无法读取客户固定聊天</div>:
       loading&&!panel&&!displayMessages?<div className="empty-chat">正在读取客户资料</div>:
       !businessMessages&&!visibleMessages.length?<div className="empty-chat">正在读取业务会话</div>:
       !visibleMessages.length?<div className="empty-chat"><h3>还没有客户消息</h3>
        <p>客户可在客户对话页发送首轮消息。</p></div>:<>
        {messageHistory.hasMore&&<Button type="link"
         loading={loadingOlderMessages} onClick={()=>void messageHistory.loadMore()}>加载更早消息</Button>}
        {messageHistory.rows.map(item=><Fragment key={item.message_id}><div
         className={`chat-message business-preview-message${item.role==='customer'?'':' outgoing'}`} data-message-id={item.message_id} data-streaming-delivery={item.delivery_part?.streaming_delivery||undefined} data-sentence-index={item.delivery_part?.sentence_index}>
         {item.role==='customer'?<CustomerAvatar size={34} src={customer?.avatar_url}/>:<StaffAvatar/>}
         <div className="message-content">
          <div className="message-bubble business-preview-message-content">
           <FieldOrigin path={item.source_kind==='frontend_welcome'?'frontend.welcomeText(messages.frontend_welcome.user_source)':item.source_kind==='local_agent_opening'?'workbench.demo_customer_openings.content':'messages.items[].content / message_type'} value={{content:item.content,message_type:item.message_type}}>{item.message_type===1?<DeliveredMessageContent content={item.content} part={item.delivery_part} approvedUrls={item.role==='ai'?(item.approved_urls||[]):undefined} sales={item.role!=='customer'&&item.source_kind!=='frontend_welcome'&&item.source_kind!=='local_agent_opening'&&item.source_kind!=='generated_reply_preview'&&!item.reply_preview_message_id}/>: '媒体消息（需在业务渠道查看）'}</FieldOrigin>
          </div>
          {(item.role==='human'||item.content)&&<div className="message-meta">
           {item.role==='human'&&<Tag color="blue" className="message-role-tag"><FieldOrigin path="messages.items[].role" value={item.role}>销售回复</FieldOrigin></Tag>}
           {item.message_type===1&&item.content&&<MessageCopyButton content={item.content}/>}
          </div>}
         </div>
        </div><ProductLinkImageMessage row={item} sales/><ConsultationLinkImageMessage row={item} sales/></Fragment>)}
       </>}
     </div>
     <JumpToLatest visible={messageHistory.showJumpToLatest} onClick={messageHistory.jumpToLatest}/>
     </div>
     <ReceptionComposer key={`${scope}:${selected}:${businessMessages?.conversation_id||'pending'}`} aiReception={aiReception}
      summary={({expanded,onToggleExpanded})=><AgentWorkSummary key={`${scope}:${selected}:${businessMessages?.conversation_id}:${runtimeProgress?.binding.request_id||workSummary?.binding.request_id||'pending'}`}
       summary={workSummary} runtime={runtimeProgress} hasCustomerTurn={Boolean(runtimeProgress)||(purchaseIntentScope.latestCustomerSeq??0)>0}
       expanded={expanded} onToggleExpanded={onToggleExpanded}
       loading={detailLoading} readError={Boolean(analysisError||messagesError||panelError)} processing={Boolean(runtimeProgress&&['queued','processing','syncing'].includes(runtimeProgress.phase))||conversationIsBusy(analysisProgress)}
       onRefresh={()=>refreshReadsRef.current?.()} canLocateEvidence={evidence=>Boolean(evidenceMessage(evidence))} onLocateEvidence={locateWorkEvidence}/> }>
       <Input.TextArea aria-label="人工消息" value={aiReception?'':draft}
        onChange={event=>setDraft(event.target.value)} maxLength={32768}
        rows={3} variant="borderless"
        disabled={!businessMessages||sending||aiReception||upstreamDataOnly} placeholder={upstreamDataOnly?'请通过业务渠道回复客户':'以销售身份回复客户'}/>
       <Flex justify="flex-end" align="center" gap={8} className="composer-bottom">
        <Button type="primary" autoInsertSpace={false} loading={sending} disabled={upstreamDataOnly||!businessMessages||!scope||(!draft.trim()&&!humanPending)}
         onClick={()=>void submitHuman()}>发送</Button>
       </Flex>
     </ReceptionComposer>
    </section>
    <aside className="panel intelligence sketch-sales" aria-label="AI 销售面板" inert={detailMaskActive} aria-hidden={detailMaskActive}>
     <div className="intel-scroll">
      <div className="customer-card">
       <section className="profile">
        <Flex gap={7} align="flex-start">
         <div className={`profile-main${customer?.gender==null&&customer?.age==null&&!customer?.mobile?' name-only':''}`}>
          <div className="profile-identity"><strong className="profile-name">{customer?.name||customer?.display_name||'待选择客户'}</strong>
           {customer?.gender!==null&&customer?.gender!==undefined&&<Typography.Text type="secondary"><FieldOrigin path="panel.customer.gender" value={customer.gender}>{customer.gender===0?'女':'男'}</FieldOrigin></Typography.Text>}
           {customer?.age!=null&&<Typography.Text type="secondary"><FieldOrigin path="panel.customer.age" value={customer.age}>{customer.age} 岁</FieldOrigin></Typography.Text>}
           {customer?.mobile&&<Typography.Text className="profile-phone"><FieldOrigin path="panel.customer.mobile" value={customer.mobile}>{customer.mobile}</FieldOrigin></Typography.Text>}
          </div>
          {salesAnalysisProgress?.chatflow_insight?.real_name&&<Typography.Text type="secondary">
           对话提及姓名：{salesAnalysisProgress.chatflow_insight.real_name}
          </Typography.Text>}
         </div>
         <img className="profile-watermark" src={asset('sales-panel/profile-people.svg')} alt="" aria-hidden="true"/>
        </Flex>
        <Flex gap={8} wrap className="profile-tags"><span className="profile-label">疾病</span>
         {diseaseDetails.length?diseaseDetails.map(row=><Tag key={row.name} className="profile-value">
           <FieldOrigin path={row.path} value={row.name}>{row.name}</FieldOrigin>
          </Tag>):<FieldOrigin path="panel.customer.diseases" value={displayDiseases} className="profile-value profile-empty">待补充</FieldOrigin>}
         <Button type="dashed" icon={<PlusOutlined/>} aria-label="添加疾病"
          disabled={!customer||panel?.source_kind!=='business_api'} onClick={()=>{setDiseaseName('');setDiseaseError('');setAddDiseaseOpen(true);}}/>
        </Flex>
        <div className="profile-meta"><div className="profile-field"><span className="profile-label">来源</span><FieldOrigin path="panel.customer.user_source / acquisition_source" value={{user_source:customer?.user_source,acquisition_source:customer?.acquisition_source}} className="profile-value">{customerSource(customer)}</FieldOrigin></div>
         <div className="profile-field"><span className="profile-label">添加时间</span><FieldOrigin path="panel.customer.created_at" value={customer?.created_at} className="profile-value">{displayDateTime(customer?.created_at).split(' ')[0]}</FieldOrigin></div></div>
       </section>
       <section className="stage-overview" aria-label="客户阶段进度">
        <div className="stage-neighborhood" aria-label="相邻层级">
         <div className={`stage-level previous${initialStage<0?' boundary':''}`}><Typography.Text>初始层级</Typography.Text><div className="stage-circle"><FieldOrigin path={initialStageSource} value={initialStageValue}>{initialStage<0?'—':businessStages[initialStage]}</FieldOrigin></div></div>
         <div className={`stage-level current${currentStage<0?' boundary':''}`} aria-current="step"><Typography.Text>当前层级</Typography.Text><div className="stage-circle"><FieldOrigin path={currentStageSource} value={currentStageValue}>{currentStage<0?'—':businessStages[currentStage]}</FieldOrigin></div></div>
         <div className={`stage-level next${currentStage<0||currentStage===4?' boundary':''}`}><Typography.Text>冲刺层级</Typography.Text><div className="stage-circle"><FieldOrigin path={`${currentStageSource}（推导）`} value={currentStageValue}>{currentStage<0||currentStage===4?'—':businessStages[currentStage+1]}</FieldOrigin></div></div>
        </div>
        <div className="stage-total" aria-label="五阶段总体进度">
         <Tooltip trigger={['hover','focus']} title={displayedScore?`${displayedScore.score} 分${displayedScore.preview?.persistence!=='saved'&&displayedScore.preview?`；${scoreStatus}`:''}`:'暂无已确认分数'}>
         <div className="stage-track" role="img" tabIndex={0} data-score-request-id={displayedScore?.preview?.requestId}
          aria-label={displayedScore?`${displayedScore.preview&&displayedScore.preview.persistence!=='saved'?'已计算阶段':'已确认阶段'}：${businessStages[displayedScore.stageIndex]}，积分 ${displayedScore.score} 分；${scoreStatus}`:`积分与阶段待确认；${scoreStatus}`}>
          <div className={`stage-track-bar${salesThinking?' is-thinking':''}`} aria-busy={salesThinking}>{stageKeys.map((name,index)=><span key={name} className="stage-track-segment"
           style={{flexGrow:stageTrackWidths[index],background:progress===null?'#f3f3f3':stageSegmentFill(index,progress)}}/>)}
           {progress!==null&&progress>0&&<span className="stage-track-glow" aria-hidden="true" style={{width:`${stageProgressWidth(progress)}%`}}/>}
          </div>
         {stageTrackOffsets.map((offset,index)=>progress!==null&&index>0&&index<5&&index*20<=progress?<span key={index} className="stage-track-node" style={{left:`${offset}%`,background:stageTrackColors[index]}}/>:null)}
         </div>
         </Tooltip>
         <div className="stage-total-labels">{stageKeys.map((name,index)=><Typography.Text key={name}
          style={{color:progress!==null&&index*20<progress?stageTrackLabels[index]:'#bcbcbc',flexGrow:stageTrackWidths[index],flexBasis:0}}>{stageNames[name]}</Typography.Text>)}</div>
        </div>
       </section>
      </div>
      <section className={`intel-section dynamics emotion-${emotion.tone}`}>
       <div className="section-title"><img className="sketch-icon" src={asset('sales-panel/icon-dynamics.svg')} alt=""/><Typography.Text strong>销售实时动态</Typography.Text></div>
       {pendingScoreMessage&&<div className="business-analysis-status" role="status">{pendingScoreMessage}</div>}
       {processingIssue==='customer_media_unreadable'&&<div className="business-analysis-status">客户发送了图片或其他媒体；当前业务接口无法读取内容。已转人工，该消息尚未完成分析和计分。</div>}
       {processingIssue==='visible_message_sync_pending'&&<div className="business-analysis-status">暂停后续分析，后台会继续重试同步。</div>}
       {processingIssue==='visible_message_sync_conflict'&&<div className="business-analysis-status">已停止自动重试和后续分析，需要人工核对业务聊天与本地送达记录。</div>}
       <div className="dynamics-layout"><div className="dynamics-details">
        <div className="repurchase-target"><div className="target-heading"><img className="sketch-icon" src={asset('sales-panel/icon-target.svg')} alt=""/><strong>复购目标</strong></div>
         <div className="target-products"><div className="target-product-list">
          {target?.products.map(product=>{const usage=targetOrderUsage({products:[product]},panel?.orders);
           return <div className="target-product-item" key={product.product_id}><strong><FieldOrigin path="panel.target.products[].name" value={product.name}>商品：{product.name}</FieldOrigin></strong><span><FieldOrigin path="panel.target.products[].specification" value={product.specification}>规格：{product.specification}</FieldOrigin></span>
            <span><FieldOrigin path="frontend.target_order_usage" value={{order_id:usage.orderId,received_at:usage.receivedAt,used_days:usage.days}}>状态：{usage.label}</FieldOrigin></span></div>;})}
          {!target&&<span className="muted">当前暂无复购目标</span>}
         </div></div>
        </div>
        <div className="customer-status-card"><h3>客户状态</h3>
         <Space size={8} wrap><Tag><FieldOrigin path="frontend.target_order_usage" value={{order_id:orderUsage.orderId,received_at:orderUsage.receivedAt,used_days:orderUsage.days}}>{orderUsage.label}</FieldOrigin></Tag>
          {windowStates.length>0&&<Tag className="period-tag"><FieldOrigin path={fastAnalysis?'analysis-preview.analysis.customer_states[]':'panel.dynamics.customer_states[]'} value={dynamics?.customer_states}>{windowStates.join('、')}</FieldOrigin></Tag>}</Space>
         <h3>客户顾虑</h3><ConcernTransition scope={concern.scope} value={concern.text} ready={concern.ready}>
          {visibleText=><FieldOrigin path={concern.path} value={concern.value}>{visibleText}</FieldOrigin>}
         </ConcernTransition>
        </div>

       </div><Flex vertical className="metrics">
        <UpdatingText scope={salesSnapshot.scope} value={emotion.label} ready={emotionReady} fallback="平静">
        {(visibleText,typing)=><div className={`metric metric-${emotion.tone} metric-emotion`} aria-label={`当前情绪：${visibleText}`}
         aria-live="polite" aria-atomic="true" aria-busy={typing}
         data-customer-id={selected} data-conversation-id={emotionScope.conversationId}
         data-emotion-request-id={matchesEmotionScope(emotionClassification,emotionScope)?emotionClassification?.request_id:undefined}
         data-through-message-key={matchesEmotionScope(emotionClassification,emotionScope)?emotionClassification?.through_message_key:undefined}
         data-through-message-seq={matchesEmotionScope(emotionClassification,emotionScope)?emotionClassification?.through_message_seq:undefined}
         data-emotion-status={matchesEmotionScope(emotionClassification,emotionScope)&&emotionClassification?.task_status==='completed'?
          emotionClassification.source==='harness_business_api'?'saved':emotionClassification.result?.status:undefined}>
         <span className="metric-icon emotion-result">{visibleText}</span>
         <span className="metric-title">当前情绪</span></div>}
        </UpdatingText>
        <UpdatingText scope={salesSnapshot.scope} value={purchase.text} ready={purchase.ready}>
         {(visibleText,typing)=><Tooltip title={purchase.hint}>
          <div className={purchaseMetricClass} data-analysis-empty={visibleText===ANALYSIS_FALLBACK_TEXT||undefined} aria-label="购买意向度" aria-live="polite" aria-atomic="true" aria-busy={typing}><span className="metric-icon"><img src={asset('sales-panel/purchase.png')} alt=""/></span><span className="metric-title">购买意向度</span><span className="metric-reading"><strong><FieldOrigin path={purchase.path} value={purchase.value}>{visibleText}</FieldOrigin></strong></span></div>
         </Tooltip>}
        </UpdatingText>
        <UpdatingText scope={salesSnapshot.scope} value={purchase.text} ready={purchase.ready}>
         {(visibleText,typing)=><Tooltip title={purchase.hint}>
          <div className={purchaseMetricClass} data-analysis-empty={visibleText===ANALYSIS_FALLBACK_TEXT||undefined} aria-label="预计复购率" aria-live="polite" aria-atomic="true" aria-busy={typing}><span className="metric-icon"><img src={asset('sales-panel/repurchase.png')} alt=""/></span><span className="metric-title">预计复购率</span><span className="metric-reading"><strong><FieldOrigin path={purchase.path} value={purchase.value}>{visibleText}</FieldOrigin></strong></span></div>
         </Tooltip>}
        </UpdatingText>
       </Flex>
        <div className="intent-action-card"><h3>意图与行动</h3>
         <div><strong>当前意图</strong><UpdatingText scope={salesSnapshot.scope} value={intent.text} ready={intent.ready}>
          {(visibleText,typing)=><p aria-live="polite" aria-atomic="true" aria-busy={typing}><FieldOrigin path={intent.path} value={intent.value}>{visibleText}</FieldOrigin></p>}
         </UpdatingText></div>
         <div><strong>销售动作建议</strong><UpdatingText scope={salesSnapshot.scope} value={action.text} ready={action.ready}>
          {(visibleText,typing)=><p aria-live="polite" aria-atomic="true" aria-busy={typing}><FieldOrigin path={action.path} value={action.value}>{visibleText}</FieldOrigin></p>}
         </UpdatingText></div>
        </div>
       </div>
      </section>
      {salesAnalysisProgress?.disease_observations?.length? <details className="state-diagnostics"><summary>疾病观察待人工核查</summary>
       {salesAnalysisProgress.disease_observations.map(row=><p key={row.observation_id}>{row.name} · {diseaseSubjectNames[row.subject]} · {diseaseAssertionNames[row.assertion]} · 原话：“{row.evidence}”</p>)}
       <p>未写入业务疾病档案。</p></details>:null}
     </div>
     <div className={`recommendation reception-card ${humanReception?'is-manual':receptionMode==='ai'?'is-ai':''}`}>
      <div className="reception-status" role="status">
       <span className="reception-running" aria-hidden="true"><span/><span/><span/></span>
       <FieldOrigin className="reception-title" path={displayMessages?'messages.reception_mode':'customers[].reception_mode'} value={receptionMode}>{receptionTitle}</FieldOrigin>
      </div>
      <UpdatingText scope={recommendationScope} value={recommendation.text} ready={recommendation.ready}>
       {(visibleText,typing)=><div className={`script-generation${recommendation.value?'':' is-empty'}`} aria-label="建议回复" aria-live="polite" aria-atomic="true" aria-busy={typing}>
        <Typography.Paragraph className="script-copy"><FieldOrigin path={recommendation.path} value={recommendation.value}>{visibleText}</FieldOrigin></Typography.Paragraph>
       </div>}
      </UpdatingText>
      <div className="reception-actions"><Button className="reception-toggle" type={humanReception?'default':'primary'}
       icon={humanReception?<RobotOutlined aria-hidden="true"/>:<img className="sketch-icon reception-handoff-icon" src={asset('sales-panel/icon-reception-ai.svg')} alt="" aria-hidden="true"/>}
       disabled={!businessMessages||sending} loading={sending}
       onClick={()=>businessMessages?.reception_mode==='human'?void returnToAi():setTakeover({kind:'manual'})}>
        {humanReception?'转 AI':'转人工'}</Button>
       <div className="intel-footer"><Button icon={<CommentOutlined aria-hidden="true"/>} onClick={()=>setKnowledgeOpen('scripts')}>话术建议</Button>
        <Button icon={<FileTextOutlined aria-hidden="true"/>} onClick={()=>setKnowledgeOpen('products')}>产品资料</Button></div>
      </div>
     </div>
     
    </aside>
    {detailMaskActive&&<div className="customer-selection-mask" role="status"
     aria-label={detailLoading?'正在加载，请稍后...':'选择客户会话，查看具体内容'}>
     <p>{detailLoading?<>正在加载，请稍后<span className="loading-ellipsis" aria-hidden="true"><span>.</span><span>.</span><span>.</span></span></>:'选择客户会话，查看具体内容'}</p>
    </div>}
   </div>
   <SystemOperationLogModal open={logsOpen} onClose={()=>setLogsOpen(false)} customerId={selected}
    customerName={customer?.name||customer?.display_name||customers.find(row=>row.customer_id===selected)?.display_name}
    conversationId={businessMessages?.conversation_id} receptionMode={businessMessages?.reception_mode}
    analysisStatus={salesThinking?'正在生成回复':replyState.notice||'等待消息'} reply={analysisProgress?.reply} targetChatflow={analysisProgress?.target_chatflow}
    readError={analysisError||messagesError} events={operationEvents} report={candidateReport}
    deliveryStatus={candidateReport?candidateDeliveryStatus(candidateReport,analysisProgress?.reply,visibleMessages):undefined}/>
   <Modal title={`客户订单 · 共 ${orders.length} 张`} open={ordersOpen} onCancel={()=>setOrdersOpen(false)}
    footer={null} width={720} destroyOnHidden styles={{body:{maxHeight:'70vh',overflowY:'auto'}}}>
    {orders.length?<div className="business-order-modal-list">{orders.map((order,index)=><Card key={order.order_id||index}
     size="small" className="business-order-modal-card" title={<>订单 {index+1} · <FieldOrigin path="panel.orders[].order_status" value={order.order_status}>{text(order.order_status)}</FieldOrigin></>}>
      <Descriptions size="small" column={1} items={[
       {key:'id',label:'订单编号',children:<Typography.Text className="business-preview-order-id"><FieldOrigin path="panel.orders[].order_id" value={order.order_id}>{text(order.order_id)}</FieldOrigin></Typography.Text>},
       {key:'source',label:'数据来源',children:<FieldOrigin path="panel.orders[].source_scope" value={order.source_scope}>{orderScope(order.source_scope)}</FieldOrigin>},
       {key:'paid',label:'支付时间',children:<FieldOrigin path="panel.orders[].paid_at" value={order.paid_at}>{displayDateTime(order.paid_at)}</FieldOrigin>},
       {key:'received',label:'收货时间',children:<FieldOrigin path="panel.orders[].received_at" value={order.received_at}>{displayDateTime(order.received_at)}</FieldOrigin>},
       ...order.products.map((product,productIndex)=>({key:`product-${product.external_line_id||product.product_id||productIndex}`,
        label:`商品 ${productIndex+1}`,children:<><FieldOrigin path="panel.orders[].products[].name" value={product.name}>{text(product.name)}</FieldOrigin>{product.specification&&<> · <FieldOrigin path="panel.orders[].products[].specification" value={product.specification}>{product.specification}</FieldOrigin></>} · 数量 <FieldOrigin path="panel.orders[].products[].quantity" value={product.quantity}>{orderQuantity(product.quantity)}</FieldOrigin></>})),
       ...(!order.products.length?[{key:'products-empty',label:'商品',children:'暂无商品明细'}]:[]),
      ]}/>
     </Card>)}</div>:<Empty description="暂无订单数据"/>}
   </Modal>
   <Modal title="添加疾病" open={addDiseaseOpen} okText="保存" confirmLoading={savingDisease}
    okButtonProps={{disabled:!diseaseName.trim()}} onOk={()=>void addDisease()}
    onCancel={()=>{if(savingDisease)return;setAddDiseaseOpen(false);setDiseaseError('');}}>
    <Input autoFocus aria-label="疾病名称" placeholder="请输入疾病名称" maxLength={40}
     value={diseaseName} onChange={event=>{setDiseaseName(event.target.value);setDiseaseError('');}}
     onPressEnter={()=>void addDisease()}/>
   </Modal>
   <Drawer title={knowledgeOpen==='scripts'?'话术建议':'产品资料'} open={Boolean(knowledgeOpen)} mask={false}
    classNames={{section:'business-knowledge-drawer'}}
    onClose={()=>setKnowledgeOpen(null)} size={460} destroyOnHidden>
    {knowledgeOpen&&<BusinessKnowledgeDrawer type={knowledgeOpen==='scripts'?1:2}
     onUse={knowledgeOpen==='scripts'?value=>{useScript(value);setKnowledgeOpen(null);}:undefined}
     fallbackMode="empty" fallback={<Empty description={knowledgeOpen==='scripts'?'暂无业务话术':'暂无业务产品资料'}/>}/>}
   </Drawer>
   <Modal open={Boolean(takeover)} title="确认切换人工接待" okText="切换人工接待"
    cancelText="取消" confirmLoading={sending} onCancel={()=>setTakeover(null)} onOk={()=>void confirmTakeover()}>
   <Typography.Paragraph>此操作会让 AI 销售切换为人工接管。{takeover?.kind==='script'?'确认后话术会填入消息框，不会自动发送。':takeover?.kind==='send'?'确认后发送这条人工消息。':''}</Typography.Paragraph>
   </Modal>
   <BusinessCustomerCreateModal key={scope} storageScope={scope||undefined} open={createOpen} onClose={()=>setCreateOpen(false)} openChatInNewTab
    onCreated={created=>{
     setCustomers(rows=>rows.some(row=>row.customer_id===created.customer_id)?rows:
      [{customer_id:created.customer_id,display_name:created.display_name,
        created_at:created.created_at},...rows]);
     if(!customers.some(row=>row.customer_id===created.customer_id))
      setCustomerTotal(total=>Math.max(total+1,customers.length+1));
     setCustomerSearch('');setStageFilter('all');setAddedDays('all');setReceptionFilter('all');
     selectCustomer(created.customer_id);
     setBusinessRefresh(value=>value+1);
     location.hash='/';
    }}/>
  </>;
 }
 return <div className="business-preview">
  <header className="business-preview-header">
   <Flex align="center" gap={12} wrap>
    <Tag color="blue">{strict?'业务客户 · 演示接待':'只读联调'}</Tag>
   </Flex>
   <Flex align="center" gap={8} wrap>
    <Typography.Text type="secondary">固定员工：{identity?`${identity.enterprise_id} / ${identity.user_id}`:'读取中'}</Typography.Text>
    <Button icon={<ReloadOutlined/>} disabled={analyzing} onClick={()=>{setPanelState(null);setLoading(true);setTurnResult(null);setTurnError('');setRecentHistory([]);setSampleQuery('');setRevision(value=>value+1);}}>刷新</Button>
   </Flex>
  </header>
  <main className="business-preview-body">
   <Flex align="center" gap={12} wrap className="business-preview-selector">
    <Typography.Text strong>查看数据</Typography.Text>
    <Select value={selected||undefined} placeholder="选择业务客户" disabled={analyzing||sending} onChange={selectCustomer} style={{minWidth:280}}
     options={[...(strict?[]:[{value:'sample',label:'本地双商品样例'}]),...customers.map(row=>({value:row.customer_id,label:`${row.display_name} · ${row.customer_id}`}))]}/>
    {strict&&<Button onClick={()=>setCreateOpen(true)}>新建客户</Button>}
    {customers.length<customerTotal&&<Button loading={loadingMore} onClick={()=>void loadMoreCustomers()}>加载更多客户（{customers.length}/{customerTotal}）</Button>}
   </Flex>
   {panel&&<Alert type={panel.source_kind==='local_fixture'?'info':panel.source_kind==='mixed_preview'?'warning':'success'} showIcon style={{marginBottom:16}}
    title={panel.fallback_reason|| (panel.source_kind==='local_fixture'?'当前展示完整本地样例':panel.source_kind==='mixed_preview'?'当前客户资料来自业务 API；缺失的目标、订单或实时动态由本地 mock 补齐':'当前数据来自业务 API')}
    description={strict?'只显示已核实的业务字段；缺失的订单和实时动态保持待了解。人工消息在本演示工作台显示后按员工身份同步到业务会话。':panel.fallback_reason?'当前样例不代表所选客户；本预览不会发送消息或写入业务库。':'每块数据都标明来源。本预览不会给真实客户发送消息，也不会写入业务库。'}/>}
   {loading&&!panel?<Card loading/>:panel?<div className="business-preview-grid">
    <Card title={<Space>客户资料<SourceTag source={sources.customer}/></Space>}>
     <Flex align="center" gap={12} style={{marginBottom:12}}>
      <CustomerAvatar size={48} src={customer?.avatar_url} alt="客户头像"/>
      <Typography.Text strong>{text(customer?.name||customer?.display_name||customer?.nickname)}</Typography.Text>
     </Flex>
     <Descriptions column={1} size="small" items={[
      {key:'name',label:'姓名',children:text(customer?.name||customer?.display_name||customer?.nickname)},
      {key:'gender',label:'性别',children:customer?.gender===0?'女':customer?.gender===1?'男':'待了解'},
      {key:'age',label:'年龄',children:text(customer?.age)},
      {key:'phone',label:'电话',children:text(customer?.mobile)},
      {key:'disease',label:'疾病',children:displayDiseases.length?displayDiseases.join('、'):'待补充'},
      {key:'source',label:'用户来源',children:customerSource(customer)},
      {key:'added',label:'添加时间',children:displayDateTime(customer?.created_at)},
     ]}/>
     {strict&&Boolean(analysisProgress?.disease_observations?.length)&&<Alert type="warning" showIcon
      style={{marginTop:16}} title="疾病观察待人工核查"
      description={<div>
       {analysisProgress?.disease_observations?.slice(0,5).map(observation=><Typography.Paragraph
        key={observation.observation_id} style={{marginBottom:8}}>
        <Typography.Text strong>{observation.name}</Typography.Text>
        {' · '}{diseaseSubjectNames[observation.subject]||'主体待核查'}
        {' · '}{diseaseAssertionNames[observation.assertion]||'表述待核查'}
        {' · 原话：“'}{observation.evidence}{'”'}
       </Typography.Paragraph>)}
       {analysisProgress&&analysisProgress.disease_observations&&analysisProgress.disease_observations.length>5&&
        <Typography.Paragraph type="secondary" style={{marginBottom:8}}>
         当前仅显示最近 5 条，共读到 {analysisProgress.disease_observations.length} 条。
        </Typography.Paragraph>}
       <Typography.Text type="secondary">这些是客户消息中的观察线索，未写入业务疾病档案。</Typography.Text>
      </div>}/>}
    </Card>
    <Card title={<Space>当前复购目标<SourceTag source={sources.target}/></Space>}>
     {selected!=='sample'&&sources.target==='local_fixture'&&<Alert type="warning" showIcon title="这是演示目标，尚未确认属于所选客户" style={{marginBottom:12}}/>}
     {target?<>
      <Typography.Paragraph strong>{target.name} · 共 {target.products.length} 个商品</Typography.Paragraph>
      <Typography.Text type="secondary">目标 ID：{target.repurchase_target_id} · 版本：{text(target.version_no)}</Typography.Text>
      <div className="business-preview-products">
       {target.products.map(product=><div className="business-preview-product" key={product.product_id}>
        <Flex align="center" gap={6} wrap>
         <strong>{product.name}</strong>
         {product.product_id===target.core_product_id&&<Tag color="blue">核心商品</Tag>}
         {product.product_id===target.cycle_product_id&&<Tag color="purple">周期商品</Tag>}
        </Flex>
        <Typography.Text type="secondary">{product.specification}</Typography.Text>
       </div>)}
      </div>
     </>:<Empty description="尚无当前复购目标"/>}
    </Card>
    <Card title={<Space>商品使用情况<SourceTag source={sources.product_usage}/></Space>}>
     {usageIsMock&&<Alert type="warning" showIcon title="下列使用天数是演示值，不代表所选客户" style={{marginBottom:12}}/>}
     {panel.product_usage.map(product=><div className="business-preview-usage" key={product.product_id}>
      <strong>{product.name}</strong><span>{product.used_days===null?'使用情况待了解':`${usageIsMock?'演示：':''}已使用 ${product.used_days} 天`}</span>
     </div>)}
     <Typography.Paragraph style={{marginTop:16,marginBottom:0}}>
      {usageIsMock?'样例计算':'客户状态'}：{panel.customer_usage_max.used_days===null?'待了解':`${panel.product_usage.some(product=>product.used_days===null)?'已知商品最长':'最长'}已使用 ${panel.customer_usage_max.used_days} 天`}
     </Typography.Paragraph>
     {panel.product_usage.some(product=>product.status==='derived_from_received_at')&&
      <Typography.Text type="secondary">使用天数按各商品最新可核实订单的收货日期估算，客户状态取已知商品的最大值。</Typography.Text>}
    </Card>
    <Card title={<Space>画像阶段<SourceTag source={sources.profile}/></Space>}>
     <Descriptions column={1} size="small" items={[
      {key:'initial',label:'初始阶段',children:businessStageName(panel.profile?.initial_stage)},
      {key:'current',label:'当前阶段',children:businessStageName(panel.profile?.current_stage)},
      {key:'next',label:'冲刺层级',children:nextBusinessStage(panel.profile?.current_stage)},
      {key:'version',label:'画像版本',children:text(panel.profile?.version_no)},
     ]}/>
     <Typography.Text type="secondary">本卡展示画像保存的阶段；右侧动态卡仅展示当前画像对应且未过期的分析结果。</Typography.Text>
    </Card>
    <Card className="business-preview-orders" title={<Space>客户订单<SourceTag source={ordersSource}/></Space>}
     extra={<Typography.Text type="secondary">共 {orders.length} 张</Typography.Text>}>
     <Typography.Paragraph type="secondary">使用天数按收货日期估算；订单状态保留业务原值，计分规则仍待确认。</Typography.Paragraph>
     {orders.length?<div className="business-preview-order-list">{orders.map((order,index)=><section className="business-preview-order" key={`${order.order_id||'missing'}-${index}`} aria-label={`订单 ${index+1}`}>
      <Flex align="center" justify="space-between" gap={8} wrap>
       <Typography.Text strong>订单 {index+1}</Typography.Text><Tag>{text(order.order_status)}</Tag>
      </Flex>
      <Descriptions column={1} size="small" items={[
       {key:'id',label:'订单编号',children:<span className="business-preview-order-id">{text(order.order_id)}</span>},
       {key:'scope',label:'数据范围',children:orderScope(order.source_scope)},
       {key:'paid',label:'支付时间',children:displayDateTime(order.paid_at)},
       {key:'received',label:'收货时间',children:displayDateTime(order.received_at)},
       {key:'updated',label:'来源更新时间',children:displayDateTime(order.source_updated_at)},
      ]}/>
      <Typography.Text strong>商品明细 · {order.products.length} 项</Typography.Text>
      {order.products.map((product,itemIndex)=><div className="business-preview-order-product" key={`${product.external_line_id||product.product_id||'item'}-${itemIndex}`}>
       <Typography.Text strong>{text(product.name)}</Typography.Text>
       <Typography.Text type="secondary">{text(product.specification)} · 数量 {orderQuantity(product.quantity)}</Typography.Text>
       <Typography.Text type="secondary">商品 ID：{text(product.product_id)} · 明细 ID：{text(product.external_line_id)}</Typography.Text>
      </div>)}
     </section>)}</div>:<Empty description="暂无订单数据"/>}
    </Card>
    <Card title={<Space>销售实时动态<SourceTag source={sources.dynamics}/></Space>}>
     {dynamicsIsMock&&<Alert type="warning" showIcon title="下列动态是演示分析，不代表所选客户" style={{marginBottom:12}}/>}
     {strict&&<Alert type={!progressVerified||analysisBehind||baselineMismatch||analysisProgress?.pending||processingIssue?'warning':'info'} showIcon
      title={analysisProcessing}
      description={pendingScoreMessage|| (processingIssue==='customer_media_unreadable'?(
       '客户发送了图片或其他媒体；当前业务接口无法读取内容。已转人工，该消息尚未完成分析和计分。'
      ):processingIssue==='visible_message_sync_pending'?(
       '人工或 AI 回复已在演示工作台可见，尚未进入业务真实会话。暂停后续分析，后台会继续重试同步。'
      ):processingIssue==='visible_message_sync_conflict'?(
       '人工或 AI 回复已在演示工作台可见，但业务同步返回冲突或回读不一致。已停止自动重试和后续分析，需要人工核对业务聊天与本地送达记录。'
      ):processingIssue==='visible_message_order_conflict'?(
       '演示回复的可见时间早于客户消息，但业务会话序号排在客户消息之后。已停止自动计分，请核对业务消息顺序。'
      ):undefined)} style={{marginBottom:12}}/>}
     <Descriptions column={1} size="small" items={[
      {key:'status',label:'分析状态',children:pendingScoreMessage||(!progressVerified||analysisBehind||analysisProgress?.pending||processingIssue?`${pendingAnalysisLabel}（当前显示上一轮）`:dynamics?.analysis_status||'暂无业务分析')},
      {key:'score',label:'当前轮评分',children:dynamicsReady?text(dynamics.current_round_score):pendingAnalysisLabel},
      {key:'stage',label:'当前层级',children:dynamicsReady?businessStageName(dynamics.current_stage):pendingAnalysisLabel},
      {key:'intent',label:'当前意图',children:dynamicsReady?intentText(dynamics.intent):pendingAnalysisLabel},
      {key:'concern',label:'客户顾虑',children:dynamicsReady?text(dynamics.concern?.description):pendingAnalysisLabel},
      {key:'action',label:'销售动作建议',children:dynamicsReady?dynamics.ai_action_suggestion||panel?.metric_reasons?.ai_action_suggestion||'当前诉求暂无可执行销售动作':pendingAnalysisLabel},
      {key:'emotion',label:'当前情绪',children:emotion.label},
      {key:'purchase',label:'购买意向度',children:purchaseIntentDisplay(purchaseIntentScore)},
      {key:'rate',label:'预计复购率',children:purchaseIntentDisplay(purchaseIntentScore)},
     ]}/>
     {dynamicsReady&&Boolean(dynamics.customer_states?.length)&&<Typography.Paragraph>
      客户状态：{dynamics.customer_states?.map(row=>row.state).join('、')}
     </Typography.Paragraph>}
     {dynamics?.analysis_status==='STALE'&&!projectedCurrentAnalysis&&<Typography.Text type="warning">业务分析已过期，等待重新分析。</Typography.Text>}
    </Card>
    <Card title="分析与提交边界">
     <Descriptions column={1} size="small" items={[
      {key:'scope',label:'评分范围',children:panel.analysis_context?.scoring_scope==='repurchase_target'?'整个复购目标':'待确认'},
      {key:'core',label:'核心商品 ID',children:text(panel.analysis_context?.core_product_id)},
      {key:'cycle',label:'周期商品 ID',children:text(panel.analysis_context?.cycle_product_id)},
      {key:'commit',label:strict?'提交进度':'业务提交',children:strict?analysisProcessing:
       panel.analysis_context?.commit_ready?'可提交':'尚不可提交'},
     ]}/>
     {!strict&&!panel.analysis_context?.commit_ready&&<Typography.Text type="secondary">
      {panel.analysis_context?.commit_blockers.join('；')||'当前没有可分析的业务复购目标'}
     </Typography.Text>}
    </Card>
    <Card title="人工资料库（业务 API）" className="business-preview-test">
     <Tabs items={[
      {key:'scripts',label:'话术建议',children:<BusinessKnowledgeDrawer type={1}
       onUse={strict?useScript:undefined}
       fallbackMode="empty"
       fallback={<Empty description="暂无业务话术"/>}/>},
      {key:'products',label:'产品资料',children:<BusinessKnowledgeDrawer type={2}
       fallbackMode="empty"
       fallback={<Empty description="暂无业务产品资料"/>}/>},
     ]}/>
    </Card>
    {!strict&&(selected==='sample'||panel.analysis_context?.trusted_target)&&<Card title="目标级分析与回复试跑" className="business-preview-test">
     <Typography.Paragraph type="secondary">使用已发布的 Dify 语义与统一回复工作流、目标级规则内核。这里只生成临时评估和拟回复，不发送客户消息，也不提交业务画像。{selected==='sample'?'当前使用本地双商品样例。':'当前使用业务目标快照。'}</Typography.Paragraph>
     {selected!=='sample'&&<Typography.Paragraph type="secondary">业务会话历史暂不能按客户可靠读取，真实目标试跑仅分析本轮消息。</Typography.Paragraph>}
     {selected==='sample'&&recentHistory.length>0&&<div style={{marginBottom:12}}>
      <Flex align="center" justify="space-between" gap={8}>
       <Typography.Text type="secondary">此前试跑的客户消息（仅作语义上下文，不累计正式分数）</Typography.Text>
       <Button size="small" onClick={()=>setRecentHistory([])}>清空上下文</Button>
      </Flex>
      {recentHistory.map((item,index)=><Typography.Paragraph key={`${index}-${item.content}`} style={{margin:'4px 0'}}>
       {index+1}. {item.content}
      </Typography.Paragraph>)}
     </div>}
     <Input.TextArea aria-label="输入样例客户消息" value={sampleQuery} disabled={analyzing} onChange={event=>setSampleQuery(event.target.value)}
      autoSize={{minRows:2,maxRows:4}} maxLength={8000} placeholder={selected==='sample'?
       '例如：演示商品 A 太贵这次不买，演示商品 B 再买一盒':
       `例如：${target?.products[0]?.name||'目标商品'} 再买一盒`}/>
     <Button type="primary" loading={analyzing} disabled={loading||!sampleQuery.trim()} onClick={analyzeTarget} style={{marginTop:12}}>分析本轮</Button>
     {turnResult?.status==='human_review_required'&&<Alert type="warning" showIcon style={{marginTop:16}}
      title="需要人工核查" description={turnResult.safety_reason}/>}
     {turnResult?.analysis&&turnResult.evaluation&&<div style={{marginTop:16}}>
     <Space wrap><Tag color="blue">目标级候选 {turnResult.evaluation.decision.score} 分</Tag>
       <Tag>{turnResult.evaluation.decision.level}</Tag>
       {turnResult.analysis.primary_intent&&<Tag>意图候选：{turnResult.analysis.primary_intent}</Tag>}
      </Space>
      {turnResult.analysis.intents.map((intent,index)=><Typography.Paragraph key={`${index}-${intent.evidence}`} style={{marginTop:10,marginBottom:0}}>
       {intent.evidence} → {intent.target_product_id||'商品待确认'} · {intent.candidate_rule_ids.join('、')||'暂不计分'}
      </Typography.Paragraph>)}
      {Boolean(turnResult.analysis.concerns?.length)&&<div style={{marginTop:12}}>
       <Typography.Text strong>客户顾虑候选（未提交）</Typography.Text>
       {turnResult.analysis.concerns?.map((concern,index)=><Typography.Paragraph key={`${index}-${concern.evidence}`} style={{margin:'5px 0 0'}}>
        {concernNames[concern.type]||concern.type}：{concern.description} · 证据“{concern.evidence}”
       </Typography.Paragraph>)}
      </div>}
      <Typography.Paragraph style={{marginTop:12,marginBottom:0}}>
       销售动作建议（未提交）：{turnResult.sales_action_suggestion||'暂无建议'}
      </Typography.Paragraph>
      {Boolean(turnResult.analysis.disease_mentions?.length)&&<Typography.Paragraph style={{marginTop:10,marginBottom:0}}>
       疾病自述候选：{turnResult.analysis.disease_mentions?.map(row=>`${row.name}（${row.subject}/${row.assertion}；证据“${row.evidence}”）`).join('、')} · 未写入业务档案
      </Typography.Paragraph>}
      {Boolean(turnResult.evaluation.decision.pending_product_attribution?.length)&&<Typography.Text type="warning">
       待核对商品归属：{turnResult.evaluation.decision.pending_product_attribution?.map(row=>row.reason).join('、')}
      </Typography.Text>}
      {turnResult.reply_status==='blocked_by_rule'?<Alert type="warning" showIcon title="规则要求人工处理，本轮不生成自动回复" style={{marginTop:12}}/>:
       turnResult.reply_status==='blocked_by_draft_validation'?<Alert type="warning" showIcon title="回复草稿需人工核查，本轮不发送" style={{marginTop:12}}/>:
       Boolean(turnResult.reply_messages?.length)&&<div style={{marginTop:14}}>
        <Typography.Text strong>拟回复（未发送）</Typography.Text>
        {turnResult.reply_messages.map((message,index)=><Typography.Paragraph key={`${index}-${message}`} style={{marginTop:8,marginBottom:0}}>{salesMessageDisplay(message)}</Typography.Paragraph>)}
       </div>}
     </div>}
    </Card>}
   </div>:!loading?<Empty description="请选择样例或业务客户"/>:null}
  </main>
  <Modal open={Boolean(takeover)} title="确认切换人工接待" okText="切换人工接待"
   cancelText="取消" confirmLoading={sending} onCancel={()=>setTakeover(null)}
   onOk={()=>void confirmTakeover()}>
   <Typography.Paragraph>此操作会让 AI 销售切换为人工接管。{takeover?.kind==='script'?'确认后话术会填入消息框，不会自动发送。':'确认后发送这条人工消息。'}</Typography.Paragraph>
  </Modal>
 </div>;
}

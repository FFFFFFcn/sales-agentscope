import {useCallback,useEffect,useRef,useState} from 'react';
import type {ChatflowProgress} from './activity-events';
import {containsThinking,type GeneratedReplySyncState} from './generated-reply-preview';

export type SentenceStream={request_id:string;conversation_id:string;control_version:number;through_seq:number;
 reply_message_id?:string;business_sync_state?:GeneratedReplySyncState;stream_revision?:number;state:'streaming'|'complete'|'stopped'|'failed';draft_text:string;delivered_count:number;streaming_delivery:true};
export type SentenceStreamScope={customerId:string;conversationId:string;controlVersion:number;latestCustomerSeq:number};
export type SentenceStreamLifecycle={customer_id:string;conversation_id:string;request_id:string|null;
 control_version:number;through_seq:number;phase:string};
type LiveStream={customer_id:string;stream:SentenceStream;updatedAt:number};
const streamKey=(customerId:string,stream:{conversation_id:string;request_id:string;control_version:number;through_seq:number})=>
 JSON.stringify([customerId,stream.conversation_id,stream.request_id,stream.control_version,stream.through_seq]);

export function matchesSentenceStream(stream:SentenceStream|undefined|null,scope:SentenceStreamScope|null):stream is SentenceStream{
 return Boolean(stream&&scope&&stream.streaming_delivery===true&&typeof stream.request_id==='string'&&stream.request_id&&
  stream.conversation_id===scope.conversationId&&Number.isInteger(scope.controlVersion)&&
  stream.control_version===scope.controlVersion&&scope.latestCustomerSeq>0&&stream.through_seq===scope.latestCustomerSeq&&
  ['streaming','complete','stopped','failed'].includes(stream.state)&&typeof stream.draft_text==='string'&&!containsThinking(stream.draft_text)&&
  Number.isInteger(stream.delivered_count)&&stream.delivered_count>=0);
}

/** Expose only a completed, versioned reply preview. Message delivery remains a separate receipt. */
export function useSentenceStream(scope:SentenceStreamScope|null,enabled:boolean,snapshot?:SentenceStream|null,
 snapshotReadStartedAt=0,lifecycle?:SentenceStreamLifecycle|null){
 const currentScope=useRef(scope);currentScope.current=scope;
 const enabledRef=useRef(enabled);enabledRef.current=enabled;
 const liveRef=useRef<LiveStream|null>(null);
 const cancelled=useRef(new Set<string>());
 const [live,setLive]=useState<LiveStream|null>(null);
 const publish=useCallback((value:LiveStream)=>{liveRef.current=value;setLive(value);},[]);
 useEffect(()=>{
  const prior=liveRef.current;
  if(!enabled||prior&&(prior.customer_id!==scope?.customerId||!matchesSentenceStream(prior.stream,scope))){
   liveRef.current=null;setLive(null);
  }
 },[enabled,scope?.customerId,scope?.conversationId,scope?.controlVersion,scope?.latestCustomerSeq]);
 useEffect(()=>{
  if(!enabled||!scope||lifecycle?.phase!=='cancelled'||!lifecycle.request_id||snapshotReadStartedAt<=0||
   lifecycle.customer_id!==scope.customerId||lifecycle.conversation_id!==scope.conversationId||
   lifecycle.control_version!==scope.controlVersion||lifecycle.through_seq!==scope.latestCustomerSeq)return;
  const prior=liveRef.current;
  // A stale read or an older request must never remove a newer generated reply.
  if(prior&&(prior.stream.request_id!==lifecycle.request_id||snapshotReadStartedAt<prior.updatedAt))return;
  if(!prior&&matchesSentenceStream(snapshot,scope)&&snapshot.request_id!==lifecycle.request_id)return;
  cancelled.current.add(streamKey(scope.customerId,{...lifecycle,request_id:lifecycle.request_id}));
  if(prior){liveRef.current=null;setLive(null);}
 },[enabled,scope?.customerId,scope?.conversationId,scope?.controlVersion,scope?.latestCustomerSeq,
  lifecycle,snapshotReadStartedAt,snapshot]);
 const acceptProgress=useCallback((event:ChatflowProgress)=>{
  const activeScope=currentScope.current;
  if(!enabledRef.current||!activeScope||event.customer_id!==activeScope.customerId||
   event.streaming_delivery!==true||event.conversation_id!==activeScope.conversationId||
   event.control_version!==activeScope.controlVersion||event.through_seq!==activeScope.latestCustomerSeq||!event.request_id)return;
  if(cancelled.current.has(streamKey(activeScope.customerId,{request_id:event.request_id,
   conversation_id:activeScope.conversationId,control_version:activeScope.controlVersion,through_seq:activeScope.latestCustomerSeq})))return;
  if(!['answer_chunk','sentence_delivered','sentence_stream_finished','workflow_finished','workflow_failed','sentence_stream_stopped'].includes(event.event))return;
  const prior=liveRef.current;
  const same=prior?.customer_id===event.customer_id&&prior.stream.request_id===event.request_id&&
   matchesSentenceStream(prior.stream,activeScope);
  if(same&&prior.stream.state!=='streaming')return;
  const stream:SentenceStream=same?{...prior.stream}:{request_id:event.request_id,conversation_id:activeScope.conversationId,
   control_version:activeScope.controlVersion,through_seq:activeScope.latestCustomerSeq,state:'streaming',draft_text:'',
   delivered_count:0,streaming_delivery:true};
  if(typeof event.reply_message_id==='string')stream.reply_message_id=event.reply_message_id;
  if(event.business_sync_state)stream.business_sync_state=event.business_sync_state;
  if(event.event==='answer_chunk'){
   if(typeof event.full_text!=='string'||containsThinking(event.full_text))return;
   if(event.sentence_index!==undefined&&(!Number.isInteger(event.sentence_index)||event.sentence_index<=stream.delivered_count))return;
   if(event.stream_revision!==undefined){
    if(!Number.isInteger(event.stream_revision)||event.stream_revision<1||event.stream_revision<=(stream.stream_revision??0))return;
    stream.stream_revision=event.stream_revision;
   }
   stream.draft_text=event.full_text;
  }else if(event.event==='sentence_delivered'){
   if(!Number.isInteger(event.sentence_index)||event.sentence_index!<1)return;
   // Duplicate delivery notifications must not erase the next sentence's draft.
   if(event.sentence_index!<=stream.delivered_count)return;
   stream.delivered_count=event.sentence_index!;stream.draft_text='';
  }else{
   if(event.event==='sentence_stream_finished'){
    if(!event.state||!['complete','stopped','failed'].includes(event.state))return;
    if(event.state==='complete'){
     if(!Number.isInteger(event.stream_revision)||event.stream_revision!<1||typeof event.full_text!=='string'||containsThinking(event.full_text))return;
     if(event.stream_revision!<(stream.stream_revision??0))return;
     stream.stream_revision=event.stream_revision;stream.draft_text=event.full_text;
    }else stream.draft_text='';
    stream.state=event.state;
   }else{
    stream.state=event.event==='workflow_finished'?'complete':event.event==='workflow_failed'?'failed':'stopped';
    stream.draft_text='';
   }
  }
  publish({customer_id:event.customer_id,stream,updatedAt:Date.now()});
 },[publish]);
 useEffect(()=>{
  const prior=liveRef.current;
  if(enabled&&snapshot===null&&snapshotReadStartedAt>0&&prior&&snapshotReadStartedAt>=prior.updatedAt&&!(prior.stream.stream_revision!==undefined&&prior.stream.state==='complete')){
   liveRef.current=null;setLive(null);return;
  }
  if(!enabled||!matchesSentenceStream(snapshot,scope))return;
  if(cancelled.current.has(streamKey(scope!.customerId,snapshot)))return;
  const same=prior?.customer_id===scope!.customerId&&prior.stream.request_id===snapshot.request_id&&
   matchesSentenceStream(prior.stream,scope);
  if(same&&(snapshot.delivered_count<prior.stream.delivered_count||snapshotReadStartedAt<prior.updatedAt||
   (snapshot.stream_revision!==undefined&&snapshot.stream_revision<(prior.stream.stream_revision??0))))return;
  if(same&&prior.stream.state!=='streaming'&&snapshot.state==='streaming')return;
  publish({customer_id:scope!.customerId,stream:{...snapshot},updatedAt:snapshotReadStartedAt});
 },[enabled,scope?.customerId,scope?.conversationId,scope?.controlVersion,scope?.latestCustomerSeq,snapshot,snapshotReadStartedAt,publish]);
 const stream=enabled&&live?.customer_id===scope?.customerId&&matchesSentenceStream(live?.stream,scope)?live.stream:null;
 return {acceptProgress,text:stream?.state==='complete'&&Number.isInteger(stream.stream_revision)&&stream.stream_revision!>0?stream.draft_text:'',streaming:stream?.state==='streaming',stream};
}

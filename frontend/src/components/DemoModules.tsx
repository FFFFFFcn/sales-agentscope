import {useEffect,useRef} from 'react';
import {Alert,Button,Card,Empty,Input,Space,Tag} from 'antd';
import {ArrowRightOutlined,CloseOutlined,RobotOutlined,SendOutlined} from '@ant-design/icons';
import {useHoverHints} from './HoverHints';
import {DEMO_LABEL,demoTag} from '../demo';

export function DemoTag({label}:{label:string}){
 const {enabled}=useHoverHints();
 return <Tag color="default" className="demo-tag" title={enabled?'本地演示模块，不代表真实业务数据':undefined}>{label}</Tag>;
}

export type ScriptTemplate={category:string;title:string;text:string};
export const scriptCategories=['促成复购','异议处理','关怀问候','新客破冰','价格异议','使用咨询','售后服务'];

export function buildScripts():ScriptTemplate[]{
 return [
  {category:'促成复购',title:'确认补货需求',text:'您好，您这次有补货计划吗？如果需要，我可以帮您核对商品、规格、数量和当前库存。'},
  {category:'促成复购',title:'核对商品规格',text:'为您核对一下，您需要的是哪款商品、什么规格？这次需要多少数量呢？'},
  {category:'异议处理',title:'了解具体顾虑',text:'理解您的顾虑。您目前最在意的是哪方面呢？可以具体说说，我帮您逐项确认。'},
  {category:'异议处理',title:'尊重考虑时间',text:'您可以先考虑一下。如果有需要进一步了解的信息，随时告诉我，我帮您核实清楚后再做决定。'},
  {category:'关怀问候',title:'日常问候',text:'您好，最近还好吗？如果有商品或订单方面的问题，随时联系我就好。'},
  {category:'新客破冰',title:'首次招呼',text:'您好，很高兴认识您。您想先了解哪款商品，或有哪些问题需要我帮忙？'},
  {category:'价格异议',title:'核实活动价格',text:'我先帮您核实当前活动和适用条件，确认实际到手价格后发给您，您可以对比后再决定。'},
  {category:'使用咨询',title:'确认使用问题',text:'您想了解哪款商品的使用信息呢？请先核对包装上的商品名称和规格，我帮您查对应的说明书。'},
  {category:'售后服务',title:'订单跟进',text:'您好，您可以把订单编号发给我，我帮您查询最新进度。'},
 ];
}

/** Local-only helper kept from the prototype; answers restate panel data and never quote model output. */
export function answerAI(text:string,context:{name:string;product:string;stage:string;intent:string;action:string;concerns:string}){
 const prefix=`【${DEMO_LABEL}回答，未接入模型】`;
 if(/价格|优惠/.test(text)) return `${prefix}\n活动和价格需要销售顾问核对业务系统后再回复，本页不提供价格数据；面板上的购买意向度与阶段来自已提交的业务结果。`;
 if(/顾虑/.test(text)) return `${prefix}\n${context.name}当前记录的顾虑：${context.concerns}。建议动作：${context.action}。`;
 return `${prefix}\n${context.name}处于${context.stage}，当前意图：${context.intent}。建议动作：${context.action}。`;
}

export function SalesAssistant({context,draft,onDraft,history,onSend,onClose}:{
 context:{name:string;product:string;stage:string;intent:string;action:string;concerns:string};
 draft:string;onDraft:(value:string)=>void;history:{question:string;answer:string}[];
 onSend:(text?:string)=>void;onClose:()=>void;
}){
 const inputRef=useRef<any>(null);
 const logRef=useRef<HTMLDivElement>(null);
 useEffect(()=>{inputRef.current?.focus();},[context.name]);
 useEffect(()=>{logRef.current?.scrollTo({top:logRef.current.scrollHeight});},[history.length,context.name]);
 return <section id="sales-ai-dialog" className="sales-ai-dialog" role="dialog" aria-modal="false" aria-label="销售 AI 助手"
  onKeyDown={event=>{if(event.key==='Escape'&&!event.nativeEvent.isComposing){event.stopPropagation();onClose();}}}>
  <header className="sales-ai-header"><DemoTag label={demoTag('assistant')}/><Button type="text" aria-label="关闭 AI 助手" icon={<CloseOutlined/>} onClick={onClose}/></header>
  <div className="sales-ai-context"><div><span>当前客户 · <strong>{context.name}</strong></span><span>{context.product} · {context.stage}</span></div></div>
  <div className="sales-ai-messages" ref={logRef} role="log" aria-live="polite" aria-label="AI 助手对话">
   {history.length?history.map((item,index)=><div key={index}>
    <div className="assistant-question">{item.question}</div>
    <div className="assistant-answer"><div className="assistant-answer-label"><RobotOutlined/>销售 AI 助手</div><p>{item.answer}</p></div>
   </div>):<div className="ai-intro">
    <h3>这位客户，下一步怎么聊？</h3>
    <p>面板已接入真实业务结果；助手本身为本地演示，只复述面板数据。</p>
    <div className="ai-suggestions">{['这位客户现在的阶段和分数是多少？','客户有哪些顾虑，应该怎么回应？'].map(question=><Button key={question} onClick={()=>onSend(question)}>{question}<ArrowRightOutlined/></Button>)}</div>
   </div>}
  </div>
  <div className="sales-ai-composer"><div className="sales-ai-input">
   <Input.TextArea ref={inputRef} aria-label="向 AI 助手提问" value={draft} onChange={event=>onDraft(event.target.value)} variant="borderless" autoSize={{minRows:2,maxRows:4}} placeholder="询问客户情况、沟通策略…"
    onKeyDown={event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.nativeEvent.isComposing){event.preventDefault();onSend();}}}/>
   <div className="sales-ai-send"><Button type="primary" aria-label="发送给 AI 助手" icon={<SendOutlined/>} disabled={!draft.trim()} onClick={()=>onSend()}>发送</Button></div>
  </div><p className="ai-demo-note">本地演示回答，仅供参考</p></div>
 </section>;
}

export function ScriptLibrary({scripts,category,onCategory,query,onQuery,onUse}:{
 scripts:ScriptTemplate[];category:string;onCategory:(value:string)=>void;query:string;onQuery:(value:string)=>void;onUse:(text:string)=>void;
}){
 const visible=scripts.filter(item=>item.category===category&&`${item.title} ${item.text}`.toLowerCase().includes(query.trim().toLowerCase()));
 return <div className="demo-drawer">
  <Alert type="info" showIcon title={`${DEMO_LABEL}模块`} description="话术模板保存在页面本地，选用后只填入消息框，可修改后再发送。"/>
  <Space wrap role="group" aria-label="话术分类">{scriptCategories.map(name=><Button key={name} size="small" type={category===name?'primary':'default'} aria-pressed={category===name} onClick={()=>onCategory(name)}>{name}</Button>)}</Space>
  <Input aria-label="搜索话术" placeholder="搜索当前分类的标题、正文" allowClear value={query} onChange={event=>onQuery(event.target.value)}/>
  {visible.map(item=><Card key={item.title} size="small" title={item.title}><p>{item.text}</p><Button icon={<ArrowRightOutlined/>} onClick={()=>onUse(item.text)}>使用</Button></Card>)}
  {!visible.length&&<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="没有匹配的话术"/>}
 </div>;
}

export function ProductResources(){
 const items=[
  {id:'product',title:'商品资料查询示例',description:'可按商品名称查看规格、适用说明和注意事项，具体内容以业务资料库为准。'},
  {id:'delivery',title:'购买与配送说明',description:'购买前请核对商品名称、规格及数量。库存、活动价格与配送时效以实际订单页面为准。'},
 ];
 return <div className="demo-drawer">
  <Alert type="info" showIcon title={`${DEMO_LABEL}模块`} description="资料为本地示例，库存、活动价格与配送时效以业务系统为准。"/>
  {items.map(item=><Card key={item.id} size="small" title={item.title} extra={<Tag>图文</Tag>}><p style={{whiteSpace:'pre-line'}}>{item.description}</p></Card>)}
 </div>;
}

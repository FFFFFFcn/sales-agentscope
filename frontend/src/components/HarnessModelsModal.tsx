import {useEffect,useState,type ReactNode} from 'react';
import {Button,Descriptions,Modal,Typography} from 'antd';
import {api} from '../api';

type HarnessModelsInfo={framework?:string;version?:string;model?:string;analysis_model?:string;base_url?:string;
 key_configured?:boolean;basic_info_agent?:string;round_score_agent?:string;emotion_agent?:string;purchase_intent_agent?:string;concern_agent?:string;reply_pipeline?:string};

export default function HarnessModelsModal({children}:{children:ReactNode}){
 const [open,setOpen]=useState(false);
 const [revision,setRevision]=useState(0);
 const [info,setInfo]=useState<HarnessModelsInfo>();
 const [error,setError]=useState('');
 const [loading,setLoading]=useState(false);
 useEffect(()=>{
  if(!open)return;
  let active=true;setLoading(true);setInfo(undefined);setError('');
  api<HarnessModelsInfo>('/harness/info').then(value=>{
   if(typeof value.model!=='string'||!value.model.trim())throw new Error('当前服务未提供模型信息');
   if(active)setInfo(value);
  }).catch(reason=>{if(active)setError(reason instanceof Error?reason.message:'模型信息读取失败');})
   .finally(()=>{if(active)setLoading(false);});
  return()=>{active=false;};
 },[open,revision]);
 return <>
  <Button type="text" className="organization-identity harness-models-trigger" aria-label="查看 Agent 模型" onClick={()=>setOpen(true)}>{children}</Button>
  <Modal title="Agent 模型" open={open} onCancel={()=>setOpen(false)} width={640} destroyOnHidden
   footer={<><Button loading={loading} onClick={()=>setRevision(value=>value+1)}>刷新</Button><Button type="primary" onClick={()=>setOpen(false)}>关闭</Button></>}>
   {loading&&<Typography.Paragraph role="status">正在读取模型信息…</Typography.Paragraph>}
   {error&&<Typography.Paragraph type="danger" role="alert">模型信息读取失败：{error}</Typography.Paragraph>}
   {info&&<>
    <Descriptions bordered size="small" column={1} items={[
     {key:'reply',label:'接待回复',children:info.model},
     ...([
      ['basic_info', '基本信息分析', info.basic_info_agent],
      ['emotion', '情绪分析', info.emotion_agent],
      ['purchase', '购买意向分析', info.purchase_intent_agent],
      ['concern', '客户状态与顾虑分析', info.concern_agent],
      ['score', '轮次评分', info.round_score_agent],
     ] as const).filter(([, , agent])=>agent).map(([key,label,agent])=>({
      key,label:<>{label}<br/><Typography.Text type="secondary">{agent}</Typography.Text></>,
      children:info.analysis_model?.trim()||'未提供',
     })),
     {key:'url',label:'模型服务',children:info.base_url||'未提供'},
     {key:'key',label:'API Key',children:info.key_configured===true?'已配置':info.key_configured===false?'未配置':'未提供'},
     {key:'version',label:'Harness 版本',children:info.version||'未提供'},
    ]}/>
   </>}
  </Modal>
 </>;
}

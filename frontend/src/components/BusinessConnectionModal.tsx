import {useEffect,useState} from 'react';
import {Button,Descriptions,Modal,Typography} from 'antd';
import {api} from '../api';
import {asset} from './Avatars';

type BusinessInfo={base_url:string;configured:boolean;source_kind:string;execution_owner?:string;delivery_channel?:string};
type HarnessInfo={framework:string;version:string;model:string;base_url:string;key_configured:boolean};

export default function BusinessConnectionModal(){
 const [open,setOpen]=useState(false);
 const [info,setInfo]=useState<HarnessInfo>();
 const [business,setBusiness]=useState<BusinessInfo>();
 const [error,setError]=useState('');
 useEffect(()=>{
  if(!open)return;
  let active=true;setInfo(undefined);setError('');
  Promise.all([api<HarnessInfo>('/harness/info'),api<BusinessInfo>('/business/info')]).then(([value,connection])=>{if(active){setInfo(value);setBusiness(connection);}})
   .catch(reason=>{if(active)setError(reason instanceof Error?reason.message:'连接信息读取失败');});
  return()=>{active=false;};
 },[open]);
 return <>
  <button type="button" className="brand-settings-button" aria-label="查看本地连接" onClick={()=>setOpen(true)}>
   <img className="brand-logo" src={asset('brand/ai-sales-logo.png')} alt=""/>
  </button>
  <Modal title="本地连接" open={open} onCancel={()=>setOpen(false)} footer={<Button onClick={()=>setOpen(false)}>关闭</Button>}>
   {error?<Typography.Text type="danger" role="alert">{error}</Typography.Text>:info?<Descriptions column={1} size="small" items={[
    {key:'business-url',label:'业务服务',children:business?.base_url||'—'},
    {key:'business-auth',label:'业务认证',children:business?.configured?'后端已配置':'后端未配置'},
    {key:'reply-owner',label:'回复执行',children:business?.execution_owner==='harness'?'Harness':'—'},
    {key:'channel',label:'消息投递',children:business?.delivery_channel==='web'?'客户页与工作台共享会话':'—'},
    {key:'framework',label:'框架',children:`${info.framework} ${info.version}`},
    {key:'model',label:'模型',children:info.model},
    {key:'url',label:'模型服务',children:info.base_url},
    {key:'key',label:'API Key',children:info.key_configured?'后端已配置':'后端未配置'},
   ]}/>:<Typography.Text role="status">正在读取连接信息…</Typography.Text>}
  </Modal>
 </>;
}

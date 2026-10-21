import {useEffect,useState} from 'react';
import {DeleteOutlined,PlusOutlined} from '@ant-design/icons';
import {Button,Card,Empty,Input,Modal,Popconfirm,Typography} from 'antd';
import {api} from '../api';
import {useErrorMessage} from '../useErrorMessage';

type PersonalScript={knowledge_id:string;version_no:number;title:string;content:string};
type KnowledgePage={items:PersonalScript[];total:number};
type LegacyScript={id:string;title:string;content:string};
const legacyStorageKey='ai-sales-personal-scripts-v1';
const personalListPath='/business/knowledge?type=1&visibility=PERSONAL';

function readLegacyScripts():LegacyScript[]{
 try{
  const stored=JSON.parse(localStorage.getItem(legacyStorageKey)||'[]');
  return Array.isArray(stored)?stored.filter((item):item is LegacyScript=>
   item&&typeof item.id==='string'&&typeof item.title==='string'&&typeof item.content==='string'):[];
 }catch{return [];}
}

export default function PersonalScripts({onUse}:{onUse?:(text:string)=>void}){
 const [scripts,setScripts]=useState<PersonalScript[]>([]);
 const [legacyScripts,setLegacyScripts]=useState(readLegacyScripts);
 const [loading,setLoading]=useState(true);
 const [loadError,setLoadError]=useState('');
 const [open,setOpen]=useState(false);
 const [title,setTitle]=useState('');
 const [content,setContent]=useState('');
 const [saveError,setSaveError]=useState('');
 useErrorMessage(loadError);
 useErrorMessage(saveError);
 const [saving,setSaving]=useState(false);
 const [migratingId,setMigratingId]=useState<string|null>(null);
 const [deletingId,setDeletingId]=useState<string|null>(null);

 async function reload(){
  const page=await api<KnowledgePage>(personalListPath);
  setScripts(page.items);
  setLoadError('');
  return page.items;
 }
 useEffect(()=>{
  let active=true;
  api<KnowledgePage>(personalListPath)
   .then(page=>{if(active){setScripts(page.items);setLoadError('');}})
   .catch(reason=>{if(active)setLoadError(reason.message);})
   .finally(()=>{if(active)setLoading(false);});
  return()=>{active=false;};
 },[]);

 async function createScript(nextTitle:string,nextContent:string){
  const response=await api<{item:PersonalScript}>('/business/knowledge',{
   title:nextTitle.trim(),content:nextContent.trim(),
  });
  setScripts(current=>[response.item,...current.filter(item=>item.knowledge_id!==response.item.knowledge_id)]);
  try{
   const items=await reload();
   if(!items.some(item=>item.knowledge_id===response.item.knowledge_id)){
    setScripts(current=>[response.item,...current.filter(item=>item.knowledge_id!==response.item.knowledge_id)]);
    setLoadError('业务库已接受新增话术，但列表暂未返回该记录。请稍后重新打开。');
   }
  }catch{
   setLoadError('话术已保存到业务库，但列表暂时无法刷新。请稍后重新打开。');
  }
 }

 async function addScript(){
  if(!title.trim()||!content.trim()||saving)return;
  setSaving(true);
  setSaveError('');
  try{
   await createScript(title,content);
   setOpen(false);
   setTitle('');
   setContent('');
  }catch(reason){setSaveError(reason instanceof Error?reason.message:'保存失败，请稍后重试。');}
  finally{setSaving(false);}
 }

 async function migrateScript(script:LegacyScript){
  if(migratingId)return;
  setMigratingId(script.id);
  setSaveError('');
  try{
   await createScript(script.title,script.content);
   const remaining=legacyScripts.filter(item=>item.id!==script.id);
   setLegacyScripts(remaining);
   try{localStorage.setItem(legacyStorageKey,JSON.stringify(remaining));}
   catch{setLoadError('话术已保存到业务库，但本机旧副本未能清理。');}
  }catch(reason){setSaveError(reason instanceof Error?reason.message:'保存失败，请稍后重试。');}
  finally{setMigratingId(null);}
 }

 async function deleteScript(script:PersonalScript){
  if(deletingId)return;
  setDeletingId(script.knowledge_id);
  setSaveError('');
  const id=script.knowledge_id;
  try{
   const result=await api<{knowledge_id:string;deleted:boolean}>(
    `/business/knowledge/${encodeURIComponent(id)}?version_no=${script.version_no}`,
    undefined,20000,'DELETE');
   if(result.knowledge_id!==id||result.deleted!==true)throw new Error('业务库未确认删除结果');
   setScripts(current=>current.filter(item=>item.knowledge_id!==id));
   try{
    const page=await api<KnowledgePage>(personalListPath);
    setScripts(page.items.filter(item=>item.knowledge_id!==id));
    setLoadError(page.items.some(item=>item.knowledge_id===id)
     ?'业务库已确认删除，但列表暂未更新。请稍后重新打开。':'');
   }catch{setLoadError('话术已删除，列表暂时无法刷新。');}
  }catch(reason){
   try{
    const page=await api<KnowledgePage>(personalListPath);
    setScripts(page.items);
    if(!page.items.some(item=>item.knowledge_id===id)){
     setLoadError('这条话术已从业务库移除。');
     return;
    }
   }catch{/* 保留原列表，并显示删除错误。 */}
   setSaveError(reason instanceof Error?reason.message:'删除失败，请稍后重试。');
  }finally{setDeletingId(null);}
 }

 return <>
  <div className="personal-script-actions">
   <Typography.Text type="secondary">仅本人可见 · 保存到业务资料库</Typography.Text>
   <Button type="primary" icon={<PlusOutlined/>} disabled={loading}
    onClick={()=>{setSaveError('');setOpen(true);}}>新增话术</Button>
  </div>
  {loading?<Card loading size="small"/>:scripts.map(script=><Card key={script.knowledge_id} size="small" title={script.title}
   extra={<Popconfirm title="删除这条个人话术？" description="删除后将从业务资料库中移除。"
    okText="删除" cancelText="取消" okButtonProps={{danger:true,loading:deletingId===script.knowledge_id}}
    onConfirm={()=>void deleteScript(script)}>
    <Button type="text" danger icon={<DeleteOutlined/>} disabled={deletingId!==null}
     aria-label={`删除话术：${script.title}`}/>
   </Popconfirm>}>
   <Typography.Paragraph style={{whiteSpace:'pre-wrap'}}>{script.content}</Typography.Paragraph>
   {onUse&&<Button onClick={()=>onUse(script.content)}>填入消息框</Button>}
  </Card>)}
  {legacyScripts.filter(script=>!scripts.some(saved=>saved.title===script.title&&saved.content===script.content)).map(script=><Card key={script.id} size="small" title={script.title}>
   <Typography.Paragraph style={{whiteSpace:'pre-wrap'}}>{script.content}</Typography.Paragraph>
   <div className="personal-script-actions">
    {onUse&&<Button onClick={()=>onUse(script.content)}>填入消息框</Button>}
    <Button disabled={loading} loading={migratingId===script.id}
     onClick={()=>void migrateScript(script)}>保存到业务库</Button>
   </div>
  </Card>)}
  {!loading&&!scripts.length&&!legacyScripts.length&&!loadError&&<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无个人话术"/>}
  <Modal open={open} title="新增个人话术" okText="保存" cancelText="取消" zIndex={1100}
   confirmLoading={saving} okButtonProps={{disabled:!title.trim()||!content.trim()}}
   onOk={()=>void addScript()} onCancel={()=>{if(!saving){setOpen(false);setSaveError('');}}} destroyOnHidden>
   <div className="form-field"><label htmlFor="personal-script-title">话术标题</label>
    <Input id="personal-script-title" autoFocus value={title} maxLength={128} showCount
     placeholder="例如：确认补货需求" onChange={event=>setTitle(event.target.value)}/></div>
   <div className="form-field"><label htmlFor="personal-script-content">话术正文</label>
    <Input.TextArea id="personal-script-content" value={content} maxLength={20000} showCount
     autoSize={{minRows:5,maxRows:8}} placeholder="输入可发送给客户的话术"
     onChange={event=>setContent(event.target.value)}/></div>
  </Modal>
 </>;
}

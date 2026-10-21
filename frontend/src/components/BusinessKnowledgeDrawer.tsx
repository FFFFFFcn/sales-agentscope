import {useEffect,useState,type ReactNode} from 'react';
import {Alert,Button,Card,Space,Typography} from 'antd';
import {api} from '../api';
import {useErrorMessage} from '../useErrorMessage';
import PersonalScripts from './PersonalScripts';

type KnowledgeItem={
 knowledge_id:string;title:string;content:string|null;media_type:number;
 file_url:string|null;script_type_name:string|null;stage_code:string|null;
 visibility:'PERSONAL'|'ENTERPRISE';
};
type KnowledgePage={source_kind:'business_api';items:KnowledgeItem[];total:number};

export default function BusinessKnowledgeDrawer({type,onUse,fallback,fallbackMode='mock'}:{
 type:1|2;onUse?:(text:string)=>void;fallback:ReactNode;fallbackMode?:'mock'|'empty';
}){
 const [page,setPage]=useState<KnowledgePage|null>(null);
 const [error,setError]=useState('');
 useErrorMessage(error,'业务资料读取失败');
 const [loading,setLoading]=useState(true);
 const [selectedCategory,setSelectedCategory]=useState('');
 useEffect(()=>{
  let active=true;
  setLoading(true);
  const query=new URLSearchParams({type:String(type)});
  api<KnowledgePage>(`/business/knowledge?${query}`)
   .then(value=>{if(active){setPage(value);setError('');}})
   .catch(reason=>{if(active){setPage(null);setError(reason.message);}})
   .finally(()=>{if(active)setLoading(false);});
  return()=>{active=false;};
 },[type]);
 const items=page?.items||[];
 const categoryOf=(item:KnowledgeItem)=>item.script_type_name?.trim()||'未分类';
 const enterpriseItems=items.filter(item=>item.visibility!=='PERSONAL');
 const categories=type===1?[...new Set([...enterpriseItems.map(categoryOf),'个人话术'])]:[];
 const activeCategory=categories.includes(selectedCategory)?selectedCategory:categories[0];
 const visibleItems=type===1
  ?enterpriseItems.filter(item=>categoryOf(item)===activeCategory):items;
 if(loading)return <Card loading size="small"/>;
 if(error||!items.length)return <>
  {type===1&&<Space wrap role="group" aria-label="话术分类" style={{marginBottom:12}}>
   <Button size="small" type={selectedCategory==='个人话术'?'default':'primary'}
    aria-pressed={selectedCategory!=='个人话术'} onClick={()=>setSelectedCategory('')}>话术建议</Button>
   <Button size="small" type={selectedCategory==='个人话术'?'primary':'default'}
    aria-pressed={selectedCategory==='个人话术'} onClick={()=>setSelectedCategory('个人话术')}>个人话术</Button>
  </Space>}
  {selectedCategory==='个人话术'&&type===1?<div className="demo-drawer"><PersonalScripts onUse={onUse}/></div>:<>
   {!error&&<Alert type="warning" showIcon style={{marginBottom:16}}
    title={type===2?'暂无产品资料':'暂无话术建议'}
    description={fallbackMode==='mock'?'以下展示本地示例。':undefined}/>}
   {fallback}
  </>}
 </>;
 return <div className="demo-drawer">
  {type===1&&<Space wrap role="group" aria-label="话术分类">
   {categories.map(category=><Button key={category} size="small"
    type={activeCategory===category?'primary':'default'} aria-pressed={activeCategory===category}
    onClick={()=>setSelectedCategory(category)}>{category}</Button>)}
  </Space>}
  {activeCategory==='个人话术'&&<PersonalScripts onUse={onUse}/>}
  {visibleItems.map(item=><Card key={item.knowledge_id} size="small" title={item.title}>
   {item.content&&<Typography.Paragraph style={{whiteSpace:'pre-wrap'}}>{item.content}</Typography.Paragraph>}
   {item.file_url&&<Typography.Link href={item.file_url} target="_blank" rel="noopener noreferrer">查看资料文件</Typography.Link>}
   {type===1&&item.content&&onUse&&<div style={{marginTop:12}}><Button onClick={()=>onUse(item.content!)}>填入消息框</Button></div>}
  </Card>)}
 </div>;
}

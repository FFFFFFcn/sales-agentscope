import {useEffect,useState} from 'react';
import {Button,Tooltip} from 'antd';
import {PlusOutlined} from '@ant-design/icons';

/** Briefly point to the create entry each time the page opens. */
export default function CreateCustomerEntry({createOpen,onCreate}:{createOpen:boolean;onCreate:()=>void}){
 const [open,setOpen]=useState(!createOpen);
 useEffect(()=>{
  const dismiss=()=>setOpen(false);
  const timer=window.setTimeout(dismiss,3000);
  document.addEventListener('pointerdown',dismiss,true);
  document.addEventListener('click',dismiss,true);
  return()=>{
   window.clearTimeout(timer);
   document.removeEventListener('pointerdown',dismiss,true);
   document.removeEventListener('click',dismiss,true);
  };
 },[]);
 useEffect(()=>{if(createOpen)setOpen(false);},[createOpen]);
 return <Tooltip title="点击 + 创建新客户" placement="right" open={open&&!createOpen} trigger={[]} destroyOnHidden>
  <Button type="text" aria-label="新建客户" icon={<PlusOutlined/>}
   onClick={()=>{setOpen(false);onCreate();}}/>
 </Tooltip>;
}

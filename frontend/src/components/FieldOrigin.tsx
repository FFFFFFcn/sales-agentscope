import type {ReactNode} from 'react';
import {Tooltip,useHoverHints} from './HoverHints';
import {fieldOriginRules,fieldValueCardinality} from './field-origin-rules';

type Props={path:string;value:unknown;children:ReactNode;className?:string};

function fieldType(value:unknown):string{
 if(value===null)return 'null';
 if(value===undefined)return 'undefined';
 if(Array.isArray(value))return 'array';
 return typeof value;
}

function fieldValue(value:unknown):string{
 if(value===undefined)return 'undefined（字段未返回）';
 const serialized=JSON.stringify(value,null,2);
 return serialized===undefined?String(value):serialized;
}

/** Preserve the API value beside a separately formatted display value. */
export default function FieldOrigin({path,value,children,className}:Props){
 const {enabled}=useHoverHints();
 return <Tooltip placement="top" trigger={['hover','focus']}
  styles={{root:{maxWidth:'min(480px, 85vw)'},container:{minWidth:300}}}
  title={<div className="field-origin-tooltip">
  <div><b>来源字段名</b><code>{path}</code></div>
  <div><b>字段类型</b><code>{fieldType(value)}</code></div>
  <div><b>取值数量</b><span>{fieldValueCardinality(path)}</span></div>
  <div><b>字段值</b><pre>{fieldValue(value)}</pre></div>
  <div><b>取值规则</b><span>{fieldOriginRules[path]||'直接展示来源字段；缺少值时使用页面占位提示。'}</span></div>
 </div>}>
  <span className={className?`field-origin ${className}`:'field-origin'} tabIndex={enabled?0:undefined} style={{cursor:enabled?'help':'inherit'}}>{children}</span>
 </Tooltip>;
}

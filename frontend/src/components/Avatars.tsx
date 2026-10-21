import {Avatar} from 'antd';
import {UserOutlined} from '@ant-design/icons';

export const asset=(path:string)=>`${import.meta.env.BASE_URL}${path}`;

/* 客户无头像时使用默认人像图标。 */
const placeholderAvatar={flexShrink:0,background:'#F5F5F5',color:'#81858d'};

export function CustomerAvatar({size=40,src,alt}:{size?:number;src?:string|null;alt?:string}){return <Avatar shape="circle" size={size} src={src||undefined} alt={alt} style={placeholderAvatar} icon={<UserOutlined/>}/>;}
export function StaffAvatar({size=34}:{size?:number}){return <Avatar shape="circle" size={size} src={asset('avatars/sales.png')} alt="销售头像" style={{flexShrink:0}} icon={<UserOutlined/>}/>;}

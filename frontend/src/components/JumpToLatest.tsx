import {Button} from 'antd';
import {DoubleRightOutlined} from '@ant-design/icons';
import './jump-to-latest.css';

export default function JumpToLatest({visible,onClick}:{visible:boolean;onClick:()=>void}){
 if(!visible)return null;
 return <Button className="jump-to-latest" color="primary" variant="outlined" onClick={onClick}
  icon={<DoubleRightOutlined rotate={90} aria-hidden="true"/>}>跳转到最新消息</Button>;
}

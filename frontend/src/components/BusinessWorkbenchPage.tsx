import {useEffect,useState,type CSSProperties} from 'react';
import {Divider,Flex,Layout,Typography,theme} from 'antd';
import {BankOutlined,UserOutlined} from '@ant-design/icons';
import {api,type Organization} from '../api';
import {useErrorMessage} from '../useErrorMessage';
import BusinessConnectionModal from './BusinessConnectionModal';
import HarnessModelsModal from './HarnessModelsModal';
import BusinessPreview from './BusinessPreview';
import {HoverHintsToggle} from './HoverHints';
import FieldOrigin from './FieldOrigin';
import '../workbench-borders.css';

const {Text,Title}=Typography;

/** The LAN sales desk reads only the business conversation and business panel. */
export default function BusinessWorkbenchPage(){
 const {token}=theme.useToken();
 const borderVariables={
  '--workbench-border':`${token.lineWidth}px ${token.lineType} ${token.colorBorder}`,
  '--workbench-border-color':token.colorBorder,
  '--workbench-border-radius':`${token.borderRadius}px`,
 } as CSSProperties;
 const [organization,setOrganization]=useState<Organization>();
 const [organizationError,setOrganizationError]=useState('');
 useErrorMessage(organization?.reason||'');
 useErrorMessage(organizationError,'组织信息读取失败');
 useEffect(()=>{
  let active=true;
  api<Organization>('/organization').then(value=>{if(active){setOrganization(value);setOrganizationError('');}})
   .catch(reason=>{if(active){setOrganization(undefined);setOrganizationError(reason instanceof Error?reason.message:'请稍后重试');}});
  return()=>{active=false;};
 },[]);
 return <Layout className="app-shell">
  <Layout.Header className="topbar business-workbench-topbar">
   <Flex align="center" gap={12}>
    <BusinessConnectionModal/>
    <Title level={4} style={{margin:0}}>AI销冠</Title><Divider vertical/>
    <HoverHintsToggle/>
   </Flex>
   <Flex align="center" gap={16}>
    {organization?.reason&&<Text type="secondary">组织信息待更新</Text>}
    <Text className="organization-identity"><BankOutlined aria-hidden="true"/><FieldOrigin path="organization.enterprise.name" value={organization?.enterprise?.name}>{organization?.enterprise?.name||'企业信息待读取'}</FieldOrigin></Text>
    <HarnessModelsModal><UserOutlined aria-hidden="true"/><FieldOrigin path="organization.employee.name" value={organization?.employee?.name}>{organization?.employee?.name||'员工信息待读取'}</FieldOrigin></HarnessModelsModal>
   </Flex>
  </Layout.Header>
  <Layout.Content className="business-workbench" style={borderVariables}><BusinessPreview strict/></Layout.Content>
 </Layout>;
}

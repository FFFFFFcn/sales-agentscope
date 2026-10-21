import {lazy,Suspense,useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {App as AntApp,ConfigProvider} from 'antd';
import zhCN from 'antd/locale/zh_CN';
import 'antd/dist/reset.css';
import './styles.css';
import './sales-panel.css';
import './desktop-layout.css';
import './sales-typography.css';
import './desktop-responsive.css';
import './integrated.css';
import './chat-page.css';
import './scrollbars.css';
import './field-origin.css';
import {installScrollbarVisibility} from './scrollbars';
import {HoverHintsProvider} from './components/HoverHints';
import BusinessChatPage from './components/BusinessChatPage';
import BusinessWorkbenchPage from './components/BusinessWorkbenchPage';

const ConcernTransitionDemo=lazy(()=>import('./components/ConcernTransitionDemo'));

function useHashRoute(){
 const [hash,setHash]=useState(location.hash);
 useEffect(()=>{const on=()=>setHash(location.hash);addEventListener('hashchange',on);return()=>removeEventListener('hashchange',on);},[]);
 return hash;
}
function LegacyRouteRedirect({to}:{to:string}){
 useEffect(()=>{location.hash=to;},[to]);
 return null;
}
function Root(){
 const route=useHashRoute();
 const concernDemo=route==='#/demo/concern-transition';
 useEffect(()=>{document.title=concernDemo?'客户顾虑更新演示':route.startsWith('#/chat')?'客户对话 - AI销冠':'销售工作台 - AI销冠';},[route,concernDemo]);
 if(concernDemo)return <Suspense fallback={null}><ConcernTransitionDemo/></Suspense>;
 if(route.startsWith('#/chat'))return <BusinessChatPage/>;
 return <BusinessWorkbenchPage/>;
}

const theme={token:{colorPrimary:'#1677ff',borderRadius:8,fontFamily:'"PingFang SC", "Microsoft YaHei", -apple-system, BlinkMacSystemFont, sans-serif',fontSize:13,colorBgLayout:'#f5f7fa'},components:{Layout:{headerBg:'#ffffff'},Card:{headerFontSizeSM:13},Descriptions:{itemPaddingBottom:12},Tabs:{horizontalItemGutter:22}}};
installScrollbarVisibility();
createRoot(document.getElementById('root')!).render(<ConfigProvider locale={zhCN} theme={theme}><AntApp><HoverHintsProvider><Root/></HoverHintsProvider></AntApp></ConfigProvider>);

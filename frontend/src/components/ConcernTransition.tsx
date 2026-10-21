import type {ReactNode} from 'react';
import UpdatingText from './UpdatingText';
import './concern-transition.css';

type Props={scope:string;value:string;ready:boolean;children:(text:string)=>ReactNode};

export default function ConcernTransition({scope,value,ready,children}:Props){
 return <UpdatingText scope={scope} value={value} ready={ready}>
  {(text,typing)=><div className="customer-concerns concern-transition" aria-live="polite" aria-atomic="true" aria-busy={typing}>
   <div className="concern-transition-content">{children(text)}</div>
  </div>}
 </UpdatingText>;
}

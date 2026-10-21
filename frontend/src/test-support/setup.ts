import {afterEach,vi} from 'vitest';
import {cleanup,configure} from '@testing-library/react';

afterEach(()=>cleanup());
configure({getElementError:message=>new Error(message||'DOM 查询未匹配')});
Object.defineProperty(window,'matchMedia',{writable:true,value:(query:string)=>({
 matches:false,media:query,onchange:null,addListener:vi.fn(),removeListener:vi.fn(),
 addEventListener:vi.fn(),removeEventListener:vi.fn(),dispatchEvent:vi.fn(),
})});
class TestResizeObserver {observe(){}unobserve(){}disconnect(){}}
vi.stubGlobal('ResizeObserver',TestResizeObserver);
Object.defineProperty(HTMLElement.prototype,'scrollIntoView',{configurable:true,value:vi.fn()});
Object.defineProperty(HTMLElement.prototype,'scrollTo',{configurable:true,value:vi.fn()});
const computed=window.getComputedStyle.bind(window);
window.getComputedStyle=element=>computed(element);

export class TestEventSource extends EventTarget {
 static instances:TestEventSource[]=[];
 url:string;readyState=1;closed=false;
 constructor(url:string){super();this.url=url;TestEventSource.instances.push(this);}
 close(){this.closed=true;this.readyState=2;}
 emit(type:string,data:unknown){this.dispatchEvent(new MessageEvent(type,{data:JSON.stringify(data)}));}
}
vi.stubGlobal('EventSource',TestEventSource);

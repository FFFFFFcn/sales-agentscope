import {afterEach,describe,it,expect,vi} from 'vitest';
import {api} from './api';
import {subscribeActivity} from './activity-events';
import {TestEventSource} from './test-support/setup';
import {imageRejectReason,readImageBase64,uploadFailureText,uploadImageFile,MAX_IMAGE_BYTES} from './image-drafts';
import {installScrollbarVisibility} from './scrollbars';
import {createUUID} from './uuid';

afterEach(()=>{vi.useRealTimers();vi.restoreAllMocks();});
const response=(value:unknown,ok=true,status=200)=>({ok,status,json:async()=>value}) as unknown as Response;
describe('浏览器请求和断线恢复',()=>{
 it('同源读写带正确方法、JSON与中止信号，删除不降级GET',async()=>{
  const fetch=vi.spyOn(globalThis,'fetch').mockResolvedValue(response({saved:true}));
  expect(await api('/customer/17')).toEqual({saved:true});
  expect(fetch).toHaveBeenLastCalledWith('/api/customer/17',expect.objectContaining({method:'GET',body:undefined}));
  await api('/customer/17',{name:'小林'},2000,'PATCH');
  expect(fetch).toHaveBeenLastCalledWith('/api/customer/17',expect.objectContaining({method:'PATCH',body:'{"name":"小林"}',headers:{'Content-Type':'application/json'}}));
  await api('/customer/17',undefined,2000,'DELETE');expect(fetch.mock.calls.at(-1)?.[1]?.method).toBe('DELETE');
 });
 it('错误正文、无效JSON、网络错误和超时均保留可核对状态',async()=>{
  const fetch=vi.spyOn(globalThis,'fetch');
  fetch.mockResolvedValueOnce(response({error:'无客户权限'},false,403));await expect(api('/restricted')).rejects.toThrow('无客户权限');
  fetch.mockResolvedValueOnce(response({},false,409));await expect(api('/conflict')).rejects.toThrow('409');
  fetch.mockResolvedValueOnce({ok:true,json:async()=>{throw Error('bad json');}} as unknown as Response);await expect(api('/bad-json')).rejects.toThrow('无法读取');
  fetch.mockRejectedValueOnce(new TypeError('offline'));await expect(api('/offline')).rejects.toThrow('正在重新连接');
  fetch.mockRejectedValueOnce(new DOMException('aborted','AbortError'));await expect(api('/timeout')).rejects.toThrow('状态待核实');
  fetch.mockRejectedValueOnce(new Error('provider error'));await expect(api('/provider')).rejects.toThrow('provider error');
 });
 it('SSE只接通知和匹配chatflow，重连和可见时回读，取消后停止通知',()=>{
  const activity=vi.fn(),progress=vi.fn();const stop=subscribeActivity(activity,progress);
  const source=TestEventSource.instances.at(-1)!;
  source.emit('activity',{customer_id:'17'});expect(activity).toHaveBeenLastCalledWith('17');
  source.emit('activity',{customer_id:17});expect(activity).toHaveBeenLastCalledWith(null);
  source.emit('activity',{customer_id:'17',kind:'emotion'});expect(activity).toHaveBeenLastCalledWith('17','emotion');
  source.emit('chatflow',{customer_id:'17',event:'workflow_started'});expect(progress).toHaveBeenCalledOnce();
  source.emit('chatflow',{customer_id:17,event:'workflow_started'});expect(progress).toHaveBeenCalledOnce();
  source.dispatchEvent(new MessageEvent('activity',{data:'invalid JSON'}));
  source.dispatchEvent(new MessageEvent('chatflow',{data:'invalid JSON'}));
  source.dispatchEvent(new Event('open'));expect(activity).toHaveBeenLastCalledWith(null);
  document.dispatchEvent(new Event('visibilitychange'));expect(activity).toHaveBeenLastCalledWith(null);
  stop();const count=activity.mock.calls.length;source.emit('activity',{customer_id:'18'});expect(activity).toHaveBeenCalledTimes(count);expect(source.closed).toBe(true);
 });
});
describe('图片上传和本地浏览器基础能力',()=>{
 it('图片格式和大小限制与实际base64上传一致，保留客户ID编码',async()=>{
  const file=new File(['picture'],'photo.png',{type:'image/png'});
  expect(imageRejectReason(file)).toBe('');expect(imageRejectReason(new File([''],'photo.JPG'))).toBe('');
  expect(imageRejectReason(new File(['x'],'other.pdf',{type:'application/pdf'}))).toContain('请选择');
  const huge=new File(['x'],'big.png',{type:'image/png'});Object.defineProperty(huge,'size',{value:MAX_IMAGE_BYTES+1});expect(imageRejectReason(huge)).toContain('10 MB');
  expect(await readImageBase64(file)).toBe(btoa('picture'));
  const image={id:'img1',url:'/image.png'};const fetch=vi.spyOn(globalThis,'fetch').mockResolvedValue(response({image}));
  expect(await uploadImageFile('customer/17',file)).toEqual(image);
  expect(fetch).toHaveBeenCalledWith('/api/customers/customer%2F17/images',expect.objectContaining({body:JSON.stringify({name:'photo.png',data_base64:btoa('picture')})}));
  await expect(uploadImageFile('',file)).rejects.toThrow('先选择客户');
  expect(uploadFailureText(file,new Error('请求超时，状态待核实'))).toContain('上传超时');
  expect(uploadFailureText(file,new Error('权限不足'))).toContain('权限不足');expect(uploadFailureText(file,'unknown')).toContain('unknown');
 });
 it('滚动条只在对应区域悬停或滚动时出现，活动延后隐藏',()=>{
  vi.useFakeTimers();installScrollbarVisibility();
  const area=document.createElement('div');area.className='messages';const child=document.createElement('span');area.append(child);document.body.append(area);
  child.dispatchEvent(new MouseEvent('pointerover',{bubbles:true}));expect(area.classList.contains('is-hovered')).toBe(true);
  child.dispatchEvent(new MouseEvent('pointerout',{bubbles:true,relatedTarget:area}));expect(area.classList.contains('is-hovered')).toBe(true);
  child.dispatchEvent(new MouseEvent('pointerout',{bubbles:true,relatedTarget:document.body}));expect(area.classList.contains('is-hovered')).toBe(false);
  child.dispatchEvent(new Event('scroll'));expect(area.classList.contains('is-scrolling')).toBe(false);
  area.dispatchEvent(new Event('scroll'));vi.advanceTimersByTime(500);area.dispatchEvent(new Event('scroll'));vi.advanceTimersByTime(500);expect(area.classList.contains('is-scrolling')).toBe(true);
  vi.advanceTimersByTime(400);expect(area.classList.contains('is-scrolling')).toBe(false);area.remove();
 });
 it('UUID在安全域和只支持getRandomValues的LAN环境都有效',()=>{
  const original=globalThis.crypto.randomUUID;
  Object.defineProperty(globalThis.crypto,'randomUUID',{configurable:true,value:()=> 'provided-uuid'});expect(createUUID()).toBe('provided-uuid');
  Object.defineProperty(globalThis.crypto,'randomUUID',{configurable:true,value:undefined});expect(createUUID()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  Object.defineProperty(globalThis.crypto,'randomUUID',{configurable:true,value:original});
 });
});

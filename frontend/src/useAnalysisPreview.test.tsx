import {act,cleanup,renderHook} from '@testing-library/react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {useAnalysisPreview} from './useAnalysisPreview';
import type {PreviewEnvelope} from './analysis-preview';
const mocks=vi.hoisted(()=>({api:vi.fn(),listeners:new Set<(id:string|null,kind?:string)=>void>()}));
vi.mock('./api',()=>({api:mocks.api}));
vi.mock('./activity-events',()=>({subscribeActivity:vi.fn((listener:(id:string|null,kind?:string)=>void)=>{
 mocks.listeners.add(listener);return()=>mocks.listeners.delete(listener);
})}));
const envelope=(request:string,customer='17')=>({identity:{user_id:'2',enterprise_id:'5',connection_id:'business'},
 preview:{binding:{customer_id:customer,request_id:request,profile_id:'p',conversation_id:'c',through_message_key:'m',through_message_seq:1,target_id:'t',target_snapshot_key:'tk',control_version:1,business_control_version:1,analysis_revision:1},analysis:{intent:request},persistence_status:'saved',ready_at:'2026-10-16T08:00:00Z'}} as PreviewEnvelope);
function deferred<T>(){let resolve!:(v:T)=>void;const promise=new Promise<T>(yes=>{resolve=yes;});return {promise,resolve};}
async function flush(){await act(async()=>{await Promise.resolve();});}
function emit(){act(()=>{for(const listener of mocks.listeners)listener('17','analysis_ready');});}
beforeEach(()=>{mocks.api.mockReset();mocks.listeners.clear();vi.useFakeTimers();});
afterEach(()=>{cleanup();vi.useRealTimers();});
describe('independent analysis preview reads',()=>{
 it('shows a fast result while an ordinary snapshot is still pending',async()=>{
  const snapshot=deferred<unknown>(),fast=deferred<PreviewEnvelope>();
  mocks.api.mockImplementation((path:string)=>path.includes('analysis-preview')?fast.promise:snapshot.promise);
  let finished=false;mocks.api('/business/customers/17/snapshot?include_panel=true').then(()=>{finished=true;});
  const {result}=renderHook(()=>useAnalysisPreview('account','17',true));fast.resolve(envelope('ready'));await flush();
  expect(result.current?.preview?.binding.request_id).toBe('ready');expect(finished).toBe(false);
 });
 it('drops a late response after switching customers',async()=>{
  const old=deferred<PreviewEnvelope>(),current=deferred<PreviewEnvelope>();mocks.api.mockReturnValueOnce(old.promise).mockReturnValueOnce(current.promise);
  const {result,rerender}=renderHook(({id})=>useAnalysisPreview('account',id,true),{initialProps:{id:'17'}});
  rerender({id:'18'});current.resolve(envelope('new','18'));await flush();old.resolve(envelope('old'));await flush();
  expect(result.current?.preview?.binding.request_id).toBe('new');
 });
 it('coalesces in-flight events and serializes the follow-up read',async()=>{
  const first=deferred<PreviewEnvelope>(),second=deferred<PreviewEnvelope>();mocks.api.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
  const {result}=renderHook(()=>useAnalysisPreview('account','17',true));emit();emit();emit();expect(mocks.api).toHaveBeenCalledTimes(1);
  first.resolve(envelope('first'));await flush();expect(mocks.api).toHaveBeenCalledTimes(2);
  second.resolve(envelope('second'));await flush();expect(result.current?.preview?.binding.request_id).toBe('second');
 });
 it('clears the old preview on a cache miss',async()=>{
  mocks.api.mockResolvedValueOnce(envelope('old')).mockResolvedValueOnce({...envelope('unused'),preview:null});
  const {result}=renderHook(()=>useAnalysisPreview('account','17',true));await flush();emit();await flush();expect(result.current?.preview).toBeNull();
 });
 it('clears the old preview on a failed request',async()=>{
  mocks.api.mockResolvedValueOnce(envelope('old')).mockRejectedValueOnce(new Error('offline'));
  const {result}=renderHook(()=>useAnalysisPreview('account','17',true));await flush();emit();await flush();expect(result.current).toBeNull();
 });
 it('reads again on remount without restoring an old browser value',async()=>{
  mocks.api.mockResolvedValueOnce(envelope('before')).mockResolvedValueOnce(envelope('after'));
  const first=renderHook(()=>useAnalysisPreview('account','17',true));await flush();first.unmount();
  const next=renderHook(()=>useAnalysisPreview('account','17',true));expect(next.result.current).toBeNull();await flush();
  expect(mocks.api).toHaveBeenCalledTimes(2);expect(next.result.current?.preview?.binding.request_id).toBe('after');
 });
 it('updates lifecycle events during processing before any sales result exists',async()=>{
  const first={...envelope('initial'),preview:null,runtime:{phase:'processing',revision:1}};
  mocks.api.mockResolvedValueOnce(first).mockResolvedValue({...first,runtime:{phase:'processing',revision:2}});
  const {result,unmount}=renderHook(()=>useAnalysisPreview('account','17',true));await flush();
  act(()=>{for(const listener of mocks.listeners){listener('17','event_log');listener('17','event_log');}});
  await act(async()=>{await vi.advanceTimersByTimeAsync(100);});
  expect(mocks.api).toHaveBeenCalledTimes(2);expect(result.current?.runtime?.revision).toBe(2);
  unmount();await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});expect(mocks.api).toHaveBeenCalledTimes(2);
 });
});

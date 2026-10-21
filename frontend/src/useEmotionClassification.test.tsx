import {act,renderHook} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {api} from './api';
import {useEmotionClassification} from './useEmotionClassification';
import type {EmotionClassification,EmotionScope} from './emotion-display';
vi.mock('./api',()=>({api:vi.fn()}));
const scope:EmotionScope={customerId:'17',profileId:'p',conversationId:'c',latestCustomerKey:'k7',latestCustomerSeq:7,hasUnsequencedCustomerMessage:false};
const pending:EmotionClassification={schema_version:1,customer_id:'17',profile_id:'p',conversation_id:'c',request_id:'r',through_message_key:'k7',through_message_seq:7,task_status:'pending',result:null,persistence_status:'pending'};
afterEach(()=>{vi.useRealTimers();vi.clearAllMocks();Object.defineProperty(document,'hidden',{configurable:true,value:false});});
it('销售终态后仍每2秒读取情绪，分类完成即停止',async()=>{
 vi.useFakeTimers();vi.mocked(api).mockResolvedValueOnce({emotion_classification:pending}).mockResolvedValue({emotion_classification:{...pending,task_status:'completed',result:{status:'classified',primary_emotion:'joy'}}});
 const hook=renderHook(()=>useEmotionClassification(scope,0,true));
 await act(async()=>{});expect(hook.result.current?.task_status).toBe('pending');
 await act(()=>vi.advanceTimersByTimeAsync(2000));expect(hook.result.current?.result?.primary_emotion).toBe('joy');
 await act(()=>vi.advanceTimersByTimeAsync(10000));expect(api).toHaveBeenCalledTimes(2);
});
it('切换客户后拒绝晚到结果',async()=>{
 let resolve!:(value:unknown)=>void;
 vi.mocked(api).mockImplementationOnce(()=>new Promise(done=>{resolve=done;}) as ReturnType<typeof api>).mockResolvedValue({emotion_classification:null});
 const hook=renderHook(({current})=>useEmotionClassification(current,0,true),{initialProps:{current:scope}});
 hook.rerender({current:{...scope,customerId:'18',conversationId:'c18'}});
 await act(async()=>{resolve({emotion_classification:pending});});
 expect(hook.result.current).toBeNull();
});
it('持续 pending 有30次上限，隐藏暂停，恢复重新读取',async()=>{
 vi.useFakeTimers();vi.mocked(api).mockResolvedValue({emotion_classification:pending});
 renderHook(()=>useEmotionClassification(scope,0,true));await act(async()=>{});
 await act(()=>vi.advanceTimersByTimeAsync(60000));expect(api).toHaveBeenCalledTimes(30);
 Object.defineProperty(document,'hidden',{configurable:true,value:true});act(()=>document.dispatchEvent(new Event('visibilitychange')));
 await act(()=>vi.advanceTimersByTimeAsync(10000));expect(api).toHaveBeenCalledTimes(30);
 Object.defineProperty(document,'hidden',{configurable:true,value:false});await act(async()=>document.dispatchEvent(new Event('visibilitychange')));
 expect(api).toHaveBeenCalledTimes(31);
});

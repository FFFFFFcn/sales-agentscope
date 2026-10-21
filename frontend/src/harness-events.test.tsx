import {act,fireEvent,render,renderHook,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from './api';
import {eventIntervals,mergeHarnessEvents,replyElapsed,safeEventPayload,useHarnessEvents,type HarnessEventRow,type HarnessEventsPage} from './harness-events';
import SystemOperationLogModal from './components/SystemOperationLogModal';
import HarnessEventEntry from './components/HarnessEventEntry';
import {TestEventSource} from './test-support/setup';
vi.mock('./api',()=>({api:vi.fn()}));
const mock=vi.mocked(api);
const event=(seq:number,type='AGENT_START',customer_id='a'):HarnessEventRow=>({seq,id:`event-${seq}`,created_at:'2026-10-13T08:00:00Z',observed_at:'2026-10-13T08:00:00Z',source:'harness',type,request_id:'r1',customer_id,conversation_id:`c-${customer_id}`,payload:{}});
const page=(items:HarnessEventRow[]=[],extra:Partial<HarnessEventsPage>={}):HarnessEventsPage=>({customer_id:'a',conversation_id:'c-a',items,requests:[{request_id:'r1',created_at:'2026-10-13T08:00:00Z',completed_at:null,phase:'running',through_seq:items.at(-1)?.seq||0,event_count:items.length}],next_after_seq:items.at(-1)?.seq||0,has_more:false,total:items.length,history_available_from:'2026-10-13T07:00:00Z',...extra});
beforeEach(()=>{mock.mockReset();});
afterEach(()=>{vi.useRealTimers();});
describe('Harness event history',()=>{
 it('deduplicates pages by seq and keeps chronological order',()=>{
  expect(mergeHarnessEvents([event(2),event(1)],[event(2,'AGENT_END'),event(3)]).map(row=>[row.seq,row.type])).toEqual([[1,'AGENT_START'],[2,'AGENT_END'],[3,'AGENT_START']]);
 });
 it('loads all pages and pins continuation to the returned request',async()=>{
  mock.mockResolvedValueOnce(page([event(1)],{has_more:true,total:2})).mockResolvedValueOnce(page([event(1),event(2,'AGENT_END')],{total:2}));
  const {result}=renderHook(()=>useHarnessEvents(true,'a','c-a',''));
  await waitFor(()=>expect(result.current.items.length).toBe(2));
  expect(mock.mock.calls[0][0]).not.toContain('request_id');
  expect(mock.mock.calls[1][0]).toContain('request_id=r1');
  expect(mock.mock.calls[1][0]).toContain('after_seq=1');
  expect(result.current.items[1].type).toBe('AGENT_END');
 });
 it('ignores an old customer response after the scope changes',async()=>{
  let finish!:(value:HarnessEventsPage)=>void;
  mock.mockImplementationOnce(()=>new Promise(resolve=>{finish=resolve as typeof finish;}));
  const {result,rerender}=renderHook(({id})=>useHarnessEvents(true,id,`c-${id}`,''),{initialProps:{id:'a'}});
  mock.mockResolvedValueOnce(page([event(5,'AGENT_END','b')],{customer_id:'b',conversation_id:'c-b'}));
  rerender({id:'b'});
  await waitFor(()=>expect(result.current.items[0]?.customer_id).toBe('b'));
  await act(async()=>{finish(page([event(1)]));});
  expect(result.current.items.map(row=>row.customer_id)).toEqual(['b']);
 });
 it('reports read errors without treating them as an empty history',async()=>{
  mock.mockRejectedValueOnce(new Error('服务不可用'));
  render(<SystemOperationLogModal open onClose={()=>{}} customerId="a" conversationId="c-a" analysisStatus="" events={[]} report={null}/>);
  await screen.findByRole('alert');
  expect(screen.getByRole('alert').textContent).toContain('服务不可用');
  expect(screen.queryByText('该请求暂无已采集的事件')).toBeNull();
 });
 it('shows stored history, source labels and the exact hidden delta count',async()=>{
  mock.mockResolvedValue(page([event(1),event(2,'TEXT_BLOCK_DELTA'),{...event(3,'REPLY_PERSISTED'),source:'host'}]));
  render(<SystemOperationLogModal open onClose={()=>{}} customerId="a" conversationId="c-a" analysisStatus="" events={[]} report={null}/>);
  fireEvent.click(await screen.findByRole('radio',{name:'事件列表'}));
  await screen.findByText('AGENT_START');
  expect(screen.queryByText('TEXT_BLOCK_DELTA')).toBeNull();
  expect(screen.getByText(/已隐藏 1 条增量事件/)).toBeTruthy();
  expect(screen.getByText('Harness 事件')).toBeTruthy();
  expect(screen.getByText('应用事件')).toBeTruthy();
  fireEvent.click(screen.getByRole('checkbox',{name:'显示增量事件'}));
  expect(screen.getByText('TEXT_BLOCK_DELTA')).toBeTruthy();
  expect(screen.getByText(/已读取 3 条 · 显示 3 条/)).toBeTruthy();
 });
 it('defaults to flow nodes and switches to the full list without another request',async()=>{
  mock.mockResolvedValue(page([{...event(1,'REQUEST_ACCEPTED'),source:'host'},{...event(2,'EMOTION_STARTED'),source:'host'},
   {...event(3,'EMOTION_COMPLETED'),source:'host'},{...event(4,'BUSINESS_REPLY_SYNCED'),source:'host'}]));
  render(<SystemOperationLogModal open onClose={()=>{}} customerId="a" conversationId="c-a" analysisStatus="" events={[]} report={null}/>);
  await screen.findByRole('region',{name:'节点流转图'});
  expect((screen.getByRole('radio',{name:'流程分支'}) as HTMLInputElement).checked).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:/情绪分析/}));
  expect(screen.getByRole('region',{name:'节点事件详情'}).textContent).toContain('EMOTION_COMPLETED');
  fireEvent.click(screen.getByRole('button',{name:'返回流程'}));
  fireEvent.click(screen.getByRole('radio',{name:'事件列表'}));
  expect(screen.getByRole('region',{name:'事件列表'}).textContent).toContain('REQUEST_ACCEPTED');
  expect(mock).toHaveBeenCalledTimes(1);
 });
 it('updates open logs from real events and polling, and stops after close',async()=>{
  vi.useFakeTimers();mock.mockResolvedValue(page([event(1)]));
  const {result,rerender}=renderHook(({open})=>useHarnessEvents(open,'a','c-a',''),{initialProps:{open:false}});
  await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});
  expect(mock).not.toHaveBeenCalled();
  rerender({open:true});
  await act(async()=>{await vi.advanceTimersByTimeAsync(0);});
  expect(result.current.items).toHaveLength(1);
  mock.mockResolvedValue(page([event(1),event(2,'AGENT_END')]));
  const source=TestEventSource.instances.at(-1)!;
  act(()=>{source.emit('activity',{customer_id:'a',kind:'event_log'});source.emit('activity',{customer_id:'a',kind:'event_log'});});
  await act(async()=>{await vi.advanceTimersByTimeAsync(100);});
  expect(mock).toHaveBeenCalledTimes(2);
  expect(result.current.items).toHaveLength(2);
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000);});
  expect(mock).toHaveBeenCalledTimes(3);
  rerender({open:false});
  await act(async()=>{result.current.refresh();});
  await act(async()=>{await vi.advanceTimersByTimeAsync(6000);});
  expect(mock).toHaveBeenCalledTimes(3);
 });
 it('renders a truthful empty state when historical collection is unavailable',async()=>{
  mock.mockResolvedValue(page([],{requests:[],history_available_from:null}));
  render(<SystemOperationLogModal open onClose={()=>{}} customerId="a" conversationId="c-a" analysisStatus="" events={[]} report={null}/>);
  await screen.findByText('该请求暂无已采集的事件');
  expect(screen.getByText('启用采集后的事件可回读。')).toBeTruthy();
 });
 it('omits unsupported payload fields and reasoning deltas',()=>{
  const row={...event(1,'THINKING_BLOCK_DELTA'),payload:{delta:'private reasoning',api_key:'secret',usage:{tokens:12},payload_bytes:17}};
  expect(safeEventPayload(row)).toEqual({usage:{tokens:12},payload_bytes:17});
 });
 it('shows actual tool names and completion states without opening details',async()=>{
  mock.mockResolvedValue(page([{...event(1,'TOOL_RESULT_END'),payload:{tool_name:'memory_save',state:'SUCCESS'}}]));
  render(<SystemOperationLogModal open onClose={()=>{}} customerId="a" conversationId="c-a" analysisStatus="" events={[]} report={null}/>);
  fireEvent.click(await screen.findByRole('radio',{name:'事件列表'}));
  await screen.findByText('TOOL_RESULT_END');
  expect(screen.getByText('memory_save',{selector:'code'})).toBeTruthy();
  expect(screen.getByText('SUCCESS',{selector:'code'})).toBeTruthy();
 });
 it('switches request scope without reusing the prior request events',async()=>{
  mock.mockResolvedValueOnce(page([event(1)]));
  const {result,rerender}=renderHook(({requestId})=>useHarnessEvents(true,'a','c-a',requestId),{initialProps:{requestId:''}});
  await waitFor(()=>expect(result.current.items.length).toBe(1));
  mock.mockResolvedValueOnce(page([{...event(2,'AGENT_END'),request_id:'r2'}]));
  rerender({requestId:'r2'});
  await waitFor(()=>expect(result.current.items[0]?.request_id).toBe('r2'));
  expect(mock.mock.calls[1][0]).toContain('request_id=r2');
 });
});

describe('回复整体耗时',()=>{
 const request={request_id:'r1',created_at:'2026-10-13T08:00:00.000Z',completed_at:'2026-10-13T08:00:12.345Z',phase:'visible',through_seq:1,event_count:2};
 it('计算请求接收到同步完成的耗时，包含模型以外的处理时间',()=>{
  expect(replyElapsed(request,[event(1,'AGENT_END')])).toEqual({state:'complete',seconds:'12.3'});
 });
 it('保存草稿不算完成，等待同步期间持续计时',()=>{
  expect(replyElapsed({...request,phase:'syncing',completed_at:null},[event(1,'REPLY_PERSISTED')],Date.parse('2026-10-13T08:00:20Z'))).toEqual({state:'running',seconds:'20.0'});
 });
 it('失败、取消与不完整时间不会显示成功耗时',()=>{
  expect(replyElapsed({...request,phase:'review'},[])).toEqual({state:'failed',seconds:'12.3'});
  expect(replyElapsed({...request,phase:'cancelled',completed_at:null},[{...event(1,'RUN_CANCELLED'),created_at:'2026-10-13T08:00:03Z'}])).toEqual({state:'cancelled',seconds:'3.0'});
  expect(replyElapsed({...request,completed_at:null},[])).toEqual({state:'complete',seconds:null});
  expect(replyElapsed({...request,created_at:'invalid'},[])).toEqual({state:'complete',seconds:null});
 });
 it('在日志顶部显示已确认的整体耗时',async()=>{
  mock.mockResolvedValue(page([event(1,'REQUEST_ACCEPTED'),event(2,'BUSINESS_REPLY_SYNCED')],{requests:[request]}));
  render(<SystemOperationLogModal open onClose={()=>{}} customerId="a" conversationId="c-a" analysisStatus="" events={[]} report={null}/>);
  const status=await screen.findByRole('status',{name:'回复整体耗时'});
  expect(status.textContent).toContain('最新回复整体耗时12.3 秒');
  expect(status.textContent).toContain('请求接收 → 回复同步完成');
 });
 it('人工模式建议生成后停止计时，日志不称已同步客户',async()=>{
  const suggested={...request,phase:'suggested'};
  expect(replyElapsed(suggested,[event(1,'REPLY_SUGGESTED')])).toEqual({state:'complete',seconds:'12.3'});
  mock.mockResolvedValue(page([event(1,'REPLY_SUGGESTED')],{requests:[suggested]}));
  render(<SystemOperationLogModal open onClose={()=>{}} customerId="a" conversationId="c-a" analysisStatus="" events={[]} report={null}/>);
  const status=await screen.findByRole('status',{name:'建议生成耗时'});
  expect(status.textContent).toContain('请求接收 → 销售建议生成');
  expect(status.textContent).not.toContain('回复同步完成');
 });
 it('疾病操作使用已记录的终态和耗时，不把日志停留时间当作回复处理时间',()=>{
  const operation={...request,request_id:'disease-1',phase:'failed',completed_at:request.created_at};
  const failure={...event(1,'DISEASE_SAVE_FAILED'),source:'host' as const,request_id:'disease-1',payload:{duration_ms:240.5}};
  expect(replyElapsed(operation,[failure],Date.parse('2026-10-16T08:00:00Z'))).toEqual({state:'failed',seconds:'0.2',operation:'disease'});
  expect(replyElapsed({...operation,phase:'completed'},[{...failure,type:'DISEASE_SAVE_COMPLETED'}])).toEqual({state:'complete',seconds:'0.2',operation:'disease'});
  expect(replyElapsed(operation,[{...failure,payload:{}}])).toEqual({state:'failed',seconds:null,operation:'disease'});
  expect(replyElapsed(operation,[{...failure,payload:{duration_ms:-1}}])).toEqual({state:'failed',seconds:null,operation:'disease'});
 });
 it('分析请求中的疾病操作不覆盖原回复流程的状态与整体耗时',()=>{
  const failure={...event(3,'DISEASE_SAVE_FAILED'),source:'host' as const,payload:{duration_ms:240}};
  expect(replyElapsed(request,[event(1,'REQUEST_ACCEPTED'),event(2,'BUSINESS_REPLY_SYNCED'),failure])).toEqual({state:'complete',seconds:'12.3'});
 });
 it.each([['DISEASE_SAVE_FAILED','failed','保存失败'],['DISEASE_SAVE_COMPLETED','completed','保存完成']])('疾病操作 %s 在顶部显示保存终态，不显示回复处理中',async(type,phase,label)=>{
  const row={...event(1,type),source:'host' as const,request_id:'disease-1',payload:{duration_ms:240}};
  mock.mockResolvedValue(page([row],{requests:[{...request,request_id:'disease-1',phase,completed_at:request.created_at}]}));
  render(<SystemOperationLogModal open onClose={()=>{}} customerId="a" conversationId="c-a" analysisStatus="" events={[]} report={null}/>);
  const status=await screen.findByRole('status',{name:'疾病保存耗时'});
  expect(status.textContent).toContain(`${label} · 耗时 0.2 秒`);
  expect(status.textContent).not.toContain('回复');
  expect(status.textContent).not.toContain('处理中');
 });
});

describe('疾病操作日志详情',()=>{
 it('展开详情可见已脱敏错误、HTTP 状态和回读结果，保留其他字段过滤',async()=>{
  const row={...event(1,'DISEASE_SAVE_FAILED'),source:'host' as const,payload:{error:'疾病保存回读未确认原名称 [REDACTED]',http_status:502,readback_confirmed:false,duration_ms:240,secret:'hidden'}};
  expect(safeEventPayload(row)).toEqual({error:row.payload.error,http_status:502,readback_confirmed:false,duration_ms:240});
  expect(safeEventPayload({...row,type:'AGENT_END'})).toEqual({duration_ms:240});
  render(<HarnessEventEntry row={row}/>);
  fireEvent.click(screen.getByText('事件详情'));
  const detail=await screen.findByText((_,element)=>element?.tagName==='PRE'&&!!element.textContent?.includes('疾病保存回读未确认原名称'));
  expect(detail.textContent).toContain('"http_status": 502');
  expect(detail.textContent).toContain('"readback_confirmed": false');
  expect(detail.textContent).not.toContain('hidden');
 });
});

describe('相邻事件间隔',()=>{
 it('按同一请求的完整事件顺序计算，不受输入顺序和增量隐藏影响',()=>{
  const rows=[event(1),{...event(2,'TEXT_BLOCK_DELTA'),created_at:'2026-10-13T08:00:00.500Z'},
   {...event(3,'AGENT_END'),created_at:'2026-10-13T08:00:01.300Z'}];
  const intervals=eventIntervals([rows[2],rows[0],rows[1]]);
  expect(intervals.has(1)).toBe(false);
  expect(intervals.get(2)).toBe('距上一事件 0.5 秒');
  expect(intervals.get(3)).toBe('距上一事件 0.8 秒');
 });
 it('不跨请求配对，时间异常不显示负数或NaN',()=>{
  const intervals=eventIntervals([event(1),{...event(2),request_id:'r2'},
   {...event(3),created_at:'invalid'},event(4)]);
  expect(intervals.has(2)).toBe(false);
  expect(intervals.get(3)).toBe('距上一事件未知');
  expect(intervals.get(4)).toBe('距上一事件未知');
 });
 it('隐藏增量时仍显示真实上一事件间隔',async()=>{
  mock.mockResolvedValue(page([event(1),{...event(2,'TEXT_BLOCK_DELTA'),created_at:'2026-10-13T08:00:00.500Z'},
   {...event(3,'AGENT_END'),created_at:'2026-10-13T08:00:01.300Z'}]));
  render(<SystemOperationLogModal open onClose={()=>{}} customerId="a" conversationId="c-a" analysisStatus="" events={[]} report={null}/>);
  fireEvent.click(await screen.findByRole('radio',{name:'事件列表'}));
  await screen.findByText('距上一事件 0.8 秒');
  expect(screen.queryByText('距上一事件 0.5 秒')).toBeNull();
  fireEvent.click(screen.getByRole('checkbox',{name:'显示增量事件'}));
  expect(screen.getByText('距上一事件 0.5 秒')).toBeTruthy();
  expect(screen.getByText('距上一事件 0.8 秒')).toBeTruthy();
 });
});


describe('历史 Python 事件回填',()=>{
 it('按真实时间插入高序号事件，保留分页去重和相邻间隔',()=>{
  const rows=mergeHarnessEvents([event(1),{...event(2,'AGENT_END'),created_at:'2026-10-13T08:00:02.000Z'}],
   [{...event(100,'PYTHON_AGENT_COMPLETED'),source:'python',created_at:'2026-10-13T08:00:00.750Z'}]);
  expect(rows.map(row=>row.seq)).toEqual([1,100,2]);
  expect(eventIntervals(rows).get(100)).toBe('距上一事件 0.75 秒');
  expect(eventIntervals(rows).get(2)).toBe('距上一事件 1.25 秒');
  expect(safeEventPayload({...rows[1],payload:{node_id:'a',parent_event_id:'e2',node_kind:'agent',name:'reception_analysis',state:'completed',duration_ms:750,sop_id:'s',imported:true,secret:'hidden'}}))
   .toEqual({node_id:'a',parent_event_id:'e2',node_kind:'agent',name:'reception_analysis',state:'completed',duration_ms:750,sop_id:'s',imported:true});
 });
});

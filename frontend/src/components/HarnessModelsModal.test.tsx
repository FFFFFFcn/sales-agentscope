import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {api} from '../api';
import HarnessModelsModal from './HarnessModelsModal';
vi.mock('../api',()=>({api:vi.fn()}));
const request=vi.mocked(api);
const info={framework:'AgentScope Harness',version:'2.0.4',model:'deepseek:deepseek-v4-pro',analysis_model:'deepseek:deepseek-flash',base_url:'https://api.deepseek.com',
 key_configured:true,basic_info_agent:'basic-info-analyst',round_score_agent:'round-score-analyst',emotion_agent:'emotion-analyst',purchase_intent_agent:'purchase-intent-analyst',reply_pipeline:'emotion_then_purchase_intent_then_reply'};
const mount=()=>render(<HarnessModelsModal>许思宁</HarnessModelsModal>);
beforeEach(()=>{request.mockReset();});
it('点击姓名才读取当前模型，分别展示接待和分析模型且不提供编辑',async()=>{
 request.mockResolvedValue(info);mount();expect(request).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'查看 Agent 模型'}));
 await screen.findByText('情绪分析');
 const dialog=within(screen.getByRole('dialog'));
 expect(dialog.getAllByText(info.model)).toHaveLength(1);
 expect(dialog.getAllByText(info.analysis_model)).toHaveLength(4);
 expect(dialog.getByText('基本信息分析')).toBeTruthy();expect(dialog.getByText('轮次评分')).toBeTruthy();
 expect(dialog.getByText('接待回复')).toBeTruthy();expect(dialog.getByText('购买意向分析')).toBeTruthy();
 expect(dialog.getByText('已配置')).toBeTruthy();expect(dialog.queryByRole('textbox')).toBeNull();
 expect(request.mock.calls).toEqual([['/harness/info']]);
});
it('手动刷新读取最新模型',async()=>{
 request.mockResolvedValueOnce(info).mockResolvedValueOnce({...info,model:'deepseek:updated'});mount();
 fireEvent.click(screen.getByRole('button',{name:'查看 Agent 模型'}));await screen.findByText('情绪分析');
 await waitFor(()=>expect(screen.getByRole('button',{name:/刷\s*新/}).className).not.toContain('ant-btn-loading'));
 fireEvent.click(screen.getByRole('button',{name:/刷\s*新/}));
 await waitFor(()=>expect(screen.getAllByText('deepseek:updated')).toHaveLength(1));
 expect(screen.getAllByText(info.analysis_model)).toHaveLength(4);
 expect(request).toHaveBeenCalledTimes(2);
});
it('接口失败或信息缺失不回显虚构默认模型',async()=>{
 request.mockResolvedValue({});mount();
 fireEvent.click(screen.getByRole('button',{name:'查看 Agent 模型'}));
 expect((await screen.findByRole('alert')).textContent).toContain('未提供模型信息');
 expect(screen.queryByText(info.model)).toBeNull();
 await waitFor(()=>expect(screen.getByRole('button',{name:/刷\s*新/}).className).not.toContain('ant-btn-loading'));
 request.mockRejectedValueOnce(new Error('服务不可用'));
 fireEvent.click(screen.getByRole('button',{name:/刷\s*新/}));
 await waitFor(()=>expect(screen.getByRole('alert').textContent).toContain('服务不可用'));
});
it('关闭后忽略未完成请求的回读',async()=>{
 let finish!:(value:unknown)=>void;
 request.mockImplementation(()=>new Promise(resolve=>{finish=resolve;}));const view=mount();
 fireEvent.click(screen.getByRole('button',{name:'查看 Agent 模型'}));
 view.unmount();await act(async()=>finish(info));expect(request).toHaveBeenCalledTimes(1);
});

it('新增分析流程或缺少流程标识时仍显示实际返回的Agent',async()=>{
 request.mockResolvedValue({...info,reply_pipeline:'emotion_then_purchase_intent_then_dialogue_then_reply',concern_agent:'concern-analyst'});
 mount();fireEvent.click(screen.getByRole('button',{name:'查看 Agent 模型'}));
 await screen.findByText('客户状态与顾虑分析');
 expect(screen.getAllByText(info.model)).toHaveLength(1);
 expect(screen.getAllByText(info.analysis_model)).toHaveLength(5);
 expect(screen.getByText('concern-analyst')).toBeTruthy();
 expect(screen.queryByRole('alert')).toBeNull();
});
it('只有公共模型字段时保留已知模型信息',async()=>{
 request.mockResolvedValue({model:info.model});mount();
 fireEvent.click(screen.getByRole('button',{name:'查看 Agent 模型'}));
 await screen.findByText(info.model);expect(screen.queryByRole('alert')).toBeNull();
 expect(screen.queryByText('情绪分析')).toBeNull();
});

it('分析模型缺失时标记未提供，不使用接待模型代替',async()=>{
 request.mockResolvedValue({...info,analysis_model:undefined});mount();
 fireEvent.click(screen.getByRole('button',{name:'查看 Agent 模型'}));
 await screen.findByText('情绪分析');
 const dialog=within(screen.getByRole('dialog'));
 expect(dialog.getAllByText(info.model)).toHaveLength(1);
 expect(dialog.getAllByText('未提供')).toHaveLength(4);
});

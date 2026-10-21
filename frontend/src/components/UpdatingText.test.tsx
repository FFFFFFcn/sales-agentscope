import {it,expect,vi,afterEach} from 'vitest';
import {render,screen,act} from '@testing-library/react';
import UpdatingText,{ANALYSIS_FALLBACK_TEXT} from './UpdatingText';

const content=(text:string,typing:boolean)=><span data-testid="analysis-text" aria-busy={typing}>{text}</span>;
afterEach(()=>vi.useRealTimers());
it('尚无可展示结果时显示提示，首次有效结果直接替换提示',()=>{
 const view=render(<UpdatingText scope="customer-a" value="后端已有结果" ready={false}>{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').textContent).toBe(ANALYSIS_FALLBACK_TEXT);
 view.rerender(<UpdatingText scope="customer-a" value="后端已有结果" ready>{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').textContent).toBe('后端已有结果');
});
it('同一客户等待新分析时保留已展示文字，切换客户时显示提示',()=>{
 const view=render(<UpdatingText scope="customer-a" value="已展示结果" ready>{content}</UpdatingText>);
 view.rerender(<UpdatingText scope="customer-a" value="尚未核对的新结果" ready={false}>{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').textContent).toBe('已展示结果');
 view.rerender(<UpdatingText scope="customer-b" value="另一位客户的未确认结果" ready={false}>{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').textContent).toBe(ANALYSIS_FALLBACK_TEXT);
});
it('此前有效结果为空，后续结果被挡住时也显示提示',()=>{
 const view=render(<UpdatingText scope="customer-a" value="" ready>{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').textContent).toBe(ANALYSIS_FALLBACK_TEXT);
 view.rerender(<UpdatingText scope="customer-a" value="等待确认的结果" ready={false}>{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').textContent).toBe(ANALYSIS_FALLBACK_TEXT);
});
it('当前情绪可以使用平静作为默认值',()=>{
 render(<UpdatingText scope="customer-a" value="—" ready={false} fallback="平静">{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').textContent).toBe('平静');
});
it.each(['','  ','—','待了解','待补充','暂无建议','当前诉求暂无可执行销售动作'])('已完成分析的空值 %j 也使用统一提示，首个正文直接显示',value=>{
 const view=render(<UpdatingText scope="customer-a" value={value} ready>{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').textContent).toBe(ANALYSIS_FALLBACK_TEXT);
 view.rerender(<UpdatingText scope="customer-a" value="正常分析正文" ready>{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').textContent).toBe('正常分析正文');
 expect(screen.getByTestId('analysis-text').getAttribute('aria-busy')).toBe('false');
});
it('等待期间保持A轮，B轮可用后直接播放更新动画，期间不插入占位',async()=>{
 vi.useFakeTimers();
 const view=render(<UpdatingText scope="customer-a" value="A轮完整内容" ready>{content}</UpdatingText>);
 view.rerender(<UpdatingText scope="customer-a" value="B轮新的完整内容" ready={false}>{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').textContent).toBe('A轮完整内容');
 view.rerender(<UpdatingText scope="customer-a" value="B轮新的完整内容" ready>{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').getAttribute('aria-busy')).toBe('true');
 expect(screen.getByTestId('analysis-text').textContent).not.toContain(ANALYSIS_FALLBACK_TEXT);
 await act(async()=>{await vi.advanceTimersByTimeAsync(100);});
 expect(screen.getByTestId('analysis-text').textContent).toMatch(/^B轮/);
 expect(screen.getByTestId('analysis-text').textContent).not.toContain(ANALYSIS_FALLBACK_TEXT);
 await act(async()=>{await vi.advanceTimersByTimeAsync(500);});
 expect(screen.getByTestId('analysis-text').textContent).toBe('B轮新的完整内容');
 expect(screen.getByTestId('analysis-text').getAttribute('aria-busy')).toBe('false');
});
it('已确认的平静是正常结果，更新为其他情绪时继续播放动画',async()=>{
 vi.useFakeTimers();
 const view=render(<UpdatingText scope="customer-a" value="平静" ready fallback="平静">{content}</UpdatingText>);
 view.rerender(<UpdatingText scope="customer-a" value="愤怒" ready fallback="平静">{content}</UpdatingText>);
 expect(screen.getByTestId('analysis-text').getAttribute('aria-busy')).toBe('true');
 await act(async()=>{await vi.advanceTimersByTimeAsync(100);});
 expect(screen.getByTestId('analysis-text').textContent).toBe('愤怒');
 expect(screen.getByTestId('analysis-text').getAttribute('aria-busy')).toBe('false');
});

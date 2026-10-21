export const ANALYSIS_FALLBACK_TEXT='实时分析中...';

const emptyAnalysisLabels=new Set(['—','待了解','待补充','暂无建议','当前诉求暂无可执行销售动作']);

/** Normalize empty analysis fields, including placeholders returned by older APIs. */
export function analysisDisplayText(value:string|null|undefined,fallback=ANALYSIS_FALLBACK_TEXT):string{
 const text=value?.trim();
 return !text||emptyAnalysisLabels.has(text)?fallback:text;
}

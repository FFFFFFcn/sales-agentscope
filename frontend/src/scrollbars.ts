/* 滚动条显隐：滚动区域默认不显示滑块，指针进入或正在滚动时才出现（样式见 scrollbars.css）。
   悬停与滚动都用类名表达，是因为 Chrome 只在元素样式重算时重绘自定义滚动条，
   单纯 :hover 变化不会让 ::-webkit-scrollbar-thumb 重新上色。
   滚动事件不冒泡，所以在 document 捕获阶段监听，统一覆盖动态挂载的对话区、助手面板与调试区。 */

const SCROLL_AREAS = [
  '.customer-list',
  '.messages',
  '.work-summary-dialog .ant-modal-body',
  '.intel-scroll',
  '.dynamics-details',
  '.sales-ai-messages',
  '.debug-scroll',
  '.debug-raw pre',
  '.debug-block pre',
].join(',');

/* 惯性滚动会持续触发 scroll，每次触发都顺延隐藏时机。 */
const HIDE_DELAY = 900;

export function installScrollbarVisibility(): void {
  const timers = new WeakMap<Element, number>();

  const areaOf = (target: EventTarget | null) =>
    target instanceof Element ? target.closest(SCROLL_AREAS) : null;

  document.addEventListener('pointerover', event => {
    areaOf(event.target)?.classList.add('is-hovered');
  }, {capture: true, passive: true});

  document.addEventListener('pointerout', event => {
    const area = areaOf(event.target);
    const next = event.relatedTarget;
    if (!area || (next instanceof Node && area.contains(next))) return;
    area.classList.remove('is-hovered');
  }, {capture: true, passive: true});

  document.addEventListener('scroll', event => {
    const target = event.target;
    if (!(target instanceof Element) || !target.matches(SCROLL_AREAS)) return;
    target.classList.add('is-scrolling');
    const pending = timers.get(target);
    if (pending !== undefined) window.clearTimeout(pending);
    timers.set(target, window.setTimeout(() => {
      timers.delete(target);
      target.classList.remove('is-scrolling');
    }, HIDE_DELAY));
  }, {capture: true, passive: true});
}

import {act,renderHook,render,screen} from '@testing-library/react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {AI_TYPING_INTERVAL_MS,useAiComposerPlayback} from './useAiComposerPlayback';
import {displaySentences} from './display-sentences';
import DeliveredMessageContent from './components/DeliveredMessageContent';

const example='你好，看到你说膝盖痛，能先跟我说说具体是什么感觉吗？是酸痛、刺痛，还是伴随麻木僵硬？这种情况大概持续多久了，平时上下楼或者久坐久站会不会更明显？我帮你看看该怎么调理。';
const message=(id:string,seq:number,text:string,role='ai')=>({message_id:id,seq,content:text,role,message_type:1});
const advance=(ms:number)=>act(()=>{vi.advanceTimersByTime(ms);});
const finishFrame=()=>act(()=>{vi.advanceTimersToNextFrame();});
afterEach(()=>vi.useRealTimers());

describe('句子展示切分',()=>{
 it('原例4句且拼接还原原文，逗号和顿号保留',()=>{
  const parts=displaySentences(example);expect(parts).toEqual([
   '你好，看到你说膝盖痛，能先跟我说说具体是什么感觉吗？',
   '是酸痛、刺痛，还是伴随麻木僵硬？',
   '这种情况大概持续多久了，平时上下楼或者久坐久站会不会更明显？',
   '我帮你看看该怎么调理。']);expect(parts.join('')).toBe(example);
 });
 it('链接查询参数、小程序、连续标点、引号和无标点尾句无损',()=>{
  for(const text of ['详情 https://example.test/a?x=1!&y=2 看这里。再聊！',
   '#小程序://abc?x=1 了解吗？好的。', '他说“可以吗？！”然后回答。  ', '你好。尾句没有标点','你好，酸痛、刺痛','']){
   expect(displaySentences(text).join('')).toBe(text);
  }
  expect(displaySentences('看 https://example.test/a?x=1!&y=2。下一句。')).toHaveLength(2);
  expect(displaySentences('好？！继续。')).toEqual(['好？！','继续。']);
 });
});

describe('AI 输入动画逐句展示',()=>{
 it('一条消息逐句展示；末字渲染后下一帧出现气泡，没有固定停留',()=>{
  vi.useFakeTimers();const history=[message('old',1,'历史')];
  const {result,rerender}=renderHook(({rows})=>useAiComposerPlayback('17',true,rows),{initialProps:{rows:history}});
  const reply=message('reply',2,'你好？好的。');const saved=structuredClone(reply);
  rerender({rows:[...history,reply]});expect(result.current.messages.map(row=>row.content)).toEqual(['历史']);
  advance(AI_TYPING_INTERVAL_MS-1);expect(result.current.text).toBe('');expect(result.current.messages).toHaveLength(1);
  advance(1);expect(result.current.text).toBe('你');
  advance(AI_TYPING_INTERVAL_MS-1);expect(result.current.text).toBe('你');
  advance(1);expect(result.current.text).toBe('你好');
  advance(AI_TYPING_INTERVAL_MS);expect(result.current.text).toBe('你好？');
  expect(result.current.messages.map(row=>row.content)).toEqual(['历史']);
  finishFrame();expect(result.current.messages.map(row=>row.content)).toEqual(['历史','你好？']);
  expect(result.current.text).toBe('');advance(AI_TYPING_INTERVAL_MS);expect(result.current.text).toBe('好');
  advance(2*AI_TYPING_INTERVAL_MS);expect(result.current.text).toBe('好的。');finishFrame();
  expect(result.current.messages.map(row=>row.content)).toEqual(['历史','你好？','好的。']);
  expect(result.current.messages.slice(1).map(row=>row.message_id)).toEqual(['reply','reply']);
  expect(new Set(result.current.messages.map(row=>row.display_key)).size).toBe(3);
  expect(reply).toEqual(saved);expect(result.current.playing).toBe(false);expect(vi.getTimerCount()).toBe(0);
  rerender({rows:structuredClone([...history,reply])});advance(5000);
  expect(result.current.messages).toHaveLength(3);expect(vi.getTimerCount()).toBe(0);
 });
 it('长句耗时按字符数变化，原例依次4句且历史和刷新不重播',()=>{
  vi.useFakeTimers();const {result,rerender,unmount}=renderHook(({rows})=>useAiComposerPlayback('17',true,rows),
   {initialProps:{rows:[message('old',1,'历史')]}});
  const reply=message('reply',2,example);rerender({rows:[message('old',1,'历史'),reply]});
  const parts=displaySentences(example);
  parts.forEach((part,index)=>{
   advance((Array.from(part).length-1)*AI_TYPING_INTERVAL_MS);
   expect(result.current.messages).toHaveLength(index+1);
   advance(AI_TYPING_INTERVAL_MS);expect(result.current.text).toBe(part);finishFrame();
   expect(result.current.messages).toHaveLength(index+2);
  });
  unmount();expect(vi.getTimerCount()).toBe(0);
  const refreshed=renderHook(()=>useAiComposerPlayback('17',true,[reply]));
  expect(refreshed.result.current.messages.map(row=>row.content)).toEqual(parts);
  expect(refreshed.result.current.playing).toBe(false);expect(vi.getTimerCount()).toBe(0);
 });
 it('切客户、人工接待和卸载清理动画，交还AI不重播已显示记录',()=>{
  vi.useFakeTimers();const initial=[message('old',1,'历史')];
  const {result,rerender,unmount}=renderHook(({scope,enabled,rows})=>useAiComposerPlayback(scope,enabled,rows),
   {initialProps:{scope:'17',enabled:true,rows:initial}});
  const rows=[...initial,message('new',2,'你好。继续。')];rerender({scope:'17',enabled:true,rows});
  advance(AI_TYPING_INTERVAL_MS);expect(result.current.text).toBe('你');
  rerender({scope:'17',enabled:false,rows});expect(result.current.text).toBe('');
  expect(result.current.messages.map(row=>row.content)).toEqual(['历史','你好。','继续。']);expect(vi.getTimerCount()).toBe(0);
  rerender({scope:'17',enabled:true,rows});expect(result.current.playing).toBe(false);
  rerender({scope:'17',enabled:true,rows:[...rows,message('another',3,'新句。')]});advance(3*AI_TYPING_INTERVAL_MS);
  expect(result.current.text).toBe('新句。');
  rerender({scope:'18',enabled:true,rows:[message('other',1,'另一客户。')]});
  expect(result.current.text).toBe('');expect(result.current.messages[0].message_id).toBe('other');
  expect(vi.getTimerCount()).toBe(0);unmount();expect(vi.getTimerCount()).toBe(0);
 });
 it('客户消息、欢迎语、资源和服务器逐句投递保持原显示，加载更早历史不动画',()=>{
  vi.useFakeTimers();const history=[message('old',4,'历史。')];
  type Row=ReturnType<typeof message>&{is_welcome?:boolean;delivery_part?:{part_id:string;type:'chat'|'content';text?:string;body?:string;streaming_delivery?:boolean}};
  const {result,rerender}=renderHook(({rows}:{rows:Row[]})=>useAiComposerPlayback('17',true,rows),{initialProps:{rows:history as Row[]}});
  const immediate:Row[]=[message('customer',5,'客户。补充。','customer'),{...message('welcome',6,'欢迎。你好。'),is_welcome:true},
   {...message('stream',7,'发送。'),delivery_part:{part_id:'r:1',type:'chat',text:'发送。',streaming_delivery:true}},
   {...message('content',8,'资源。内容。'),delivery_part:{part_id:'r:2',type:'content',body:'资源。内容。'}}];
  rerender({rows:[message('older',2,'更早。历史。'),...history,...immediate]});
  expect(result.current.messages.slice(-4)).toEqual(immediate);
  expect(result.current.messages.slice(0,2).map(row=>row.content)).toEqual(['更早。','历史。']);
  expect(result.current.playing).toBe(false);expect(vi.getTimerCount()).toBe(0);
 });
 it('句间换行不制造空白气泡，复制正文保留原文空白',()=>{
  vi.useFakeTimers();const body='第一句。\n\n第二句。';
  const {result,rerender}=renderHook(({rows})=>useAiComposerPlayback('17',true,rows),{initialProps:{rows:[] as ReturnType<typeof message>[]}});
  rerender({rows:[message('reply',1,body)]});advance(4*AI_TYPING_INTERVAL_MS);finishFrame();
  advance(AI_TYPING_INTERVAL_MS);expect(result.current.text).toBe('第');advance(3*AI_TYPING_INTERVAL_MS);finishFrame();
  const parts=result.current.messages;expect(parts.map(row=>row.content).join('')).toBe(body);
  const rendered=render(<DeliveredMessageContent content={parts[1].content} sentence/>);
  expect(rendered.container.textContent).toBe('第二句。');
 });
 it('渲染的输入末字和每个气泡保留标点，原文业务对象不变',()=>{
  vi.useFakeTimers();
  function View({rows}:{rows:ReturnType<typeof message>[]}){
   const playback=useAiComposerPlayback('17',true,rows);
   return <><div data-testid="input">{playback.text}</div>{playback.messages.map(row=>
    <div data-testid="bubble" key={row.display_key||row.message_id}><DeliveredMessageContent content={row.content}/></div>)}</>;
  }
  const view=render(<View rows={[]}/>);view.rerender(<View rows={[message('reply',1,'你好。继续？')]}/>);
  advance(3*AI_TYPING_INTERVAL_MS);expect(screen.getByTestId('input').textContent).toBe('你好。');expect(screen.queryAllByTestId('bubble')).toHaveLength(0);
  finishFrame();expect(screen.getAllByTestId('bubble')[0].textContent).toBe('你好。');
  advance(3*AI_TYPING_INTERVAL_MS);finishFrame();expect(screen.getAllByTestId('bubble').map(node=>node.textContent)).toEqual(['你好。','继续？']);
 });
});

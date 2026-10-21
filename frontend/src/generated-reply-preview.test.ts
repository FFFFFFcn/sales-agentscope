import {describe,it,expect} from 'vitest';
import {visibleConversationMessages} from './generated-reply-preview';
const preview={message_id:'preview-r',role:'ai',seq:null,source_kind:'generated_reply_preview',preview_after_seq:5,content:'待发送正文'};
describe('正式会话消息投影',()=>{
 it('未发送草稿在当前轮、追加消息和刷新历史中都不进入聊天日志',()=>{
  const first={message_id:'customer5',role:'customer',seq:5};
  const next={message_id:'customer7',role:'customer',seq:7};
  for(const draft of [preview,{...preview,seq:6},{...preview,source_kind:'demo_local_visible'}])
   expect(visibleConversationMessages([first,draft,next])).toEqual([first,next]);
 });
 it('正式记录到达后只显示一份；同样正文的不同正式消息不按内容合并',()=>{
  const formal={message_id:'formal-r',role:'ai',seq:6,reply_preview_message_id:'preview-r',content:preview.content};
  const other={...formal,message_id:'formal-next',seq:8};
  expect(visibleConversationMessages([preview,formal,formal,other])).toEqual([formal,other]);
 });
 it('保留固定欢迎回执、正式人工消息以及原有正式记录',()=>{
  const welcome={message_id:'welcome',role:'ai',seq:null,source_kind:'frontend_welcome'};
  const opening={...welcome,message_id:'opening',source_kind:'local_agent_opening'};
  const serverWelcome={...welcome,message_id:'server-welcome',source_kind:'demo_local_visible',is_welcome:true};
  const human={message_id:'human',role:'human',seq:6};
  expect(visibleConversationMessages([welcome,opening,serverWelcome,human,preview])).toEqual([welcome,opening,serverWelcome,human]);
 });
});

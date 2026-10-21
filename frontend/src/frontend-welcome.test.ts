import {beforeEach,expect,it} from 'vitest';
import {cachedWelcome,rememberWelcome,welcomeMessage,welcomeText} from './frontend-welcome';
beforeEach(()=>localStorage.clear());
it('preserves the current source text, aliases and fallback',()=>{
 expect(welcomeText('SAILING')).toBe(welcomeText('赛灵引流'));
 expect(welcomeText('骨伤愈合剂')).toBe(welcomeText('赛灵引流'));
 expect(welcomeText('新渠道')).toBe('您好，很高兴为您服务。');
 expect(welcomeText('其他')).toBe('您好，很高兴为您服务。');
});
it('restores a stable single welcome for the correct customer across refreshes',()=>{
 const receipt={customer_id:'17',conversation_id:'29',request_id:'create-17',user_source:'SAILING',sent_at:'2026-10-04T00:00:00Z'};
 rememberWelcome(receipt);rememberWelcome(receipt);
 expect(cachedWelcome('18')).toBeUndefined();
 expect(welcomeMessage(cachedWelcome('17'))).toEqual(welcomeMessage(receipt));
 expect(welcomeMessage(receipt)).toHaveLength(1);
 expect(welcomeMessage(receipt)[0].is_welcome).toBe(true);
});

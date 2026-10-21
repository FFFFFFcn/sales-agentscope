import {beforeEach,expect,it,vi} from 'vitest';
import {api} from './api';
import {resumeScenarioWelcomes,scenarioWelcomes,sendScenarioWelcome} from './scenario-welcome';
vi.mock('./api',()=>({api:vi.fn()}));
const request=vi.mocked(api);
const created={customer_id:'17',conversation_id:'29'};
const body={request_id:'create-17',scenario:'repurchase',user_source:'其他'};
const receipt={message_id:'formal-welcome',conversation_id:'29',seq:1,status:'visible',source_kind:'business_api'};
beforeEach(()=>{localStorage.clear();request.mockReset();request.mockResolvedValue(receipt);});
it('selects each configured scenario and keeps first-consultation source text',()=>{
 expect(scenarioWelcomes.new('SAILING')).toContain('恒古骨伤愈合剂');
 expect(scenarioWelcomes.new('其他')).toBe(scenarioWelcomes.new('SAILING'));
 expect(scenarioWelcomes.new('其他')).toContain('✅疼痛多久了？有没有骨关节炎、腰突、骨折、类风湿这类问题？');
 expect(scenarioWelcomes.repurchase()).toBe(`您好！欢迎老朋友😊我是您的健康顾问。
看到您之前选购过咱们筋骨相关产品，想了解下您现在恢复得怎么样？
目前还有哪里不舒服吗？有没有继续在用产品？
我帮您看看是否需要续用，老客户有专属复购套餐。`);
 expect(scenarioWelcomes.outside_cycle()).toBe(scenarioWelcomes.repurchase());
});
it('submits the configured text once and keeps the formal receipt across repeated creation callbacks',async()=>{
 await sendScenarioWelcome('scope',created,body);
 await sendScenarioWelcome('scope',created,{...body,scenario:'new'});
 expect(request).toHaveBeenCalledTimes(1);
 expect(request).toHaveBeenCalledWith('/business/customers/17/welcome',{
  conversation_id:'29',client_message_id:'welcome-create-17',text:scenarioWelcomes.repurchase(),
 });
});
it('resumes the same frozen body only for its account after an uncertain send',async()=>{
 request.mockRejectedValueOnce(new Error('timeout'));
 await expect(sendScenarioWelcome('scope',created,body)).rejects.toThrow('timeout');
 await resumeScenarioWelcomes('other-account');expect(request).toHaveBeenCalledTimes(1);
 await resumeScenarioWelcomes('scope');expect(request).toHaveBeenCalledTimes(2);
 expect(request.mock.calls[1]).toEqual(request.mock.calls[0]);
});
it('does not mark a response for another conversation as sent',async()=>{
 request.mockResolvedValueOnce({...receipt,conversation_id:'wrong'});
 await expect(sendScenarioWelcome('scope',created,body)).rejects.toThrow('欢迎语回执未确认');
 await resumeScenarioWelcomes('scope');expect(request).toHaveBeenCalledTimes(2);
});
it('rejects local-only conversations before sending a formal business message',async()=>{
 await expect(sendScenarioWelcome('scope',{...created,customer_id:'harness-local'},body)).rejects.toThrow('本地会话');
 expect(request).not.toHaveBeenCalled();
});

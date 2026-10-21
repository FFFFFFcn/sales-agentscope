import {afterEach,expect,it,vi} from 'vitest';
import {api,APIError} from './api';
afterEach(()=>vi.unstubAllGlobals());
it('HTTP拒绝保留明确阶段及原请求身份，供创建恢复核对',async()=>{
 vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:false,status:400,json:async()=>({error:'日期不正确',code:'demo_create_validation',submission_stage:'not_submitted',request_id:'original'})}));
 const error=await api('/business/demo-customers',{request_id:'original'}).catch(reason=>reason);
 expect(error).toBeInstanceOf(APIError);expect(error).toMatchObject({message:'日期不正确',status:400,code:'demo_create_validation',submission_stage:'not_submitted',request_id:'original'});
});
it('响应损坏保持结果未知，不能推断请求尚未提交',async()=>{
 vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:false,status:400,json:async()=>{throw new SyntaxError('broken');}}));
 const error=await api('/business/demo-customers',{request_id:'original'}).catch(reason=>reason);
 expect(error).toBeInstanceOf(Error);expect(error).not.toHaveProperty('submission_stage');
});

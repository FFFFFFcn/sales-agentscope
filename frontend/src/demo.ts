/**
 * Modules kept from the visual prototype that have no backend source.
 * They never drive business assertions: filtering, scoring reads and read-back all
 * use backend fields only. Workbench modules carry a visible "本地演示" marker;
 * the customer chat page reads the same backend conversation and carries no marker.
 */
export const DEMO_LABEL='本地演示';
export type DemoModuleKey='unread'|'scripts'|'resources'|'assistant'|'profileEdit';
export const DEMO_MODULES:Record<DemoModuleKey,{title:string;reason:string}>={
 unread:{title:'未读角标',reason:'后端不保存已读状态，角标不参与筛选与业务判断'},
 scripts:{title:'话术建议',reason:'业务资料不可读时使用本地通用模板，只填入人工消息草稿'},
 resources:{title:'产品资料',reason:'资料为本地示例，库存与价格以业务系统为准'},
 assistant:{title:'对话 AI 助手',reason:'助手回答由本地规则生成，不调用模型'},
 profileEdit:{title:'档案编辑入口',reason:'档案由对话识别后提交，页面不直接改写'},
};
export function demoTag(key:DemoModuleKey){return `${DEMO_LABEL} · ${DEMO_MODULES[key].title}`;}

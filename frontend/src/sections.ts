/**
 * 面板区块的可见范围开关表（唯一入口）。
 *
 * - 开发态（`npm run dev`，5176）始终全部显示，方便排查。
 * - 构建产物由后端托管（8090）时，`hiddenInBuild: true` 的区块不渲染。
 * - 需要调整时只改对应条目的 hiddenInBuild，然后 `npm run build`。
 */
export const INTERNAL_SECTIONS={
 topbarLocalTag:{title:'顶栏「本地联调」标签',hiddenInBuild:true},
 topbarRefresh:{title:'顶栏刷新状态按钮',hiddenInBuild:true},
 topbarDifyLog:{title:'顶栏 Dify 日志入口',hiddenInBuild:true},
 unreadBadgeDemo:{title:'未读角标演示标签',hiddenInBuild:true},
 profileCard:{title:'客户画像',hiddenInBuild:false},
 stageProgress:{title:'阶段进度',hiddenInBuild:false},
 nextStage:{title:'距离下一阶段提示',hiddenInBuild:true},
 scoreEntry:{title:'当前分数与计分详情',hiddenInBuild:true},
 salesDynamics:{title:'销售实时动态',hiddenInBuild:false},
 receptionCard:{title:'接待卡',hiddenInBuild:false},
 opportunityRecords:{title:'购买机会与订单',hiddenInBuild:true},
 runObservability:{title:'业务记录与运行详情',hiddenInBuild:true},
} as const;
export type InternalSectionKey=keyof typeof INTERNAL_SECTIONS;

export function showInternalSection(key:InternalSectionKey,dev:boolean=import.meta.env.DEV):boolean{
 return dev||!INTERNAL_SECTIONS[key].hiddenInBuild;
}
/** 后端托管页当前不渲染的区块名称，用于说明与自检。 */
export function hiddenInBuildTitles():string[] {
 return (Object.keys(INTERNAL_SECTIONS) as InternalSectionKey[]).filter(key=>INTERNAL_SECTIONS[key].hiddenInBuild).map(key=>INTERNAL_SECTIONS[key].title);
}

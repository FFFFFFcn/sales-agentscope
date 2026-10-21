# 本轮分析、正文生成与独立保存

编排版本为 `full-sales-analysis-v7-reply-context`，回复执行版本为 `reply-execution-v1`，正文协议为 `plaintext-v1`。

## 执行顺序

1. 保存原客户消息及原请求身份，递增会话 `input_revision`。同一消息标识重复提交返回原回执，不创建新轮次。
2. 并行完成基础信息、情绪与原生 SOP 采集。基础信息和情绪分别尝试保存，失败仅记录该项结果。随后冻结当前业务资料；购买意向、顾虑和评分按既有依赖并行计算。
3. `ReplyContext` 汇总当前画像、五项分析、SOP、商品资料、完整历史与全部未答原消息。每项分析保留 `raw_text`、`value`、`projection_status` 和 `error`。结构投影失败时保留公开原文，未计算的评分不填零。
4. 汇总完成后，只调用一次纯文本回复 Agent。已有正文先保存为当前销售建议，然后独立尝试完整销售分析提交及回读。
5. 在同一会话的发送提交点核对输入版本、身份与当前接待权。AUTO 正式发送正文；HUMAN 保留销售建议。正式回执单独交给 SOP 记录实际交付。

分析线程池最多 8 个任务并发。每个原请求只执行一次正常回复生成，没有额外审核 Agent。模型等待在状态锁外；会话级协调器排序该会话的接收、模式变更和正式发送提交，不以跨客户全局 UI 锁包住发送等待。

## 当前因子与保存

| 因子 | 真实输入与结果 |
| --- | --- |
| 画像及基础信息 | 当前业务面板与本轮基础信息公开分析，保留来源 |
| 情绪、购买意向、顾虑 | 本轮公开原文、可用结构及解析状态 |
| 评分 | 本轮实际计算结果与证据；不可用时保留错误和原文 |
| SOP | 本轮采集原文、原生运行身份、可用投影与回复指导 |
| 原消息及商品 | 全部未答原消息身份、顺序、正式历史及当前商品资料 |

完整 `RealtimeSyncRequest` 仍为整体替换。`current_round_score`、阶段、意向、顾虑、行动建议和 `recommended_script` 均使用本轮结果；不能为完成提交复制历史分析。原消息、画像、目标与 CAS 绑定保持核验。`customer_states` 为 `[]`，`emotion_score`、`predicted_repurchase_rate`、`calibration_metadata` 为 `null`，不伪造尚未接入的指标。

上游分析写回绑定原客户消息水位，而 AI 正式发送会改变水位。因此完整分析保存尝试保持在正式发送之前，其成功不决定正文能否发送。基础信息、情绪、完整提交及独立回读异常分别记录。保存失败的当前建议仍由 `generated_reply` 提供给销售面板，不依赖上游旧 `recommended_script`。

## 正文与状态

客户正文来自模型公开文本，回复调用不传 `structured_schema`。内部信封带宿主 `binding`、`reply_result_version`、`reply_text` 和可选 `metadata`。格式、固定话术匹配、`asked_target`、内部状态和分析保存不裁决正文。应用层不截断长 AI 正文，发送层保留原文并以真实通道结果为准。

回复状态分别为 `processing`、`generating`、`ready`、`syncing`、`visible`、`suggested`、`superseded`、`failed`。对外 `reply_status` 映射为 analyzing、generating、ready、sending、sent、suggested、superseded、failed。保存状态独立存在。新链路不创建 review 任务；历史 review 保留只读，不能冻结新输入。

没有生成正文或发生实际模型、通道故障时，客户页不新增消息。没有承接语、时长替代回复和故障必达重试。创建积分初始化及 `ensureCreatedScoreReady` 的入口行为保持现状。

## 连续消息与 HUMAN

提交发送之前的新消息使旧未发布轮次成为 `superseded`。最新轮次重新计算相关分析，按顺序接入全部未答原消息，保留各自的 ID、seq、正文和时间。旧草稿及迟到结果保留在旧任务中，不得发布或覆盖当前销售建议。正式提交后正文冻结，新消息进入下一轮。

`panel_suggested_through_seq` 只描述销售建议覆盖范围；`customer_answered_through_seq` 仅由正式 AI 或人工消息推进。HUMAN 下持续更新销售面板，客户不收到 AI 建议。转回 AUTO 不补发历史建议。

客户聊天只使用正式消息记录及既有固定欢迎来源。生成预览、模型增量和销售建议不投影为客户消息，刷新、切换客户和 SSE 重放不能制造副本。

## SOP 实际交付

`delivered` 记录真实正文和回执，不根据 `pending_action` 记已问、已报价或已发入口。下一轮现有 SOP 分析同时读取 `delivered_advisor_messages` 并提取独立 `delivery_observations`，按来源和回执幂等更新交付账本，再应用客户事实并生成投影。销售建议不进入这些来源。

观察只能证明顾问实际说过什么，不能证明客户已接受套餐、下单、支付或完成退款。观察或历史补记失败只影响记账，不撤销已发正文，不重复发送，也不阻止本轮生成。

## 验证

`ReplyExecutionContractCheck` 验证真实 Harness 编排传给 Python 的完整上下文、raw 解析失败隔离、保存失败、HUMAN、输入合并、提交边界和真实故障。`ParallelSalesHarnessContractCheck` 验证两批分析重叠及整体替换；`ReplyPersistenceIsolationContractCheck` 验证长正文、保存 422、独立回读、幂等和通道故障。Python 原生 SDK 契约、前端全量测试、隔离模型及浏览器证据见 `outputs/agent-reply-refactor/`。这些证据不代表正式客户通道验收。

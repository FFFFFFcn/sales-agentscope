# 接待正文执行协议

版本：`reply-execution-v1`；分析编排：`full-sales-analysis-v7-reply-context`；Python 正文信封：`plaintext-v1`。

## 本轮输入

`ReplyContext.build` 是实际回复调用的输入组装器。`binding` 的客户、会话、请求、`input_revision`、`through_seq` 与原消息 ID 集合来自宿主。`unanswered_customer_messages` 保留每条原消息的正文、身份和顺序；`prior_messages` 保留正常对话角色，`original_prior_messages` 保留原正式记录。

`profile_snapshot`、`business_facts`、`catalog` 和 `sop` 提供当前已知资料及 SOP 采集、投影。`analyses` 包含 basic_info、emotion、purchase_intent、concern、round_score；每项同时包含公开 `raw_text`、可用 `value`、`projection_status` 和 `error`。Java 的投影状态为 available / unavailable，SOP 分析保留自己的 projected / failed 状态。分析推断与客户已确认事实分开标识。

基础信息与情绪保存分别尝试，之后完成购买意向、顾虑与评分。全部结果汇总后才调用回复 Agent。分析结构失败不能用旧值或零分冒充本轮结果，原始公开输出仍进入回复上下文。

## 正文信封

```json
{
  "reply_result_version": "plaintext-v1",
  "binding": {"scope": "host-owned", "conversation_id": "host-owned", "request_id": "host-owned"},
  "reply_text": "最终公开正文",
  "metadata": {"agent_state": null, "sop_observations": [], "reply_review": null, "errors": []}
}
```

模型只生成公开纯文本，不生成此宿主信封。正文调用没有 `structured_schema`、Literal 正文枚举或 asked_target 准入。空正文保持空值，宿主记真实 failed，不生成替代消息。Java 继续核对原生 engine、SDK、协议版本和宿主 binding。可选 SOP 状态无效时标记 `sop_state_usable=false`，不采纳该状态；已有正文继续执行。

整段公开正文仅为 `_text`、`response_text`、`reply_text` 或 `asked_target` 时，按内部字段占位符处理：正文置空，`metadata.errors` 记录 `reply_public_text/internal_field_placeholder`，原始 AgentState 保留供诊断。仅去除包裹字段的空白、引号和代码标记后做精确识别；正常句子中提及这些字段时保留全文。占位符不生成建议或正式客户消息，也不生成替代话术。

日志和生命周期桥接是独立观察。日志写入或观察器创建、消费失败，不得终止模型流或否决正文。

## 可选回复审查

`scripts/reply_review.py` 是 `reply` / `reply_prepared` 最终正文出口的实验模块。默认按 `config/reply-review.json` 启用，逐轮读取；`SALES_REPLY_REVIEW_ENABLED` 可覆盖。模块使用无历史状态的独立 `deepseek-flash` Agent，温度 `1.0`、关闭思考，接收同轮完整上下文、候选正文、原 binding 与表达规则。合格时保留候选原字符串，有必要时采用一次完整改写。指定固定全文保持原样，既有指引允许的尾句可调整。

审查结果仅更新最终公开正文及本轮回复 Agent 的公开 assistant 记忆，SOP、客户事实、binding、接待权与回执沿用原链路。审查最长 20 秒；超时、异常、无效改写或可选模块缺失时保留原回复。外层客户中断继续向上传播，旧任务不会因审查回退而重新发布。候选稿不提前展示；审查内部 JSON、理由和诊断不进入客户消息。

`metadata.reply_review` 记录版本、模型、温度、开关来源、耗时及 `passed` / `rewritten` / `disabled` / `skipped_empty` / `skipped_fixed_body` / `fallback`。改写时另存 `original_text` 与简短理由，供人工对照；原公开正文护栏同时适用于改写稿，异常时仍保留候选稿。真实模型效果由人工测试。开关和移除步骤见 [回复审查实验](reply-review-experiment.md)。

## 发布与建议

任务 phase 为 accepting、queued、processing、generating、ready、syncing、visible、suggested、superseded、failed；公开 `reply_status` 将 processing 映射为 analyzing、syncing 映射为 sending、visible 映射为 sent。新链路不创建审核等待阶段。

正文生成后，任务保存 `generated_reply` 并通知销售面板回读。该对象带 text、customer_id、conversation_id、request_id、input_revision、control_version、through_seq 和 covered_customer_message_ids。销售侧读取投影使用当前接待模式版本，另保留 generation_control_version；模式变化不能遮住仍属于当前输入的建议。它不是发送回执。

AUTO 在会话协调器内核对当前输入版本、身份与接待权后，冻结 sync_body 并标记 reply_publish_started，再使用原幂等发送标识提交。visible 必须有真实正式回执。HUMAN 保留 suggested 并持续更新面板；转回 AUTO 不重放历史建议。

完整分析保存及回读在发送前独立尝试一次，以保持原上游消息水位契约。analysis_persistence_status 与 sop_persistence_status 不决定正文发送资格。创建积分初始化入口保持现状。

## 未答输入与覆盖范围

新原消息使 input_revision 递增。同一消息标识重复提交不递增，不重跑已执行模型。发送提交前的新消息使旧未发布任务 superseded，最新轮次重新计算并带入全部未答原文；提交后的新消息进入下一轮，不能改动已提交正文。

panel_suggested_through_seq 仅表示销售建议覆盖。customer_answered_through_seq 来自正式发送绑定的 through_seq；AI 消息在历史中的 seq 不能替代其原输入覆盖范围。人工发送冻结提交时的客户消息水位；来源不明的历史回复不能用 seq-1 猜测覆盖，避免吞掉交错到达的原消息。

客户聊天只显示正式消息和既有固定欢迎来源，不显示 generated_reply、生成预览、模型增量或内部执行状态。

## SOP 交付账本

delivered 动作只登记实际 delivery_text 和 delivery_receipt。下一轮现有 SOP 分析在同一次调用中分别输出客户 updates 与顾问 delivery_observations；先按实际回执幂等应用交付观察，再应用客户事实并计算当前投影。

delivered_advisor_messages 只包含正式顾问正文及原回执引用。每项观察具有 message_id、seq、action、实际正文 evidence，以及适用的 question_target / package_id。来源必须匹配当前会话和原 SOP 运行；草稿、建议或 pending_action 不能推进交付里程碑。顾问说过的内容不能证明客户已接受、下单、付款或已退款。

交付账本字段采用默认值兼容旧持久状态，原 SOP 业务版本保持不变。观察或历史补记异常单独保留；已送达正文不撤销、不重复发送，新轮次继续执行。

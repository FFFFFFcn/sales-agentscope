# 意图与顾虑联合分析 Agent

用户于 2026-10-14 确认：一次联合分析意图和顾虑，再生成销售建议。采用一个 `concern-analyst`，同次调用输出三个职责分开的字段。此架构是实施选择，尚无联合/拆分对照评测，不宣称联合或拆分必然更准确。

## 当前本地版本

2026-10-15 按用户确认方案更新本地源码，提示版本为 `concern-joint-v4`。模型使用 `deepseek:deepseek-flash`，concern 专用 resolver 显式设置 `temperature=0.1`、`enableThinking(false)`，初始模型和 modelResolver 使用同一配置。此次源码修改不代表服务已加载；本次未重启或发布服务，未完成真实客户验收。v4 已完成独立改写合成模型检查18/18，另核对1个有价格资料的条件性医学询问；这些结果不代表生产准确率或真实客户验收。

## 输出与职责

- `intent: null | {text, evidence}`：当前客户表达的问题或陈述；证据是当前客户原文字符串。没有明确请求时不能补造希望或购买需求。
- `concerns: [] | [{type, description, state, evidence}]`：保留多个顾虑，每项证据引用客户消息 key 及连续原文。`active` 包括当前顾虑及历史中客户本人已明确表达、尚未消除且仍适用于当前对象的顾虑，即使本轮未再次提及也保留。`resolved` 本人明确表示已解决，`negated` 本人否认或撤回，`reported` 第三人顾虑且本人未认同。后三项不能作为当前本人阻碍。普通询价不自行新增顾虑，但不能清空仍有效的历史顾虑。
- `ai_action_suggestion: null | {text, material_keys}`：拟议动作，业务事实只能来自输入资料。材料键引用可验证，具体语义和事实一致性仍需模型评测及回复约束，结构校验不能证明描述或建议全部正确。

历史顾虑顺序检查全部后续对话，按同一对象的最新有效表达更新。销售解释、发送资料、提供优惠、客户礼貌回应、转移话题及询问物流或下单流程，都不能单独证明顾虑解除。明确改选其他商品时，旧商品专属顾虑不能套到新商品。历史延续项可以仅引用历史客户原文及其原 message_key；不能编造当前证据或写成本轮新增事实。建议仍优先处理本轮问题，不要求每轮重复劝说历史顾虑。

意向分、客户认可、订单及支付回执由各自模块处理。价格按真实资料直接回答，不增加诊断、分数或阶段门槛。不新增去医院拍片的建议。

## 实现与调用

`ConcernPrompt` 定义完整输入输出契约、判断规则、26 组完整输入/输出边界示例和禁止额外字段的 JSON Schema；`ConcernAnalysisContext` 提供专用 query、版本和严格校验；`ConcernAnalysisAgent` 使用 Harness 2.0.4 和独立工作区/请求会话；`ConcernHarnessAdapter` 从原 Harness 上下文转换输入，保留全部既存历史，带知识库、`target-products` 商品资料及同一冻结目标的 `target-context`，不带旧画像/销售分析作为客户事实；`ConcernAnalysisCli` 是隔离入口。

专用 query 明确要求“仅基于以下输入信息进行判断，不得引入外部知识或假设未提供的上下文”。输入为当前消息之前全部历史聊天（客户及销售回复，按时间排列）及最后追加的当前消息，不取最近 N 条。业务历史分页超过上限时明确失败；适配遇到无效角色、缺消息身份、异常文本或非整数顺序号时拒绝继续，不静默丢弃有效聊天。合法媒体保留原位置并标记“[媒体消息：内容不可读取]”，该占位不能作为顾虑原文证据，不推测媒体内容。

绑定包括 scope（企业/账户作用域）、customer_id、profile_id、conversation_id、request_id、message_key、seq、profile_version。输入消息顺序必须递增，当前消息必须是最后一条且与绑定一致。哈希身份用 JSON 数组编码，避免分隔符碰撞。后端另行保存可信 `execution_binding`，包含冻结请求/画像/消息/接待版本、分析修订号、target_id、target_hash 和 source_input_hash，不由模型生成。完整提交时与本轮计分绑定核对客户、画像、会话、请求、画像版本、消息水位、业务接待版本、分析修订号及目标标识/哈希。调用方仍须从当前业务状态核验作用域、画像和最新消息；模块没有访问业务 API，不能独立保证外部状态在模型执行中未变化。

同一目录用文件锁避免跨进程重复调用；原输入、原始模型输出、结果和失败写入独立原请求记录，通过临时文件原子替换后独立读取确认。重复请求回读原记录；相同请求更换输入/画像/版本被拒。失败和中断的 running 记录不会自动重跑。读写失败会抛出异常，调用方保留失败及原请求结果。当前业务统一编排中，必要分析或统一保存失败会停止本轮提交及回复同步，不自动重调模型。结果必须仅追加为辅助数据，不替换原客户消息、历史、回复 Agent 身份或长期记忆。

```sh
./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.ConcernAnalysisContractCheck -Dexec.classpathScope=test
./run.sh -Dapp.mainClass=local.sales.ConcernAnalysisCli -Dexec.args='docs/concern-example-input.json outputs/concern-example-run'
```

第二条命令会调用模型，仅使用合成资料，不发送客户消息、不写业务 API。输出目录应为独立目录；相同请求重复运行只回读原结果。`run.sh` 使用项目既有后端密钥加载方式，不输出密钥。

## 当前业务契约及接入边界

本地 `outputs/business-openapi.json` 和 2026-10-14 在线 `https://ai-dev.xcjk.com/openapi.json` 的 `RealtimeConcern` 一致：只有 `type`、`description`、`evidence` 三个字符串，非数组。`intent` 与 `ai_action_suggestion` 是各自可空字符串。`RealtimeSyncAnalysis` 要求完整替换十个必填分析字段，不支持只写局部顾虑结果。

按用户确认的三个展示字段接入：`panel.dynamics.concern.description`、`panel.dynamics.intent`、`panel.dynamics.ai_action_suggestion`。多个 active 顾虑（包括仅有历史证据的未解决顾虑）按换行合并为一个 RealtimeConcern；完整列表与状态保留在原请求结果。没有可保留的 active 顾虑时 concern 为 null；本轮只问价格不代表历史顾虑消失。intent 与 ai_action_suggestion 各取 text。合并后的 type/description/evidence 再检查业务长度限制，超限明确失败，不截断原证据。

当前业务主链路是 `runBusinessFull`：基础信息与情绪并行；情绪保存并回读后，冻结业务快照和目标；购买意向、联合顾虑分析及确定性计分并行；汇总后交接待 Agent/SOP 生成回复草稿。`FullSalesAnalysisPayload` 使用本轮分析及回复草稿构造完整十字段替换，`BusinessGateway.saveFullSalesAnalysis` 完整 POST，再独立 GET 核对，成功后才同步实际回复。不能把 `RealtimeSyncRequest` 当作窄字段补丁，也不能复制旧评分或旧建议拼装一次新的完整分析。

当前全量聚合对 customer_states 使用 []，emotion_score、predicted_repurchase_rate、calibration_metadata 使用 null；这是现有聚合器职责与能力边界，不是 concern 的模型输出。GET 不返回完整 calibration 证明的限制仍须如实记录。

写入保留原企业/账户作用域、客户、画像、会话、request/message key/seq、冻结画像/分析/接待版本和目标身份。版本或目标绑定冲突拒绝覆盖；保留冻结输入、原始输出、完整提交体、错误和回执。正式提交回执及独立回读一致后，原任务 `analysis_persistence_status` 和 `concern_persistence_status` 才标记 saved；统一保存回执为 `analysis_writeback_receipt`。模型完成、本地记录保存、完整业务保存和正式回复同步分别确认。

`saveDialogueAnalysis` / `ConcernSavePayload.build` 仍保留为旧的独立辅助保存路径，历史 `concern_writeback_receipt` 记录仍保留。其“只替换三个字段、其他值沿用快照、失败继续原回复”的行为不是当前完整业务主链路；局部保存成功不能表示整轮完成。

前端继续使用业务 API 已保存的 dynamics 数据与既有 READY/STALE 显示规则。没有成功保存时不注入临时模型结果到面板字段。客户原回复历史、回复身份和原请求记录保留。本地源码变更、合成契约检查或隔离模型结果，均不能代替服务加载、真实业务写入和客户页面验收。

## 验证证据

v4 本地校验与边界示例覆盖短句咨询、多个顾虑、否定、纠正、已解决、第三人转述、跨轮原文、历史顾虑未重提/已解除/对象变化、材料键、严格 JSON 和消息绑定。intent 仍只能引用当前原文；concern 允许仅历史客户证据，拒绝伪证据和助手来源。结构与原文匹配不能证明语义状态正确；这些固定输出和示例校验不是模型准确率。具体本次命令与执行结果以交付记录为准。

以下为 2026-10-14 历史 v1—v3 模型证据，不代表 v4 已通过。隔离模型原始记录保存在 `outputs/concern-model-eval-20261014-v1/`、`v2/`、`v3/`。首轮 v1 严格通过 2/8，主要失败是 intent.evidence 被模型输出成数组。加明确模板后 v2 短句状态检查 8/8，但人工发现转述被补写成希望回应朋友、否认顾虑被推为正向信号，因此不能称 v2 完整语义通过。v3 增加忠实意图及不推断购买推进的约束，最终严格冒烟检查 7/8。未通过项为“不怕没用”：顾虑状态正确为 negated，但销售建议仍称正向信号并推进下单。该历史建议语义失败保留；v4 已强化相关规则和示例，但尚待实际模型评测确认是否改善，结构校验不能单独拦截。历史阶段用户优先完成数据保存，因此该项当时未作为保存接入阻塞，不构成本次 v4 语义验收通过。

这些检查只有八个合成样本，不是生产准确率；未完整覆盖建议事实、医疗边界、长对话、多产品及真实业务链路，未对比拆分架构。原有失败与原始输出保留，不用后续通过替换首次失败。

历史保存链路检查 `ConcernBusinessContractCheck` 使用真实 HTTP 的隔离业务服务及确定性分析输出，覆盖原消息、情绪保存、联合分析、CAS 保存、独立 GET、三个 panel 字段、其他字段保留、重复请求、重启回读、版本冲突、回读不一致及旧辅助路径失败继续回复。此历史证据没有调用真实业务 API 写入或真实模型，不能用于说明当前主链路失败仍发送。当前完整提交、保存失败停止回复及恢复边界另由 `FullSalesAnalysisContractCheck` 等隔离检查验证。v4 仍需核对模型语义、跨页历史完整性、历史顾虑延续与解除、目标/版本冲突、合并长度、完整提交及独立回读；真实客户新消息与页面链路未验收。

## 2026-10-15 本地 v4 验证

`test-compile` 及 ConcernAnalysisContractCheck、ConcernPromptContractCheck、HarnessModelsContractCheck、FullSalesAnalysisContractCheck、ParallelSalesHarnessContractCheck、ConcernBusinessContractCheck 均通过。模型参数检查请求本地模拟HTTP；业务契约检查也只连接隔离HTTP服务，不写真实业务。旧 ConcernBusinessContractCheck 验证旧辅助保存分支，当前统一流程由 ParallelSalesHarnessContractCheck 和 FullSalesAnalysisContractCheck 覆盖。

独立改写合成模型评测为18/18，检查顾虑状态、数量、原文来源及短答null语义；原输入、模型原文和结果保存在 `outputs/concern-heldout-v4-20261015-1145/evaluation.json`。人工复核这18项的意图、描述和建议，未发现将历史顾虑当本轮新增、否认当购买推进或条件性医学询问当确诊的情况；这不是完整语义准确率。另一个合成资料用例返回“单盒128元”，适用性另行核实，未设置报价门槛，原记录在 `outputs/concern-material-price-v4-20261015/`。

完整运行提示词、Schema、专用query、26组Few-shot及离线日志保存在 `outputs/concern-local-v4-20261015-113511/`；其中 `.before.java` 为修改前快照。未重启/发布服务、未写真实业务数据、未发送真实客户消息。

# Agent 接待回复开发改造方案

执行目录：/Users/zhongzifeng/Desktop/sales-agentscope

执行目标：让完整事实因子参与本轮答复生成，移除正常正文进入 review 后停止发送的机制。执行 Agent 按 T1 至 T5 实施、验证并交付代码，不以分析报告或测试状态改名替代实现。实施范围为本地代码、必要协议适配、隔离验证和文档同步；发布与正式客户操作另按用户授权执行。

本次范围保留创建积分初始化及 ensureCreatedScoreReady 的现有行为。正文生成、正文校验、应用层长度限制、内部状态、分析保存、历史记账和发布标志按以下任务改造。

## 一 业务行为

1. 每轮答复同时考虑客户画像、基础信息、情绪、购买意向、顾虑、评分、SOP、原始对话和商品资料。当前轮分析结果必须真正传入回复模型。
2. AUTO 模式下，生成的正文进入原正式发送链路。HUMAN 模式下，AI 继续分析和生成答复，并推送销售面板，客户消息列表不新增 AI 答复。
3. 模型没有生成正文，客户页不新增 AI 消息。不设计承接语、时长触发的替代答复或额外审核 Agent。
4. 模型或发送通道发生实际故障时，允许本轮没有客户回复。记录真实结果，不建设故障必达、无限重试或历史任务自动补发体系。
5. 连续客户消息按正式发送提交点划分。提交前的新消息合并到最新轮次，统一回应尚未回答的内容；已经提交发送的答复保持原样，新消息进入下一轮。

有正文就发送的适用条件是当前轮次仍有效、会话归属正确且处于有权自动发送的 AUTO 状态。身份、接待权、请求幂等和消息发布顺序属于执行边界，不对正文质量作审核。内容、格式、SOP 元数据和辅助保存结果均不得否决正文。

## 二 当前代码定位

下列位置是实施入口。执行前按函数重新定位，行号仅用于本次基线导航。

| 文件与入口 | 当前行为 | 必须形成的改动 |
| --- | --- | --- |
| [BusinessGateway.java](/Users/zhongzifeng/Desktop/sales-agentscope/src/main/java/local/sales/BusinessGateway.java:974) 的 ensureCreatedScoreReady | 创建积分初始化未保存时，Harness 在 acceptBusiness 前直接拒收消息 | 本次保持现状，保留入口调用和积分状态处理 |
| [HarnessServer.java](/Users/zhongzifeng/Desktop/sales-agentscope/src/main/java/local/sales/HarnessServer.java:2392) 的 runBusinessFull | 接待 Future 提前调用 receptionReply，analyses 实参是空对象；销售分析之后才汇总 | 改为全部当前因子汇总后调用一次回复生成 |
| [reception_agent.py](/Users/zhongzifeng/Desktop/sales-agentscope/scripts/reception_agent.py:537) 的 schema_for 和 native_runner | 正文受 Literal、asked_target 和 structured_schema 限制 | 回复阶段采用纯文本模型协议 |
| [reception_agent.py](/Users/zhongzifeng/Desktop/sales-agentscope/scripts/reception_agent.py:1195) 的 handle | 正文、业务话术、问句、AgentState 全部通过后才交出 reply_text | 正文与可选内部状态分别返回，状态异常不抹除正文 |
| [PythonReception.java](/Users/zhongzifeng/Desktop/sales-agentscope/src/main/java/local/sales/PythonReception.java:70) 的 run | 正文必须附带完整有效 SOP 信封，并有 8000 字符限制 | 客户正文结果与 SOP 状态结果分别接收 |
| [FullSalesAnalysisPayload.java](/Users/zhongzifeng/Desktop/sales-agentscope/src/main/java/local/sales/FullSalesAnalysisPayload.java:50) 的 validateReply | 超过 4096 Unicode 字符即拒绝 | 删除该客户答复准入检查及其调用 |
| [HarnessServer.java](/Users/zhongzifeng/Desktop/sales-agentscope/src/main/java/local/sales/HarnessServer.java:1624) 的 syncBusinessReply | 完整分析保存未确认就拒绝发送 | 删除分析保存对发送资格的依赖 |
| [HarnessServer.java](/Users/zhongzifeng/Desktop/sales-agentscope/src/main/java/local/sales/HarnessServer.java:1596) 的 businessPrompt | suggested 也被计入 answeredThrough | 分开记录销售建议覆盖范围与客户实际获答范围 |
| [HarnessServer.java](/Users/zhongzifeng/Desktop/sales-agentscope/src/main/java/local/sales/HarnessServer.java:684) 的 projectGeneratedMessages | 未正式发送的生成预览被投影进客户消息 | 生成建议只提供给销售面板 |
| [business-reply-state.ts](/Users/zhongzifeng/Desktop/sales-agentscope/frontend/src/business-reply-state.ts:60) 与 BusinessPreview | review 参与停止等待、暂停分析和恢复入口 | 新链路使用真实生成、建议和发送状态 |
| [repurchase_sop.py](/Users/zhongzifeng/Desktop/sales-agentscope/scripts/repurchase_sop.py:263) 的 delivered | 根据计划动作直接记已报价、已发入口 | 根据实际发送正文与回执记账 |
| [HarnessServer.java](/Users/zhongzifeng/Desktop/sales-agentscope/src/main/java/local/sales/HarnessServer.java:2011) 的 prepareReception | 开始新轮前补记历史未确认回执，异常可阻止本轮生成 | 历史回执记账与当前回复分离，补记异常不能停止新轮 |

## 三 单轮执行顺序

采用下列依赖顺序。可以并行计算独立分析，不能提前调用回复 Agent。

~~~text
接收客户消息并保存原请求
    |
准备原消息、历史、现有画像和业务资料
    |
并行得到基础信息、情绪与 SOP 采集结果
    |
独立尝试基础信息及情绪保存，分别记录结果
    |
固定当前业务快照，叠加本轮实际分析结果
    |
按既有依赖完成购买意向、顾虑、评分与 SOP 投影
    |
汇总 ReplyContext，调用一次纯文本回复 Agent
    |
保存正文，推送销售面板
    |
独立尝试本轮完整分析保存
    |
HUMAN：保留销售建议
AUTO：在正式发送提交点核对消息版本并发送
    |
取得正式回执后，独立记录 SOP 实际交付
~~~

“尝试保存”是对现有业务接口的普通调用，其成功与否均继续执行本轮。保持现有技术超时配置，不根据时长创建客户答复。保存异常只能更新对应保存状态。

上游分析接口绑定原客户消息水位。BusinessGateway.salesAnalysisSnapshot 要求 through_message_key 对应原客户消息，saveFullSalesAnalysis 的回读还要求 last_message_seq 等于该客户消息序号。AI 正式发送会改变水位。因此本次保持完整分析保存尝试在发送之前，移除其成功前置条件；不把保存直接挪到发送后，也不为本次移除拦截扩展上游协议。分析读写异常与回复生成、发送分别处理。

评分输入使用冻结资料与本轮情绪、基础信息结果；移除“情绪必须保存成功才允许计分”的依赖。保存失败时，当前分析结果仍参与答复，不用旧值冒充当前结果。

## 四 生成输入与输出契约

### 生成输入

在 Java 新增 ReplyContext 组装器。至少包含以下字段：

~~~json
{
  "schema_version": 2,
  "binding": {
    "customer_id": "host-owned",
    "conversation_id": "host-owned",
    "request_id": "host-owned",
    "input_revision": 1,
    "through_seq": 1,
    "covered_customer_message_ids": ["m1"]
  },
  "customer_message": {},
  "unanswered_customer_messages": [],
  "prior_messages": [],
  "profile_snapshot": {},
  "business_facts": {},
  "catalog": {},
  "analyses": {
    "basic_info": {},
    "emotion": {},
    "purchase_intent": {},
    "concern": {},
    "round_score": {}
  },
  "sop": {
    "sop_id": "registered-sop",
    "sop_run_id": "existing-run",
    "intake_analysis": {},
    "projection": {},
    "reply_guidance": {}
  }
}
~~~

上例只定义结构，执行时每个对象装入实际结果，不能传空对象表示已经接入。画像来自当前业务资料；基础信息、情绪、评分等保留各自本轮结果与来源。模型分析与原始客户事实应明确标识，分析推断不能被包装成客户已确认事实。

每个分析因子保留公开输出 raw_text、可用结构结果 value，以及结构投影状态。模型已经返回内容、但 JSON、字段或证据投影解析失败时，保留原始公开结果作为输入，将投影错误限制在内部记账中。不能把解析失败、话术不一致或业务保存失败重新命名为模型故障来停止回复。

有效的“本轮没有新信息”保留为实际分析结论。模型调用实际失败、没有可用公开结果时，可以结束本轮并记录技术故障。

### 生成输出

回复 Agent 仅生成客户可见纯文本。Java 和 Python 之间继续使用内部 JSON 信封：

~~~json
{
  "reply_result_version": "plaintext-v1",
  "binding": {},
  "reply_text": "模型生成的公开正文",
  "metadata": {
    "agent_state": null,
    "sop_observations": null,
    "errors": []
  }
}
~~~

binding 由宿主传递，不由模型生成。回复正文从模型公开文本块取得，不从 thinking、工具输出、日志或异常文本拼接。metadata 可选；缺失、解析失败或保存失败均不能使已有 reply_text 消失。

本地 Python SDK 支持 Msg.get_text_content()。回复调用必须彻底停止传 structured_schema。当前 SDK 在结构化成功时会返回英文结构化完成提示，因此不能保留结构化生成，再直接把该结果的普通 content 当客户正文。

不要增加逐字话术、asked_target、问号、字数、finish_reason 或审查结论作为发送准入条件。保留商品资料、完整链接、批准话术和问题目标作为输入要求与测试依据。可选回复审查实验按 [回复审查实验](reply-review-experiment.md) 执行：合格则放行，有必要则直接改写，异常保留候选正文。

渠道自身长度限制由现有发送层处理。先核对真实接口能力；接口能接收时，4097 和 8001 字符正文应原样通过应用层。确有渠道上限时，在传输层沿用或实现带独立消息标识的分片，保留全文与一次逻辑答复的关系，不截断正文，也不把上限扩大成更小的应用层准入规则。

## 五 连续消息与客户可见边界

### 轮次版本

每个会话维护递增的 input_revision。每次接收新客户消息，保存消息身份并递增版本。因子结果、回复任务、销售建议和发送正文均绑定该版本及 covered_customer_message_ids。

旧任务的模型调用可以尽力取消；无法取消的调用完成后保留执行记录，其迟到结果不得发布为当前客户答复。最新任务输入包含全部尚未正式回应的客户消息，较新的纠正优先。这里合并的是尚未回答的输入，不复用旧草稿充当新回复。

### 合并算法

合并对象是原始客户消息集合。每条消息保留自己的 message_id、seq、正文和时间，不把多条消息改写成一条客户原话，也不拼接多份 AI 草稿。

1. 新消息通过现有入口后，按原消息标识去重并保存，将其加入未答集合，递增 input_revision。重复提交同一消息不增加版本。
2. 如果旧轮次尚未提交发送，将旧轮次记为 superseded，停止其正文发布。原客户消息继续留在未答集合；已经产生的分析和草稿保留在旧轮次记录中。
3. 为最新版本获取按 seq 排序的完整未答集合，连同正式历史、画像、基础信息、情绪、评分、SOP 和商品资料构建本轮输入。重新计算依赖这批输入的分析结果，不能把旧输入的分析当作新版本结果。
4. 用完整输入生成一条整体答复。正式发送前，在同一会话中原子核对 input_revision 并提交发送；若新消息已经改变版本，则旧结果继续归档，由最新版本重新生成。没有固定等待窗口，也不追加审核 Agent。
5. 发送提交后冻结这次正文和覆盖的输入集合；此后到达的新消息进入下一轮。正式发送确认后记录对应客户消息的答复覆盖范围；HUMAN 仅记录销售建议覆盖范围，人工实际发送的消息按正式历史另行记录。

补充信息按顺序累积，明确更正只更新对应事项，其他未回答问题仍留在本轮输入。停止、转人工等控制信号保留原消息来源，并结合已经生效的接待状态处理，不能因后续普通补充消息而丢失。covered_customer_message_ids 表示本次答复承接的原始输入集合，不把它当作“每个问题均已解决”的语义审核结果。

例如 m1 是“一个疗程多少钱”，m2 是“改成两个疗程，是给我父亲用”。若 m1 对应的草稿尚未提交，最新版本保留 m1 与 m2 的原文，回复同时考虑询价、数量更正和实际使用者，生成一条整体答复；m1 的旧草稿不出现在客户页。若 m1 对应的正文已经提交发送，m2 进入下一轮。

| 新消息到达时刻 | 后台动作 | 客户最终看到 |
| --- | --- | --- |
| 旧任务还在分析或生成 | 旧任务记 superseded，最新轮次汇总全部未答输入并重新生成 | 一条统一回应这些消息的完整答复 |
| 旧正文已生成，但尚未提交发送 | 旧正文保留在执行记录，停止发布；生成包含新输入的最新答复 | 最新答复，不显示旧草稿 |
| 旧正文已经提交正式发送 | 保持该次发送和正文不变；新消息另起一轮 | 原答复，以及针对新消息的下一条答复 |
| 处于 HUMAN | 更新最新销售建议，不创建 AI 客户消息 | AI 不新增客户消息 |

发布边界使用同一会话的串行协调，原子地决定“本次发送已经提交”或“新输入已经使旧任务过期”。不要只在生成开始时检查版本；必须覆盖发送前和状态回写时的竞争。新输入在发送提交之后进入下一轮，不能回头修改已提交正文。不要用全局 UI 锁包住跨客户的模型或网络等待。

客户页只显示正式消息记录。generated_reply_preview、模型增量、销售建议和中间草稿均不组成客户聊天正文。发送成功后追加完整正文，刷新、切换客户和事件重放不能再插入一份副本。实际模型失败或发送失败时，客户页不新增承接语或错误消息气泡。

销售面板可以展示当前版本的完整建议、分析和真实执行状态。旧建议进入历史记录，不能覆盖新版本。HUMAN 建议更新 panel_suggested_through_seq；只有正式客户可见的 AI 或人工消息才更新 customer_answered_through_seq。两者不能共用 answeredThrough。

### 接待模式变化

AUTO 转 HUMAN 时，当前可用 AI 正文继续推送销售面板，停止自动对客发布。HUMAN 转 AUTO 不自动补发历史建议；新的客户输入按新的 AUTO 状态执行。发送权依据权威接待模式，不能因分析保存成功或旧任务原先是 AUTO 而越过人工接待。

## 六 状态与 SOP 记账

新链路将回复状态、分析保存状态、SOP 保存状态分开。不要用一处全局 catch 将所有错误写成 review 并停止后续发送。

| 状态域 | 建议取值 | 约束 |
| --- | --- | --- |
| reply_status | analyzing、generating、ready、sending、sent、suggested、superseded、failed | ready 表示已有正文；sent 必须有真实正式发送证据 |
| analysis_persistence_status | not_attempted、saved、failed、skipped | 不决定是否可发送已有正文 |
| sop_persistence_status | unchanged、saved、failed | 不决定是否可发送已有正文 |
| error | stage、code、message | 记录实际阶段；禁止将内容准入拒绝伪装为通道故障 |

新链路不产生等待审核的 review 阶段。兼容读取历史 review 时，保留原记录和原因；只在读取层呈现实际结果，不自动重放旧模型或补发旧正文。历史 review 不冻结新消息。

SOP 仍使用真实客户事实、原生运行身份和正式回执。删除正文检查后，不能继续假定 pending_action 已在正文中表达。已计划报价不等于已报价，已生成建议不等于客户已看到，HUMAN 建议不消耗对客提问额度。

用实际正式发送正文和回执记录可确认的已问、已报价、已发入口等观察。复用现有事实分析处理已发送历史，不新增审核 Agent。可选观察缺失时保持对应里程碑未确认，后续按实际历史补齐；不得用计划节点猜测完成。观察提取或状态提交失败只影响记账，不撤销或重复发送正文。

为此扩展现有 SOP 分析协议：客户事实继续放在 updates，控制信号继续限定客户原话；新增独立的 delivery_observations，只描述已经正式发送的顾问正文及其回执。输入增加 delivered_advisor_messages，逐条提供实际 message_id、seq、正文和回执引用。每个交付观察记录消息来源、动作类型、实际正文证据，以及适用的 question_target 或 package_id。销售建议不进入这组来源。

下一轮的固定顺序为“读取上轮正式正文与回执 → 现有 SOP 分析调用同时输出客户事实和独立交付观察 → 按回执幂等更新交付账本 → 应用本轮客户事实并生成 SOP 投影”。不增加额外模型调用。顾问正文只能证明顾问已说过什么，不能证明客户患病、接受套餐、下单或支付。观察解析失败时仍保留真实历史供本轮答复考虑，并单独记录记账错误。

## 七 Agent 执行任务

每个任务完成后交付具体代码、验证结果和未满足条件。后续任务依赖的是前项的接口和实际产物，不要求用户逐项批准常规实现。执行前记录相关源文件哈希，保留已有用户改动；该目录未必是 Git 工作树，不假定可以提交或回滚整个目录。

| 任务 | 依赖 | 主要文件归属 | 完成条件 |
| --- | --- | --- | --- |
| T1 回复协议和事实输入 | 无 | ReplyContext.java 新文件、PythonReception.java、reception_agent.py、reply_guidance.py、注册 SOP 回复 prompt | 同一请求的全部当前因子进入真实回复调用；纯文本正文独立返回 |
| T2 编排和正式发送 | T1 接口固定 | HarnessServer.java；生成预览和发布协调 | 无内容或保存审核阻断；HUMAN 只推面板；发送前版本边界明确 |
| T3 保存和 SOP 记账 | T1 接口固定，与 T2 协调调用签名 | BusinessGateway.java、FullSalesAnalysisPayload.java、各 SOP 的实际交付处理 | 保存失败不终止已有正文；完整提交契约和真实记账保持成立 |
| T4 前端和历史兼容 | T2 状态契约固定 | business-reply-state.ts、BusinessChatPage.tsx、BusinessPreview.tsx、generated-reply-preview.ts、WorkSummary.java 等实际投影引用 | 客户只见正式消息；销售面板在 HUMAN 持续更新；历史状态不阻塞新轮次 |
| T5 集成验收和文档 | T1 至 T4 | 跨语言契约、隔离模型回放、前端测试及项目说明 | 验收矩阵通过，证据与代码对应 |

可以并行安排 T1 与 T3 的独立读取、协议设计或不同文件实现。只有接口确定且文件归属不冲突时才并行修改；HarnessServer.java 由一个 Agent 负责，避免多个 Agent 同时调整主编排。

### T1 执行动作

1. 新增 ReplyContext 组装器，显式接入画像、五组分析、SOP 结果和未答消息集合；现有 PythonReception.context 不能再收到空 analyses。prepare 的原始公开分析结果必须能返回宿主，不能因结构投影失败而仅留在日志中；SOP 投影不可用时，如实提供已有运行状态和本轮原始分析。
2. 将 reply 阶段改为无 structured_schema 的自然正文生成；允许内部状态缺失，单独处理 AgentState 恢复、序列化和 SOP 元数据异常。
3. 修改所有注册 SOP 回复 prompt 中提交 text 和 asked_target 结构的要求。涉及 repurchase、repurchase_opening、first_use、negative_feedback、moderate_feedback、other_medication、consultation_purchase、internet_hospital、unknown_diagnosis、preventive_care、refund；通过注册表逐项核对，保留业务资料与批准话术。
4. 删除 reply 阶段 schema_for 的 Literal 正文枚举和 asked_target 限制，删除正文 validate_reply 调用链的发送裁决；状态处理继续存在时，与正文结果分开捕获。
5. 更新 Java 与 Python 的回复协议版本和能力回读。不要无依据修改所有 SOP 业务版本，持久状态字段改变时才增加明确迁移。

### T2 执行动作

1. 重排 runBusinessFull，移除提前生成 receptionFuture 的路径；汇总所有分析后，使用完整 ReplyContext 调用一次回复 Agent。保留 ensureCreatedScoreReady 入口和创建积分初始化的现有行为。避免修改一份最终没有被 Python 使用的 Java prompt。
2. 保存回复正文后先推送销售建议。将基础信息、情绪和完整分析保存异常分别记录；移除 round_score_profile_summary_not_saved 以及 syncBusinessReply 中完整分析保存成功前置条件。
3. 拆开原统一异常出口：真实生成失败或空正文记 failed；已有正文不因分析保存、AgentState、SOP 元数据或日志错误转 review。所有正常正文来源遵守同一条发布路径，包括测试注入和遗留回复入口。
4. 为消息合并、input_revision、发送提交点和模式变化实现同一会话的发布协调；保留未答消息覆盖集合，拒绝迟到旧结果发布。已有 interruptSupersededReplies 和 interrupted_customer_messages 可复用，但需覆盖 ready 阶段且不漏掉未答输入。
5. 将生成建议推送与客户正式消息投影拆开，移除 suggested 对客户 answeredThrough 的推进。HUMAN 生成与面板推送不能再依赖 autoDeliveryAllowed。

### T3 执行动作

1. 保持 RealtimeSyncRequest 整体替换与原请求绑定，在现有水位契约下发送前独立尝试保存一次；保存失败时保留实际本轮结果，不复制历史值或造齐十个字段。
2. 将 FullSalesAnalysisPayload.validateReply 从所有正文生成、预览和发送路径删除。若上游 recommended_script 本身有字段限制，记录该项保存失败，仍将原正文交给正式发送层。
3. 基础信息、情绪、顾虑、购买意向和评分的原始公开结果与结构投影分开；结构投影异常只影响相应写库和账本。当前评分未能计算时如实标注，不能填成零或用旧分数冒充本轮结果。
4. 修改依赖“前置正文必然匹配”的 SOP delivered 逻辑，并实现上述 delivered_advisor_messages、delivery_observations 与交付账本契约。下一轮生成投影前先应用实际交付观察；保持回执幂等、跨会话归属与客户事实来源隔离，建议、草稿和计划节点不能推进对客交付里程碑。
5. 调整恢复与状态读取：不再要求先恢复完整分析才允许已有正文进入发送。prepareReception 开始新轮时，对历史 confirmReceptionDelivery 的补记单独捕获和记录，不能将上轮账本或状态错误传播到本轮生成。历史待核对记录保持只读兼容，不新增自动补发。任何已发送结果不因事后保存失败变为未发送。

### T4 执行动作

1. 客户页停止渲染 generated_reply_preview、模型增量和本地建议正文；仅从正式消息记录显示 AI 内容。发送失败或没有正文时不新增 AI 气泡。
2. 销售面板按身份和 input_revision 接收当前轮分析、完整建议及保存状态，HUMAN 保持更新。新建议不能自动填入人工输入框或自动发送。
3. 移除新链路中 reviewRequired、score_submission=review 对回复生命周期的停止作用。将分析保存异常限制在分析区域，客户页不显示“回复校验未通过”或“请重新发送”等审核流程。
4. 更新类型、运行进度、WorkSummary、事件投影和版本字段；兼容旧数据时保留原历史，不把历史 review 误投影成当前消息阻塞。
5. 验证切换客户、刷新、SSE 重复和乱序事件；旧建议或已废弃草稿不得覆盖、重复或闪现在客户消息列表。

### T5 执行动作

1. 更新已有 Python/Java/前端测试中要求“校验拒绝”“保存确认后才允许回复”“建议算作已答”的断言，替换为下方业务行为断言，不能仅删测试。
2. 完成生产编排路径的跨语言契约测试，抓取真实传入 Python 的 ReplyContext，而非只验证手工构造的 Python payload。
3. 使用隔离会话与合成回执执行既有模型回放，验证正常问答和主要 SOP 仍能使用正确商品资料、客户事实和提问目标；模型检查不得连接正式客户发送接口。
4. 在隔离前后端做真实点击、输入、模式切换、连续消息、刷新和客户切换验收，分别观察客户页与销售面板；不能用 API 返回值替代用户可见行为证据。
5. 同步 README.md、docs/parallel-sales-analysis.md 和受影响的接待协议说明，交付代码清单、必要补丁、测试结果和浏览器证据。

## 八 必须通过的验收矩阵

| 编号 | 输入或故障注入 | 必须观察到的结果 |
| --- | --- | --- |
| A01 | 为画像、基础信息、情绪、购买意向、顾虑、评分、SOP 注入互异的本轮标记 | 生产编排实际发给回复模型的输入包含全部标记，回复调用只发生在汇总之后 |
| A02 | 关闭回复审查实验；正文格式自由、多个问号、改述固定话术；可选 asked_target 缺失或不同 | 正文保持不变并进入发送，不增加内容准入关卡 |
| A03 | AgentState、SOP 元数据解析或 set_actual_question 提交失败，但已获得正文 | 正文仍进入正式发布；内部错误单独记录 |
| A04 | 基础信息、情绪或完整分析保存失败、回读不一致 | 当前分析仍供回复考虑；已有正文发送一次；保存状态为实际失败 |
| A05 | AUTO 下模型返回正常正文 | 销售面板有正文，客户页出现一份正式完整消息 |
| A06 | HUMAN 下返回正常正文，再继续发送客户消息 | 销售面板持续产生最新建议，客户页 AI 新增消息数为零，建议不推进客户已答范围 |
| A07 | 生成过程中 AUTO 转 HUMAN；之后 HUMAN 转 AUTO | 当前可用正文作为销售建议保留；历史建议不因回到 AUTO 自动补发 |
| A08 | 模型返回空内容、实际 SDK 错误或发送接口实际失败 | 客户页不新增 AI 正文或承接语；后台准确记录失败，不伪造送达 |
| A09 | 第一条为“一个疗程多少钱”，生成中补充“改成两个疗程，是给我父亲用” | 尚未发送的旧结果不展示；最新输入保留两条原文、顺序及身份，答复使用数量更正和实际使用者信息 |
| A10 | 旧模型无法取消，较晚返回；或旧正文 ready 后新消息到达 | 旧结果不覆盖新销售建议、不进入客户消息；最新任务覆盖全部未答输入 |
| A11 | 精确控制新消息到达在发送提交点之前和之后 | 提交前合并；提交后分两轮。没有重复发送、修改已提交正文或丢失新消息 |
| A12 | 旧任务已发送后，新任务生成失败 | 已发送历史保持，失败新轮次不插入替代正文 |
| A13 | 删除逐字正文校验，回复未真正包含计划报价或入口 | 不按 pending_action 假记已报价、已发入口；真实正式回执仍正确保存 |
| A14 | 重复 POST、重复 SSE、刷新、重启读取、切换客户 | 同一消息的重复 POST 不增加输入版本；已发送正文不重复，HUMAN 建议不外泄，历史 review 不冻结新轮次 |
| A15 | 正文长度 4097、8001，模拟渠道支持该长度 | 应用层不因历史 4096 或 8000 限制拒绝、截断或重生成正文 |
| A16 | 上轮正式发送了问题、套餐报价或入口，本轮客户继续回答或确认 | 从正式正文和回执产生独立交付观察，SOP 能正确承接并推进；重复回执不重复消耗预算，顾问文字不进入客户事实 |
| A17 | 客户创建成功但创建积分初始化未完成，再提交客户消息 | 维持现有 ensureCreatedScoreReady 的入口行为和积分状态；本次改造未移除门槛、绕过初始化或伪造分数 |
| A18 | 上轮消息实际已发送，但 SOP 回执补记失败，再提交新消息 | 旧正文不重发，原回执和错误保留；新轮仍能完成分析与答复生成 |
| A19 | 启用回复审查实验，分别注入放行、改写、超时、无效结果和客户中断 | 放行逐字保留原文；改写只输出最终稿并同步本轮公开记忆；审查故障保留候选正文；客户中断继续取消旧任务；关闭后零审查调用 |

A02 验证发送系统没有内容准入关卡。商品事实、批准话术和客户语义的正确性由输入契约、离线测试与隔离模型回放验证，不把验收测试嵌回运行时作为发送审核。

## 九 执行与证据

### 源码检查

检查实际调用链中的 review、needs_review、reply_validation、validateReply、schema_for、structured_schema、Literal、set_actual_question 和 saved 前置条件。逐项分类为已删除的正文裁决、独立记账约束或历史读取兼容。不能用零字符串命中作为唯一完成证明，也不能保留同样逻辑只换状态名称。

### 必要检查命令

以下命令在仓库根目录执行。Java fixture 只可连接其隔离本地服务。

~~~sh
.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_*.py'
./mvnw -q test-compile
DEEPSEEK_API_KEY=local-check-only ./mvnw -q exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.ParallelSalesHarnessContractCheck
DEEPSEEK_API_KEY=local-check-only ./mvnw -q exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.PythonReceptionHarnessContractCheck
DEEPSEEK_API_KEY=local-check-only ./mvnw -q exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.FullSalesAnalysisContractCheck
DEEPSEEK_API_KEY=local-check-only ./mvnw -q exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.UnifiedReceptionContractCheck
DEEPSEEK_API_KEY=local-check-only ./mvnw -q exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.ReplyInterruptionContractCheck
~~~

在 frontend 目录执行：

~~~sh
npm run test:unit -- src/business-reply-state.test.ts src/generated-reply-preview.test.ts src/components/StreamingReplyBubble.test.tsx src/components/business-human-suggestions.test.tsx
npm run build
~~~

新增 ReplyExecutionContractCheck 覆盖 A01 至 A18 中的新跨层行为，并将其纳入同样的本地 fixture 执行。AutomaticSalesRetryContractCheck、GeneratedReplyPreviewContractCheck 及 SOP、模式切换、状态投影相关检查按新契约更新后运行。记录既有失败基线；改动引入的新失败必须修复，不能以历史失败概括。

### 交付结构

在 outputs/agent-reply-refactor/ 保存本次实施证据，执行 Agent 可以增加独立运行子目录，保留既有内容。

| 产物 | 必须包含 |
| --- | --- |
| implementation-summary.md | 实际修改、运行链路、未满足项和可复现命令 |
| acceptance-results.json | A01 至 A18 的 pass、fail 或 blocked；对应证据位置，禁止把 blocked 写成通过 |
| source-manifest.json | 任务涉及文件的前后哈希，以及当前协议和工作流版本 |
| fixtures 与日志 | 原客户合成输入、真实回复模型输入、返回正文、发送调用和正式回读；敏感信息脱敏 |
| browser 证据 | AUTO、HUMAN、连续消息与刷新场景的客户页、销售面板观察及截图 |

完成条件是目标代码、必要检查和隔离用户可见行为均满足本方案。协议说明更新、构建成功、面板有草稿或工具返回成功，均不能单独代替正式消息及 HUMAN 隔离的证据。交付时明确本地、隔离模型、浏览器与正式环境各自的实际验证范围。

## 十 本次实施结果

T1–T5 已在当前项目目录完成。本地 8098 和 5178 代理已回读 `reply-execution-v1` / `full-sales-analysis-v7-reply-context`，Python 正文及交付能力为 `plaintext-v1` / `actual-delivery-v1`。

本轮最终验证为 Python 686 项、前端 693 项、Java 28 组契约、真实模型 5 个隔离场景以及 Chrome 实际操作。创建积分入口保留，用户确认的并行价格异议修改已保留并兼容。验证使用合成输入及隔离通道，没有向正式客户发送测试消息。

实施结果、A01–A18 对应证据、源文件前后哈希和补丁位于 [本次实施目录](/Users/zhongzifeng/Desktop/sales-agentscope/outputs/agent-reply-refactor/run-20261020-163343/implementation-summary.md)。当前正文协议见 [接待正文执行协议](/Users/zhongzifeng/Desktop/sales-agentscope/docs/reply-execution-protocol.md)。各验证记录绑定当时源码哈希，并保留并行开发造成的实际差异。

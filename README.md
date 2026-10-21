# AgentScope 销售接待工作台

基于 [官方快速开始](https://java.agentscope.io/v2/zh/docs/quickstart) 创建的 Maven 项目。
依赖使用 Maven Central 已发布的 AgentScope 2.0.4，包含 Harness 和 OpenAI 兼容模型扩展，用于接入 DeepSeek。
模型接入参考 https://java.agentscope.io/v2/en/integration/model/deepseek ，服务地址为 `https://api.deepseek.com`。

## 接待 Agent 与原生 SOP

当前执行契约见 [接待正文执行协议](docs/reply-execution-protocol.md)；开发方案及 A01–A19 验收条件见 [Agent 接待回复开发改造方案](docs/agent-reply-refactor-plan.md)。

业务后端和五个分析 Agent 使用 Java AgentScope Harness 2.0.4；接待回复使用 Python AgentScope 2.0.9 的原生 `Agent`，流程使用原生 `agentscope.sop.SOPEngine`。前端继续使用现有 React 工作台。

首次安装 Python 运行环境：

```sh
python3 -m venv .tools/sop-venv
.tools/sop-venv/bin/pip install -r scripts/requirements-sop.txt
```

Java 在本机启动 `scripts/reception_agent.py` 子进程，通过标准输入/输出交换单个 JSON，不新增监听端口。密钥由服务端环境加载，不经过浏览器或内部 JSON。Python 模型不挂载文件、Shell 或外部业务工具。分析保留公开原文及可用结构投影；回复 Agent 生成纯文本，客户只看到正式发送的最终正文。

当前主链为 `full-sales-analysis-v7-reply-context` / `reply-execution-v1`。先完成本轮基础信息、情绪、购买意向、顾虑、评分与 SOP 采集，再由 `ReplyContext` 将这些结果、画像、全部未答原消息及商品资料交给一次纯文本回复调用。结构投影失败仍保留分析公开原文。正文使用 `plaintext-v1`，不依赖 `asked_target`、逐字正文匹配或可选 AgentState。正文先推送销售面板，完整分析在原消息水位下独立尝试保存；保存及回读失败不阻止 AUTO 正式发送。HUMAN 继续生成建议，客户不收到 AI 消息。真实模型空结果或通道故障可以没有回复，不生成承接语。

Python 负责 Agent 与 SOP 状态的生成、校验和恢复；完整 `AgentState` 与 `SOPRunState` 由 Java 随原请求原子落盘至 `.agentscope/web-store.json`：任务字段 `reception_input`、`reception_result`、`reception_status`、`reception_delivery_status`，客户字段 `reception_runs[conversation_id]` 保存当前主导流程，`reception_sop_runs[conversation_id][sop_run_id]` 保存独立运行记录。Python 不另写共享业务文件。历史客户首次进入 Python 时从正式历史恢复事实，原 Java workspace 保留；后续恢复 Python 状态，仍以当前业务历史为准。服务重启不重跑历史请求。

### 回复审查实验

`scripts/reply_review.py` 使用 `deepseek-flash`、温度 `1.0`、非思考模式，在本轮回复生成后检查上下文衔接、当前诉求、重复提问、回应与引导次序及表达。需要时直接输出完整改写稿，合格时逐字保留原稿；只向销售面板与正式发送层提供最终稿。原固定全文保持不变，仅允许调整既有指引允许的尾句。审查 Agent 每轮独立，不保留跨轮状态；单次最多 20 秒，超时、异常或无效结果保留原回复。

实验配置为 `config/reply-review.json`，随代码默认开启；每轮重新读取，关闭后不调用审查模型。以下命令在仓库根目录执行，修改开关无需重启服务：

```sh
.tools/sop-venv/bin/python scripts/reply_review.py --disable
.tools/sop-venv/bin/python scripts/reply_review.py --enable
.tools/sop-venv/bin/python scripts/reply_review.py --status
```

环境变量 `SALES_REPLY_REVIEW_ENABLED=0/1` 优先于文件配置；文件缺失或无效时关闭。完整边界、效果对照与移除方法见 [回复审查实验](docs/reply-review-experiment.md)。真实模型回复效果由人工测试，本次自动验证仅使用离线替身。

### 首次咨询采集

本期注册 `first_consultation`，版本 `1`。原生流程包含欢迎回执确认、六项多轮采集两个里程碑：不适部位、持续时间、症状、相关疾病情况、当前用药、本品使用经历。客户一条消息可填多项；已回答、不清楚、拒答和已问未答均不重复盘问。症状、疑似、条件和客户报告的诊断保留原文限定。

每轮默认追问一项，措辞由接待 Agent 根据上下文组织。顺序为前四项必问（不适部位、持续时间、症状、相关疾病），再从受凉劳累加重、晨僵、旧伤、活动影响中随机选一项，最后询问当前用药、本品使用经历。前四项全部回答才进入随机问题；含未知、拒答或已问未答时跳过随机问题，继续最后两项。随机问题全程主动问 0～1 项，已答已问的项目不参与抽取，同一会话重复计算保持相同选择；已开始最后两项的历史流程继续原进度。客户主动提供的信息全部记录。问价、规格或购买方式优先回答，不要求先填完六项；停止、暂停、转人工时停止采集，只有客户明确恢复时继续。

六项都有回答则完成；含未知、拒答或已问未答则记录缺项结束。结束采集后按下述资格条件选择复购流程，结束采集不代表销售成交。欢迎语沿用业务发送回执和会话幂等，新建首次咨询使用已确认的恒古欢迎语，历史欢迎语正文及其他进线场景保留。

### 多 SOP 注册与版本

接待分析模型通过 `routing_decision` 选择采集后的产品、套餐或问诊流程，并保存目标、判断理由和客户原话。首诊与老客开场完成采集后执行该选择；已进入销售流程但关键情况未知或拒答时，也可由模型转向医生评估邀请。Python 与 Java 核对注册流程、客户归属、原话来源、运行身份及发送回执，不再用客户措辞白名单复判模型选择的业务方向。原流程及状态归档保留；选择问诊流程只表示邀请，不能替代客户同意或实际预约结果。

分析状态 `refused` 专指客户拒绝回答，`unknown` 表示不知道；销售事实的 `declined` 表示明确否定，首诊采集的否定事实仍是 `answered`。客户拒答某项资料时，不推断其拒绝购买或问诊；无法可靠继续套餐的情况主动邀请医生评估。明确暂停、停止、人工接待、拒绝购买或拒绝问诊的决定继续生效。旧状态保留，不批量改写历史 `declined`；模型可以结合当前消息和原始历史继续选择后续流程。

`scripts/intake_sop.py` 的 `SOPDefinition` 注册流程工厂、状态投影、完成后更新和实际提问确认回调；`scripts/reception_agent.py` 使用注册的字段与提示组织接待。每次运行绑定 SOP 标识、版本和原生运行 ID。未知流程、跨会话状态及直接替换运行版本会被拒绝。

所有接待回复场景统一追加 `REPLY_STYLE_PROMPT`，按用户提供的八条表达规则组织可自由生成的客户可见文字，覆盖首次咨询、自然聊天和各业务 SOP。规则约束假对比句式、破折号补充、提示语冒号、空转导语、服务拟人比喻、指定开头、五类翻译腔和名词化表达。固定话术及服用指南仍按原文输出；商品资料标签、资料清单、必要步骤、完整链接、业务事实、提问目标和完成条件作为生成输入及独立状态依据；回复为纯文本，不进行结构化正文准入。表达规则仅加入回复提示词，不用于信息提取或发送后的文本替换。

所有回复统一使用 `scripts/reply_guidance.py` 的上下文回应策略。先完整回答客户当前请求，普通销售轮次再接一个与当前话题相关的问题或下一步引导；`question_target=null` 表示没有业务确认目标，仍可承接当前话题。必要的 SOP 采集、套餐确认、报价确认和资料请求仍围绕当前一个业务目标执行。各 SOP 和指定原文用 `body_requests_response` 声明正文是否已提问、索取资料或给出办理步骤；已请求回应时使用正文原有引导，其他允许引导的轮次在完整正文后追加一句钩子。投诉、退款、人工、暂停、停止和办理操作继续当前流程。正式送达观察确定实际问题；之后的简短“好”只回答最近实际发出的确认问题，不确认旧套餐、报价或预约。自然聊天、致谢和暂缓按当前语境承接，保留挂起 SOP 位置。此策略不增加正文准入检查。

用户提供的真人回答由 `scripts/human_response_templates.py` 保存原文，`scripts/human_response_policy.py` 在现有节点上选择正文。原文正文直接渲染，模型只生成允许追加的钩子。套餐数量和金额读取现有商品表；客户明确选择优先，客户明确表述陈旧骨伤或反复时推荐 3 疗程，其余默认 2 疗程。完整映射与验收说明见 [指定真人回答接入说明](docs/human-responses-sop-20261020.md)。

回复表达边界使用 `contextual-conversation-guidance-v5`。普通 SOP 节点的 `projection.response_text` 是参考表达，回复 Agent 必须结合当前客户原话、接待建议、情绪及已有对话自然回应，保留商品事实、业务条件和本轮问题目标。`verbatim_source` 按具体来源和节点标记原文，不再按整类 SOP 锁定正文：用户指定真人回答、退款原文、完整服用指南、赠品和疗效原文、老客两个开场问句、效果一般的既定示例、其他用药的既定双分支、医生短介绍及配置的预约正文仍保留全文。既有暂停、停止和转人工控制文案继续生效。`fixed_body=null` 时允许改写普通参考正文；禁止销售钩子不限制对当前问题的回应和必要澄清。参考正文声明的问题或办理步骤仍保留其目标，措辞放开不表示已送达或客户已确认。原文由运行器直接保留，模型仅生成允许的后缀；可选回复审查使用同一 `fixed_body` 保护边界。该调整不改变事实采集、SOP 转换、套餐选择、业务权限或发送回执。

表达边界离线检查：`PYTHONPATH=scripts .tools/sop-venv/bin/python -m unittest test_reply_expression_boundary test_reply_guidance test_reply_question_semantics test_human_response_integration test_reply_review`。合成输入与隔离模型验证保存在 `outputs/reply-expression-boundary-20261020/`，不代表真实客户发送或线上部署验收。

所有接待阶段的 `reply` 和 `reply_prepared` 均注入当前商品表 `catalog`，并统一追加 `PRODUCT_FACTS_PROMPT`，覆盖首次采集、其他用药、问诊、退款、购买、复购及自然聊天。商品表与服用指南来自 `scripts/repurchase_sop.py` 及 `scripts/repurchase_usage_guide.json`；恒古骨伤愈合剂 1 个疗程为 6 瓶、12 天，2 个疗程为 24 天，3 个疗程为 36 天。首次使用、预防保健和首诊选购保留各自的图片、入口、默认套餐与赠品资料。商品资料不写入客户事实，不推算实际服用时长，不绑定咨询数量为购买选择；商品问答直接自然表达商品信息，内部仍按当前 `catalog` 取数，客户回复不带资料来源或取数过程说明；服用指南使用已配置的原文；固定问诊步骤、适用性判断、流程进度和发送回执规则继续生效。

首购、其他用药与复购共用瓶装及疗程标签：1、2、3 瓶按瓶数表达，6 瓶及以上保留商品表中的疗程与瓶数。小瓶装报价说明瓶数、商品资料对应天数、优惠价和节省金额；单瓶使用已确认的自然话术。客户确认后的瓶装入口完整保留购买地址、预约开方、数量与金额核对、信息和收货地址、提交订单步骤。

### 退款 SOP

注册 `refund_after_sales`，版本 `1`，定义位于 `scripts/refund_sop.py`。客户本轮明确提出退款、退货或取消订单时，可从现有九个销售、采集或问诊 SOP 进入，无需先完成原流程。创建独立退款运行，保留原运行、客户原话、槽位及请求绑定。否定、假设、转述和仅询问已申请退款的进度不触发新进入；明确投诉、要求人工、暂停或停止沿用现有接待控制。

本次退款订单的处方、出库、发货、签收、拆封、服用和退款原因均以当前及历史客户消息为事实依据（`fact_basis=customer_messages`）。已提供的信息直接复用，客户更正时保留旧证据并采用新表述。只补问决定分支的一项缺失事实，未提供或不知道的状态保持未知。该流程不查询或等待订单、药房、退款、补发接口返回。

六类场景为未开方未发货、已开方未发货、已收货未拆封、已拆封服用、禁忌人群不知情下单、漏发破损。模块直接保存13段分支全文和1段通用安抚全文，回复通过专用结构化校验逐字输出；支持原话术中的多个问号。坚持退款与强烈不满分别记录：未开方、已开方、漏发破损的第二版由坚持退款触发，未拆封收货的第二版由强烈不满触发。强烈不满时可在对应全文前添加通用安抚全文。

完成依据为 `completion_basis=conversation_only`：对应话术输出即记录本轮节点完成，继续等待客户新消息；补问、补充状态、坚持退款可以连续推进。消息发送和上游接待状态沿用现有链路，`HUMAN` 下仍保留回复建议并遵守现有发送控制。话术输出不生成实际退款或补发结果。

验证命令：

```sh
.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_refund*.py'
.tools/sop-venv/bin/python scripts/check_refund_model.py
.tools/sop-venv/bin/python scripts/build_refund_contract_fixture.py
./mvnw -q test-compile exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.PythonReceptionRefundContractCheck -Dexec.args=outputs/refund-sop-implementation-20261018/native-boundary.json
```

真实模型检查使用隔离合成会话，覆盖13段分支、安抚前缀、连续补问和客户更正，不调用客户业务接口。逐轮原文、分析、分流及完整回复位于 `outputs/refund-sop-implementation-20261018/model-replay.json`。

### 无症状的预防保健咨询

注册 `preventive_care_consultation`，版本 `1`，定义位于 `scripts/preventive_care_sop.py`。首诊中客户明确当前没有不舒服时，确认是否单纯想预防保健；两项客户原话均已明确后，首诊以 `preventive_care` 结果结束，创建独立保健咨询运行。已有完整表述不重复确认，不继续追问疼痛时长，不把无症状记为无疾病；转述他人、假设和单纯未确诊不能作为分流依据。

流程介绍产品与处方药适用范围，说明是否需要用药由医生评估。客户询价时从统一商品表取数，默认1个疗程、6瓶、商品表周期12天、456元、省78元；客户明确指定其他套餐时使用该套餐。询价和报价后的“好”不触发购买入口。客户明确索取入口时提供 `https://m.xcjk.com/pages/prod/prod?prodid=274967&clientId=LSKV0E&m=` 预约开方，只有医生评估适用并开具处方后，再核对套餐和提交订单。入口发送不代表已预约、已开方、下单或支付，系统保持这些交易状态未知。

介绍与入口的已发送状态由原请求发送回执确认，重复回执幂等；暂停、停止、转人工及暂缓购买按原话生效。客户补充症状、诊断或否定保健意图时，创建新的首次咨询运行重新采集和分流，保留原首诊、保健咨询、客户原话及请求绑定。`prepare/reply_prepared` 使用同轮分析和转换结果。

验证命令：`.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_preventive_care_sop.py'`、`.tools/sop-venv/bin/python scripts/check_preventive_care_model.py`、`./mvnw -q test-compile exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.PythonReceptionPreventiveCareContractCheck -Dexec.args=outputs/preventive-care-20261016/replayed-fixtures.json`。真实模型检查只使用隔离合成会话和合成发送回执，不写入客户业务数据，证据位于 `outputs/preventive-care-20261016/`。

### 首次咨询后的选购沟通

注册 `first_consultation_purchase`，版本 `1`，定义位于 `scripts/consultation_purchase_sop.py`。首次采集完成或带缺项结束后，客户明确没用过恒古骨伤愈合剂时，直接进入产品介绍和后续推荐流程，切换原因为 `first_use_introduction`。客户本轮主动咨询产品、价格、套餐或购买方式时，沿用当前诉求对应的答疑和购买步骤。未使用事实与客户的推荐请求、套餐选择、套餐接受分别保存。既有疾病分流、负面使用反馈、复购及其他用药专门分支优先；不把未知本品使用史判断成未使用过。当前明确用过本品、暂停、停止、转人工、使用异常或暂缓购买会阻断入口。

默认方案为2个疗程、12瓶、24天、852元，比原价省216元。产品介绍和报价分别记录实际发送状态；已发产品介绍的其他用药流程可在客户询价时进入本流程，先回答咨询对象的价格。旧 `first_use_recommendation` 运行进入时继承已选套餐、介绍、报价、入口和售后进度；不覆盖客户已选择或已报价的其他数量。正在使用其他药物的信息新增或更正时，转入原用药专门分支。原其他用药流程中“明确套餐并索取入口”的既有快捷购买路径继续保留。

产品介绍与普通适用范围答疑同轮包含产品说明、已采集的客户症状及当前套餐建议，围绕是否继续了解套餐提问；完整报价仍在后续节点发送。症状联系只引用已有原话，不推定个体可以服药或承诺疗效。客户已有骨折等商品范围内背景时，普通“这个药适合我用吗”先在本流程回答；明确要求医生评估或出现需评估的实际风险时，再按事实分流问诊。推荐、接受、报价和入口分别由实际正文、客户证据及发送回执确认。

节点为补充当前治疗（仅信息缺失时）、产品介绍、完整报价、价格异议、下单入口。价格异议在首购、复购、效果一般复购及其他用药内部购买中共用三段沟通：首次嫌贵先共情并拆解当前方案价值；该段已实际发送后仍嫌贵，说明一个疗程或按瓶购买的低投入选项；客户明确不买时体面结束，直接尊重其决定。仅再次嫌贵不推断为拒绝购买；普通询价、感谢和闲聊不消耗下一段。价格异议话术不是套餐确认问题，客户仅说“好”不能确认旧报价。客户明确选择、接受已报套餐或索取入口时，继续相应购买步骤。

话术定义在 `scripts/price_objection_policy.py`，套餐比较段允许接待 Agent 按上下文表达，单价、赠品数量和价值取当前套餐与商品表，首购不称老用户复购；小瓶装没有赠品时省略赠品及内外搭配说明。89元是单瓶原价，不能当作当前按瓶购买优惠价；不固定使用71元或赠1盒。客户改变套餐时清除原报价确认，按新套餐报价，不重置本次异议沟通顺序。两项进度分别记录当前建议段与正式顾问正文中已观察发送的段；生成草稿或仅收到发送回执不推进下一段。入口交付后等待客户下单反馈，复用原发货、收货和使用时间节点。

所有介绍、报价、赠品说明和入口进度由原请求的正式发送回执确认；生成草稿不能推进确认节点。切换保留原运行、客户原话证据、请求绑定及新旧运行ID；`prepare/reply_prepared` 复用同轮分析和切换结果。客户自述下单和实际订单、支付结果分别记录。

验证命令：

```sh
.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_*sop.py'
.tools/sop-venv/bin/python scripts/check_consultation_purchase_model.py
./mvnw -q test-compile exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.PythonReceptionConsultationPurchaseContractCheck
```

第二条命令只做隔离合成会话的真实模型检查，使用合成发送回执，不调用客户业务接口。证据写入 `outputs/consultation-purchase-20261016/`。

### 历史复购与周期外老客开场

注册 `repurchase_opening`，版本 `1`，定义位于 `scripts/repurchase_opening_sop.py`。新建会话的业务场景为 `repurchase`（历史复购）或 `outside_cycle`（周期外老客）时，欢迎语后使用本入口；首次咨询仍从 `first_consultation` 开始。场景依据认证客户资料，缺字段时从企业、客户、会话完全匹配的原创建回执恢复，不能从欢迎语文字或订单推断。已有会话继续恢复其保存的运行，不重写客户进度。

开场后的两个必采集目标依次为：

1. `recovery_status`：您现在恢复得怎么样？
2. `usage_feedback`：之前服用的感觉效果如何？

正常采集逐字发送当前原问句，一轮只问一项；客户主动说清的信息直接记录，可在一条消息中回答两项。明确不知道、记不清或拒答保留原话，沉默和普通“收到”不能补全。当前恢复状况与之前服用效果分别保存，不能由仍有症状推断本品无效，也不能由订单或老客场景推断本人实际服用。正式发送回执才记入已问，重复回执幂等；自然话题保留进度，暂停、停止、转人工和用后异常优先。

两项均有客户原话、原生开场运行结束后，依据已确认使用史沿用既有复购和负反馈流程；新建独立后续运行并保留开场原话、原运行及请求绑定。已采集的当前恢复与使用感受直接复用，后续不重复询问。商品、套餐、报价、入口及负反馈处理规则沿用原配置。

离线检查：`.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_repurchase_opening_sop.py'`。隔离真实模型回放：`.tools/sop-venv/bin/python scripts/check_repurchase_opening_model.py`，仅使用合成会话和合成发送回执，不调用客户业务接口；证据位于 `outputs/repurchase-opening-20261019/`。Java 场景及协议检查：`./mvnw -q test-compile exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.PythonReceptionOpeningContractCheck -Dexec.args=outputs/repurchase-opening-20261019/native-commands.json`。

### 老客户回访与复购

注册 `repurchase_positive_feedback`，版本 `1`。`first_consultation` 的采集结果为 `complete` 或 `incomplete`，且原生运行已完成后，依据客户原话确认 `used_before`（使用过本品）肯定时，进入现有复购 SOP 的独立运行。效果评价或购买意愿未明确时先回访；效果好且当前想复购均已明确时沿用原路径。明确负面使用反馈进入现有负面反馈流程。同轮最后一项回答即可触发；也支持采集结束后的后续消息触发。暂停、停止、转人工、暂缓购买或使用异常时不进入。条件句、否定、更正和顾问话术不能作为客户肯定事实。

`scripts/repurchase_sop.py` 保存完整商品表及流程。沿用首次咨询槽位和客户证据；回访依次了解过去购买数量或疗程（`collect_courses`）、实际使用时长（`collect_duration`）、当前情况（`collect_current_condition`）、使用前后变化（`collect_feedback`）。每轮只问一项，已有事实直接复用，首次咨询已明确的当前症状不重复问；明确不知道或拒答时保留原话并跳过该项，沉默不补全。购买数量不等于实际服用时长，“现在还是腰痛”不等于产品无效。回访后承接推荐套餐、完整报价、发送入口；明确效果好且想复购或已选套餐、主动要入口时保留既有购买路径。默认推荐 2 个疗程 12 瓶、852 元；客户指定数量时使用相应套餐。未知数量需澄清，变更套餐会清除旧报价确认。客户主动要入口且套餐明确时可直接提供；套餐未明确先确认数量。暂停购买持续有效，明确恢复购买后再推进。使用异常优先处理。

本次回访检查：`.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_repurchase_followup.py'`。隔离真实模型检查：`.tools/sop-venv/bin/python scripts/check_repurchase_followup_model.py`，使用合成首诊状态和发送回执，不调用客户业务接口；证据位于 `outputs/repurchase-followup-20261016/`。

发货答疑（`shipping_info`）回答客户当前询问的发货和物流问题，复购路径保留“我的订单”入口 `#小程序://标邦云/oLTVPszd5no2m8f`。完整指南有三种当前触发条件：客户明确已下单、明确已收货，或询问服用方法、用量、忌口和索要指南。前两种直接进入 `send_usage_guide`，纯用法咨询进入 `answer_usage_guide` 并保留原业务进度；均不等待物流确认。同轮另问物流或赠品时先保留相应答复，再附完整指南。仅询问物流时原有答疑后确认发送指南的路径仍可用。固定引导、服用方式及忌口全文保存于 `scripts/repurchase_usage_guide.json`，版本为 `2026-10-20-v3`；正文随本次待发送动作冻结，正式回执与独立交付观察才确认已发。"收到货怎么吃"不表示已经收货或开始使用。发送指南后等待客户反馈；只有客户明确报告已开始使用、给出实际开始时间时才更新对应事实，更正会清除失效记录。

恒古骨伤愈合剂为 25 mL/瓶，原单价 89 元。1/2/3/6 瓶优惠单价 76 元；12/18/24 瓶为 71 元；30/36/42 瓶为 67 元。售价分别为 76/152/228/456/852/1278/1704/2010/2412/2814 元。按本次购买套餐，1—3 个疗程赠 1 盒田七镇痛膏，4—7 个疗程赠 2 盒；小数量无配置赠品。套餐周期沿用商品表。购买入口为 `https://m.xcjk.com/pages/prod/prod?prodid=274967&clientId=LSKV0E&m=`，小程序内页面和交易结果需另外核实。

复购客户询问田七镇痛膏时，`gift_inquiry` 只引用本轮问题，进入 `answer_gift_introduction`，逐字发送 `scripts/repurchase_sop.py` 中用户于 2026-10-19 提供的 `GIFT_INTRODUCTION` 全文。共享商品资料 `repurchase_gift` 保存这份原文及赠品价值 48 元。该答疑覆盖老客开场、复购及效果一般的复购流程。单独询问赠品及其发送回执保留原采集、套餐、报价、接受、入口和售后进度；同轮明确改选套餐、确认购买或报告下单、收货时，先按原证据规则记录实际状态，本轮仍只发送赠品介绍，不将答疑回执算作报价、入口或发货说明已发送。不附加追问或购买链接。答疑后的“好”只承接答疑，明确恢复后再继续原流程。

定向离线检查：`.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_repurchase_gift.py'`。验证使用合成会话与回执，不代表真实客户发送或生产服务已加载。

首购客户询问同一赠品时，使用 `FIRST_PURCHASE_GIFT_INTRODUCTION` 全文，福利句为“这个赠送是咱们的优惠套餐专享福利哈”；其余介绍沿用用户原文。共享商品资料 `first_purchase_gift` 保存首购版本，`repurchase_gift` 保留复购版本，回复输入中的 `gift_introduction` 按当前接待路径选择。首购入口、首次使用推荐、首诊选购、其他用药咨询及保健咨询均可先回答赠品问题，保留原采集和购买进度，赠品回执不代替主药介绍、报价或入口回执。同轮另有明确购买、数量变更或下单反馈时，继续按原证据规则保存。首购专项检查：`.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_first_purchase_gift.py'`。

切换结果附带 `transition` 与 `previous_sop_run`。Java 校验唯一允许的切换、原客户证据、旧运行结束状态、原请求绑定和新旧运行身份；先归档首次咨询的最终状态，再保存当前复购运行。prepare 的切换结果在 reply_prepared 中复用，不重复分析；当前主导流程仍只在回复成功后写入。套餐接受和报价确认只承接已发送成功的对应消息；重复回执幂等。入口发送后进入待下单，客户自述下单不推定订单或支付成功。历史请求、旧运行版本和已有业务数据保留。

### 购买过程中的套餐答疑

首次使用、其他用药、首诊选购和复购四条流程均区分本轮咨询与客户选择。`package_duration_inquiry` 仅引用当前客户原话，记录套餐可用多久；`price_inquiry` 保留包括数量的完整问题。“3个疗程多少钱”“三个疗程可以吃多久”只确定 `answer_package`，不写套餐选择或接受。明确“买1个疗程”才改变购买数量；答疑后的“好的”只承接答疑，不确认更早的报价。

周期和价格答疑优先于等待下单，复用 `resume_stage` 和 `answer_package`，保持 `purchase_package`、已报价、已接受及已发入口的状态。商品表3个疗程对应18瓶、36天。答疑的发送回执不推进推荐、报价、入口或售后节点。指代不明时仅澄清咨询对象；历史消息和当前选择不能覆盖明确的本轮咨询数量。

仅索要购买入口且未选择套餐时，`send_general_entry` 提供完整入口及操作步骤，不指定默认套餐。正式回执确认后标记 `general_entry_delivered` 并等待客户，不写某套餐的 `link_package`。本轮明确选购数量、同意选用已送达套餐或确认已送达报价时，直接进入 `send_entry`，同轮提供完整购买链接和预约开方步骤，不再要求额外确认一次或主动索要链接。尚未发送所选套餐报价时，同时说明当前数量和金额；已经发过的报价不重复整段介绍。仅表示想了解套餐仍作信息咨询。默认推荐数量和已定稿介绍保留，非法数量变更继续清除旧套餐绑定并澄清。

新增状态使用可选字段和默认值，旧会话可继续；冻结的旧 `prepared` 仍执行原上下文、保存状态、投影和请求归属校验，发布前须核对在途准备结果。`HUMAN` 沿用原建议保存与发送门控。

定向验证：`.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_purchase_questions.py'`。隔离真实模型回放：`.tools/sop-venv/bin/python scripts/check_purchase_questions_model.py --output <输出JSON路径>`，仅使用独立会话和合成回执，不调用客户业务接口。模型回放的输入前缀、实际模型轮次及原始三阶段命令分别留存，不能将合成状态当作真实客户发送验收。

### 使用过、效果一般的承接与巩固复购

注册 `repurchase_moderate_feedback`，版本 `1`，定义位于 `scripts/moderate_feedback_sop.py`。客户本人明确用过本品并评价“效果一般、感觉一般、效果不太明显”时，保存独立事实 `moderate_feedback`。首次咨询结束或老客开场两项采集完成后进入独立运行；复购过程中补充该评价也可进入。保留来源运行、原话、槽位与请求绑定，已有套餐、报价和购买入口进度继续复用。

按用户提供的示例推进四个节点：

1. `acknowledge_feedback`：承接疗程调理，了解现在身体情况，提供后续周期、忌口、居家养护及指南意向。已有明确当前情况时直接复用。
2. `offer_package`：客户反馈“我现在还是腰痛不舒服”后，承接推荐24天2疗程标准套餐，不在本轮完整报价。
3. `send_entry`：推荐正式送达后，客户说“那继续吃看看”或明确选购数量，同轮说明所选套餐数量和金额并发送当前完整购买入口，指导预约开方、选择套餐、填写信息和地址、提交订单。2疗程对应24天、12瓶、852元、省216元，赠品总量为1盒田七镇痛膏。主药单位为“瓶”，赠品单位为“盒”。
4. 历史 `quote_package` 已实际送达的会话，客户说“好”继续进入 `send_entry`，保留原套餐且不重复完整报价。入口送达后等待客户操作，不推定已预约、开方、下单或付款。

固定承接、推荐、报价和入口话术按本次示例保存。仅“现在还是腰痛不舒服”不表示产品无效或用后异常；明确“没有效果、没有改善、效果不好”继续走原负反馈流程，同轮强负反馈优先于一般评价。暂停、停止、人工、暂不购买和用后异常阻断促购；退款可直接进入原退款SOP。询问其他疗程的价格、天数只作答疑，不改变已选套餐；改变或无效数量清除旧报价确认。自然话题保留进度，答疑后的“好”不确认旧报价。消息生成、准备结果和正式送达分别保存，重复回执幂等。

离线检查为 `.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_moderate_feedback_sop.py'`；跨语言样本生成 `.tools/sop-venv/bin/python scripts/build_moderate_feedback_fixture.py`，Java检查 `./mvnw -q test-compile exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.PythonReceptionModerateFeedbackContractCheck -Dexec.args=outputs/moderate-feedback-20261019/native-boundary.json`。隔离真实模型回放为 `.tools/sop-venv/bin/python scripts/check_moderate_feedback_model.py`，只使用合成首诊状态和合成回执，不调用客户业务接口；结果保存于 `outputs/moderate-feedback-20261019/`，以文件中的实际状态为准。

### 使用效果不佳的分流与疗程沟通

注册 `consultation_negative_feedback`，版本 `1`。客户原话明确 `used_before` 与 `negative_feedback` 后，在 `first_consultation` 原生运行结束（`phase=completed`，采集结果为 `complete` 或 `incomplete`）后，切换到独立问诊运行。采集中提供的使用经历与负反馈先保存，结束后复用；结束后的后续消息补齐入口条件也可触发。原运行按完成状态归档，保留原运行 ID、版本、请求及客户证据。暂停、停止或转人工时不切换。复购回访中明确效果不好时，也可从 `repurchase_positive_feedback` 的 `negative_feedback` 节点切入本流程，新建运行并保留复购及首诊历史链；使用异常先停止促购。

原有症状、无改善评价和用药后新出现或加重的不适分别保存。“喝完没效果”不表示用后不适；尚未了解时先确认是否出现过用后不适。客户明确没有用后不适，按已确认业务规则先解释疗程，再推荐2个疗程，不在该轮提前报价。推荐实际送达后，客户接受、询价、指定数量或索要入口时，进入独立复购运行继续报价及购买步骤；保留原始负反馈，不补写正面疗效。最新异常、未知更正、暂停和转人工仍优先，旧的否定不能覆盖新的用后异常。

客户报告用后异常或明确选择问诊时，复用已有使用时间、使用时长和反馈，只补缺项，持续异常先引导专业评估，再邀请在线问诊、按免费问诊及购药付费规则解释费用。取得明确同意后发送“好的，我先把曹医生的介绍发您，您可以了解一下。”，前端在该引导消息后追加医生介绍图片 `/doctors/cao-yi-introduction.jpeg`，再收集年龄、性别、手机号、想调理的症状和过敏史五项建档资料。负反馈投影的 `doctor_intro_text` 为该短引导，`doctor_intro_image` 为图片路径；仅原消息正式回执确认后标记已发送并继续推进。客户拒绝预约后保持暂缓，明确恢复才继续。

产品介绍、推荐、适用性、效果和价格问题按本轮诉求回答；问答不确认旧套餐或报价，客户仅回复“好”不触发旧购买入口。其他用药只问缺少的具体药名，已答、不清楚、拒答和已问未答不循环追问。复购推荐先介绍套餐方向，完整报价另行发送；嫌贵按价值说明、低投入选项、明确拒绝后结束的顺序沟通，不自动替客户改选套餐。客户结束后主动提出新的明确业务请求可重新沟通；人工接待仍以上游状态为准。

本轮明确退款时进入上述退款 SOP。明确投诉或要求人工时，SOP停止销售推进；Java核对本轮绑定和原文证据后，通过原业务接待接口确认HUMAN。无法确认时禁发并保留原事件待核对，不以生成话术代替转接。问诊、预约、退款执行能力保持原有范围。

本流程按用户确认执行问诊话术。年龄、性别、手机号、想调理的症状、过敏史按客户原话跨消息累计，客户连发或打断旧回复时，统一补提全部未答消息的资料并保留各自原话来源，当前更正优先。已有症状直接复用，只补问缺项；明确不知道或不方便提供的内容保留记录，不重复索取，也不算资料齐全。五项均有明确回答后直接发送登记需求话术，无需客户再说“填完了”；客户主动表示“已填完”的原有路径继续保留。随后按节点提供用户配置的医生问诊入口 `https://m.xcjk.com/package-studio/pages/doctor/index?doctorId=865&m=&clientId=LSKV0E&safeguardPageReload=1`。资料收齐、入口发送成功与实际问诊、预约结果分别处理。

### 首诊疾病分流至互联网医院

注册 `internet_hospital_referral`，版本 `1`，定义位于 `scripts/internet_hospital_sop.py`。`first_consultation` 收到客户明确的本次疾病情况，分析为不属于骨关节炎、腰突、骨折、类风湿这类问题时，记录带客户原话的 `disease_referral`，提前以 `outcome=referral` 结束首诊，切换到独立运行。该分支不处理疾病未知；客户明确不知道自己诊断时进入下述独立流程。只有症状、疑似或假设、他人疾病，以及同时有上述疾病和其他疾病且主诉未明时继续首诊采集。更正疾病时清除未同步更新的旧分流信号。此分支优先于商品推荐、复购和其他用药分支；暂停、停止、转人工时不切换。原运行、客户证据、请求绑定及已采集资料保留。

对话按四步推进：邀请预约 → 客户同意后发送“好的，我先把曹医生的介绍发您，您可以了解一下。”，前端追加医生介绍图片 `/doctors/cao-yi-introduction.jpeg` → 客户表示了解后仅索取尚缺的建档资料 → 五项资料齐全或客户明确表示“填完了/都发了”后，发送“好的，稍等，我先建档约医生，约好给您回复哈”，随后在同一回复中发送“已经帮您约好了，点这个链接进来哈”及 `https://m.xcjk.com/package-studio/pages/doctor/index?doctorId=865&m=&clientId=LSKV0E&safeguardPageReload=1`。医生介绍节点正文仅含短引导语，投影提供 `doctor_intro_text`、`doctor_intro_image` 和基于实际发送记录的 `doctor_intro_status`。最后两段在同一次回复中交付，不要求客户额外回应等待话术。每次确认仅推进最近已发送的对应步骤，拒绝预约时停止追问，明确同意后可继续。

建档阶段使用上述五项资料累计及缺项规则；五项均有客户原话支持时直接进入建档预约话术与问诊入口，不要求额外声明完成。客户确认已了解已送达的医生介绍时，若资料已齐全，同轮衔接下一步，不重发空表。客户主动声明“填完了/都发了”的原有路径保留，单张照片或单项资料的完成不当作全部完成。

本 SOP 的完成依据为对话走通（`completion_basis=conversation_only`），不核验实际表单、照片、建档操作或预约结果。最后一条回复发送成功即完成原生运行；消息发送失败时保留待发送节点。重复发送回执幂等，恢复时保留原运行 ID。`prepare/reply_prepared` 复用同轮分析和转换结果。

互联网医院分流与诊断不明转问诊 SOP 的旧 `prepared` 若仍停留在医生介绍节点，且运行状态、事实和待确认目标一致，生成回复时使用当前短引导语与图片投影；仅更新该节点文案及展示字段，保留原运行、请求绑定和发送记录。

### 诊断不明转问诊 SOP

注册 `consultation_unknown_diagnosis`，版本 `1`，定义位于 `scripts/unknown_diagnosis_sop.py`。客户在 `first_consultation` 明确说不知道自己的诊断或疾病时，分析同时记录同段客户原话的 `diagnosis=unknown` 和 `diagnosis_unknown` 信号，立即以 `outcome=unknown_diagnosis` 结束首诊并创建独立运行，保留原运行 ID、请求绑定和已有资料。不等待剩余采集问题；仅字段为空、仅有症状、疑似、他人情况、拒答或仅表示未确诊不会触发。纯“不知道/不清楚”仅承接最近已实际发送的诊断问题。纠正诊断时清除未同步更新的旧信号，暂停、停止或转人工时阻断切换。

对话依次为邀请对接医助 → 同意后发送上述短引导语，由前端追加同一张曹医生介绍图片 → 客户确认了解后仅索取尚缺的建档资料 → 五项资料齐全或客户明确表示“已填完/都发了”后，在同一回复中发送建档预约话术、已预约话术及问诊入口。复用上述问诊对话节点、资料累计规则及医生介绍投影，单次确认只推进已发送的当前步骤。完成依据为 `conversation_only`：不核验表单、照片、实际建档或预约结果，最后一条回复经消息回执确认即完成；重复回执幂等，恢复保留原运行。

建档专项回归：`PYTHONPATH=scripts .tools/sop-venv/bin/python -m unittest test_consultation_archive`。真实模型隔离回放：`.tools/sop-venv/bin/python scripts/check_consultation_archive_model.py`，覆盖部分资料后仅补手机号、补齐直接推进，以及三个问诊分支的被打断消息合并；身份、消息与发送回执均为合成数据，不调用客户业务接口。

隔离检查：`.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_unknown_diagnosis_sop.py'`；真实模型合成会话检查：`.tools/sop-venv/bin/python scripts/check_unknown_diagnosis_model.py`；跨语言协议样本：`.tools/sop-venv/bin/python scripts/check_unknown_diagnosis_protocol.py`。这些检查不写入客户业务数据。

### 未使用过本品、正在使用其他药物 SOP

注册 `first_use_other_medication`，版本 `1`，话术和节点位于 `scripts/other_medication_sop.py`。客户明确没用过本品且正在使用其他药物时，从首次咨询或首次用药推荐切换到独立运行，不要求先完成首次采集。该分支优先于首次用药推荐，沿用原客户证据、槽位和运行归档。

先询问“您现在是在用什么药呢”；已经提供药名时跳过询问，贴膏药场景沿用具体膏药名字的问法。按现用药用途进入骨科相关或骨科无关分支，发送完整产品介绍及适应症说明。药名或用途无法判断时补充信息，更正药名后重新判断用途。

产品介绍发送确认后，客户询问适用性时承接开方医生评估口径，介绍九味药材配伍，并推荐了解3个疗程。随后在同一 `first_use_other_medication` 运行中完成报价、改选套餐、下单、发货答疑、完整服用指南、收货反馈及开始使用时间记录。3个疗程为18瓶、36天、1278元、省324元；改选1个疗程为6瓶、12天、456元、省78元。价格来自商品表，购买入口沿用当前配置。嵌套的 `purchase_state` 复用首次用药购买与售后规则，`flow_version=other-medication-purchase-questions-2026-10-18`；此路径保留原运行身份和已采集资料。

套餐推荐、完整报价、入口和指南仅在匹配正式发送回执与独立交付观察后确认，重复回执幂等。改选套餐清除旧报价和入口确认；商品表外的数量先澄清。客户当前明确已下单、已收货或询问用法均直接发送 `scripts/repurchase_usage_guide.json` 中的完整固定指南，指南正文与引导随待发送动作冻结；不再把物流确认作为必需条件。客户“买好了”记录为自述，不推定已支付。暂停、停止、转人工和使用异常仍优先；自然话题保留进度。

客户在介绍发送确认后直接明确有效套餐并索取入口，例如“1个疗程，给我链接”，仍可切换到独立的 `first_use_recommendation` 运行直接提供该套餐入口，保留原运行、证据和槽位。

运行检查：

```sh
.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_*sop.py'
.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_reception_agent.py'
DEEPSEEK_API_KEY=local-check-only ./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.PythonReceptionHarnessContractCheck -Dexec.classpathScope=test
DEEPSEEK_API_KEY=local-check-only ./mvnw -q exec:java -Dapp.mainClass=local.sales.PythonReceptionNativeContractCheck -Dexec.classpathScope=test
DEEPSEEK_API_KEY=local-check-only ./mvnw -q exec:java -Dapp.mainClass=local.sales.PythonReceptionTransitionContractCheck -Dexec.classpathScope=test
```

隔离真实模型检查使用 `.tools/sop-venv/bin/python scripts/check_repurchase_model.py`，结果写入 `outputs/repurchase-sop-model-check.json`。仅使用合成会话和合成发送回执，不调用客户业务接口；不等同真实客户下单、支付或小程序页面验收。

第5—7步的隔离真实模型检查使用 `.tools/sop-venv/bin/python scripts/check_repurchase_after_sales_model.py`，覆盖发货答疑、完整指南、收货确认及使用时间记录，结果写入 `outputs/repurchase-after-sales-model-check.json`。售后状态与恢复测试使用 `.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_repurchase_after_sales.py'`。

控制信号按 `current-message-control-v1` 规则仅依据当前客户消息。已成功发送“已用几个疗程”问题后，复购 `collect_courses` 阶段的纯疗程短答（如“2个疗程”）在原生结构化工具中限定 `continue/null`；历史复购意愿保留在 `sales_facts`，不作为本轮控制证据。含暂停、转人工、购买、链接或异常反馈的完整表达不套用纯疗程规则。其他控制证据也在结构化工具内检查是否属于本轮连续原文，外层原话校验保留。每个 Python 请求读取当前源码，该修复不需要重启 Java 服务。

回归检查为 `.tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_repurchase_control.py'`，覆盖原生结构化工具拒绝旧证据后接受本轮纠正、其他控制不被覆盖，以及 prepare/reply_prepared 绑定。对已留存的失败输入，可使用 `.tools/sop-venv/bin/python scripts/check_repurchase_control_model.py --request <request_id>` 做隔离真实模型回放；仅复制输入、另建回放请求编号，不重试原任务、不修改其状态、不发送客户消息，结果保存至 `outputs/repurchase-control-fix-model-check.json`。

`GET /api/health` 回读当前接待运行时及版本；`GET /api/reception/sops` 返回已注册流程。客户 `analysis/status` 的 `reception_sop` 提供当前流程状态和投递确认状态。隔离模型与假业务检查不能代替真实客户端到端验收。

## 实时结构图

打开 http://127.0.0.1:5178/harness-design.html 。单文件源码为 `frontend/public/harness-design.html`。
图中展示接口、队列、Harness、模型、工作区、消息存储、事件日志和业务网关；点击组件查看职责。
页面通过 `GET /api/harness/inspect` 每 2 秒回读本地任务及事件，不提交消息，不调用模型，不访问上游业务服务。
观察列表只包含当前 Harness 已记录的会话。可切换请求、显示增量、暂停或继续刷新。
历史事件与执行中状态分开展示；业务回复保存和同步回执分别确认。
直接双击 HTML 可以查看结构，实时数据需通过上述本地服务地址打开。

## 生产部署

生产镜像、独立 Compose、HTTPS 入口认证、密钥挂载、维护排空、状态迁移与回退说明见 [deploy/README.md](deploy/README.md)。源码打包入口为 `scripts/build_release.py`；隔离容器验证入口为 `scripts/check_production_container.py`。本地服务不会热加载 Java 适配，已有进程保持原运行版本。

## 网页聊天

```sh
cd /Users/zhongzifeng/Desktop/sales-agentscope
python3 scripts/local_services.py start
```

打开 http://127.0.0.1:5178/ 。点击「新建客户」，填写名称；选中客户后点击「客户对话」，在新打开的客户聊天页发送消息。
界面基于原接待工作台的客户聊天页，独立前端源码位于 `frontend/`，默认首页为完整的三栏销售工作台；`#/chat` 为客户聊天页。销售面板保留原布局，业务数据通过 Java BFF 接入 `https://ai-dev.xcjk.com`。

- 前端：`0.0.0.0:5178`，同源 `/api` 代理到 Java 接口。同一局域网设备可通过 `http://本机局域网IP:5178/` 访问。
- Java 接口：`127.0.0.1:8098`，入口 `src/main/java/local/sales/HarnessServer.java`。
- 全部 Harness 模型显式关闭思考（`ModelCreationContext.enableThinking(false)`），包括回复、5 个分析 Agent 及派生模型；DeepSeek 请求使用 `thinking.type=disabled`。
- Java Harness：2.0.4；Python AgentScope：2.0.9。接待模型 `deepseek-v4-pro`，五个 Java 分析模型 `deepseek:deepseek-flash`，Python 采集理解使用 `deepseek-flash`，密钥仅在后端加载。
- 本地客户、消息、幂等回执与任务状态：`.agentscope/web-store.json`。
- Harness 会话与长期记忆：`.agentscope/web-workspace/`，每个客户使用独立 userId 和固定 sessionId。

每条客户消息先保存并返回回执，模型生成在该客户的串行队列中执行。前端通过共享 SSE 显示模型正文增量，在同一个气泡中持续追加，生成结束保留完整正文。后端保存并回读原业务消息后，页面将该内容对应到正式历史记录，不重复追加或播放；刷新从已保存历史恢复。

同一浏览器、同一来源的工作台和客户聊天标签页共享一条 `/api/activity/events` SSE 连接。前端通过 Web Locks 选出连接持有页，再用 BroadcastChannel 分发通知；同页多个组件也复用连接。持有页退出、刷新或冻结后，其他订阅页自动接管；恢复连接和恢复可见时回读持久状态，断线期间保留可见页每 10 秒的兜底回读。浏览器不支持跨页协调能力时降级为每页一条连接。旧标签页需刷新才能启用共享机制。

客户列表采用前端分批渲染：首批显示 30 位，滚动至距底部 160px 以内或点击「加载更多客户」时追加 30 位。搜索、阶段、添加时间及接待状态筛选使用完整客户目录，切换条件后回到首批并重置列表滚动；客户目录刷新保留已展开数量，当前会话独立保留。此方案保留原全量分页读取，不减少客户目录的网络请求；同样应用于工作台和客户聊天页。

两个页面的聊天区优先显示最新 30 条消息并定位到底部。向上滚动至顶部附近时先展开已缓存的更早消息，再按 `before_seq` 请求每页最多 30 条历史；保留「加载更早消息」按钮。补入历史时保持原阅读位置，阅读历史期间不因新消息强制跳底；停留底部时继续跟随最新消息。仅限制渲染窗口，现有首批消息读取仍保留最多 50 条，用于原会话状态与发送回执核验；业务分析、幂等回读和消息正文均使用原数据。
重复 `client_message_id` 返回原回执；同一 ID 更换内容或发送到错误会话会拒绝。
服务重启时将中断任务标记为待核对，不自动重新调用模型。

业务客户列表、资料、画像、目标商品、订单、实时动态和知识库从业务 API 读取；本地 `harness-` 客户仍由本地 Harness 处理。业务旧会话由 Harness 回复。历史消息只作为上下文，不重放；从客户网页收到的新消息才创建任务。销售分析字段仍读取上游业务数据。
业务客户消息和 Harness 回复写入原业务会话，经上游 message_id / seq / 正文回读确认后，两张网页共同展示。原本地 `harness-` 客户仍使用本地消息库。

### 按进线场景发送欢迎语

前端创建业务客户成功后，使用原创建请求的 `scenario` 选择 `frontend/src/scenario-welcome.ts` 中的预配置文案。首次咨询沿用用户来源对应的既有文案；历史复购和周期外老客各有固定文案。前端冻结正文、原请求标识和会话身份，并在浏览器中保存发送请求。

`POST /api/business/customers/{id}/welcome` 是本地 Harness 转发入口，接收 `conversation_id`、`client_message_id`、`text`，复用既有上游 `/conversation/message/sync`，以 AI 发送者写入正式业务聊天记录。正文由前端选择，欢迎语不调用模型或销售分析。上游业务接口保持原样；业务凭据保留在服务端。

每个业务会话只接受一个欢迎语请求；已有消息或人工接待的会话拒绝补发。发送前取得 Harness 接待权，上游 HUMAN 用于暂停原自动接待，本项目仍显示 AI 接待。回执与正文回读确认后返回 `status=visible`、正式 `message_id` 和 `seq`。首条客户消息沿用现有分析和回复流程，正式欢迎语会进入历史上下文。

重复发送与服务重启复用原正文、消息标识和回执；发送结果不明时保留请求，工作台重新加载后核对原请求。浏览器关闭期间不会发起新的欢迎语请求。创建结果和欢迎语结果分别处理，欢迎语失败不会重新创建客户。本地 `harness-` 会话不具备正式业务消息写入能力。

```sh
# 查看状态
python3 scripts/local_services.py status

# 停止本项目的服务
python3 scripts/local_services.py stop

# 前端开发验证
npm run build --prefix frontend
npm run test:unit --prefix frontend -- src/customer-visibility.test.ts src/business-reply-state.test.ts
```

日志位于 `.tools/backend.log` 和 `.tools/frontend.log`。

### 情绪识别与连续回复

业务新消息先并行执行基础信息、情绪与 SOP 采集；分别尝试基础信息与情绪保存后冻结资料，购买意向、顾虑与评分并行。汇总全部当前因子后生成一次正文。完整十字段独立尝试提交和回读；失败仍可发送已有正文。会话按 input_revision 与正式发送提交点协调；分析线程池最多 8 个任务并发。详见 `docs/parallel-sales-analysis.md`。
Python 接待沿用原业务客户和会话范围；情绪结果作为辅助数据传入，不替换原始消息或已有历史。原 Java `.agentscope/web-workspace/` 保留。
情绪 Agent 使用独立 `.agentscope/emotion-workspace/` 和每请求独立会话，通过专用 query 接收当前客户原文及该客户在本轮消息之前的全部历史聊天。

情绪输出包含 `emotion_summary: {text, evidence}`、`confidence`、`response_guidance`，其中 `evidence` 为原文字符串，与业务 API `SummaryPatch` 一致，后端绑定原 `request_id`，保存到原任务的 `emotion_analysis`。
校验要求置信度在 0–1、情绪属于允许集合、证据来自当前原文。无效结果或调用失败保留原请求和错误；完整销售回复主链路按下述共享预算重试失败步骤，耗尽或绑定冲突后进入待核对，确认前不发送客户回复。
客户聊天气泡只保存回复 Agent 的最终文本；内部分析可从事件日志 `EMOTION_COMPLETED` 查看，`EMOTION_STARTED` 标记开始。
情绪分析不替代上游销售画像或购买意向分析；已成功的情绪、购买意向和回复结果在本轮复用，仅失败步骤按共享预算重试。

业务客户的情绪摘要使用现有 `PATCH /customer-profile/{profile_id}` 写入：只提交 `expected_version` 和 `emotion_summary`。
`emotion_summary.text` 保存中文情绪标签，`emotion_summary.evidence` 保存当前用户原文字符串。情绪线索不足时输出 `text="平静"`、`evidence=null`、`confidence=0`；多种明确情绪无法确定主导时，也使用该默认平静结果。
画像接口当前是按版本更新的接口，没有独立分类列或来源请求字段，因此消息身份保存在服务端写入回执中，不塞入摘要正文。
写入前检查原会话、分析开始时的画像以及更新的客户消息；版本冲突不覆盖，写入后独立 GET 回读再标记保存。
画像版本会正常递增；其他分析按上游规则可能变为 STALE。只修改情绪摘要，不提交其他业务分析字段。
完整编排中，情绪摘要写入发生临时故障时，按共享预算恢复原写入并独立回读，不重复推理已成功的情绪；响应丢失后回读原画像版本及摘要即可确认的，不再 PATCH。没有当前画像或出现身份、控制、版本冲突时停止下游调用并保留待核对。

前端从业务 API 的已保存摘要读取标签，模型事件只用于诊断。BFF 回查当前画像摘要并验证它与持久化写入回执一致，再提供 `emotion_classification` 投影（`summary.text`）。
未保存、画像被切换、摘要已被其他来源修改、出现新客户消息或消息身份不匹配时显示 `—`。
服务端回执文件需要持久保存；独立新实例如果没有原回执，不把已有摘要猜测为本轮分类。
业务摘要接口没有将消息序号核验和画像写入做成一个原子操作；显示端仍须校验最新消息，不能把写入前检查当作跨资源原子保证。

输出示例：

```json
{
  "emotion_summary": {"text": "焦虑", "evidence": "都这么久了怎么还没好"},
  "confidence": 0.86,
  "response_guidance": "先回应担忧，再回答用户问题。"
}
```

`confidence` 和 `response_guidance` 供 Agent 内部使用，`request_id` 由后端补充；画像写入仅取 `emotion_summary`。

情绪 Agent 使用 `deepseek-flash`，独立设置 `temperature=0.1` 并保持思考关闭，其他 Agent 的温度配置不变。专用 query 仅传入按时间排列的全部历史聊天 `prior_messages`（统一为 `role` / `content`）和当前消息 `new_customer_message`，明确要求仅依据输入判断。历史沿用完整分页读取，不截取最近 N 条；超过读取上限时明确失败，不使用不完整历史。System prompt 定义输入、输出、六项判断规则、17 组示例（七类情绪各两组、两组信息不足及一组主导情绪无法确定）和 JSON Schema。情绪枚举为平静、开心、焦虑、愤怒、悲伤、失望、疑惑；信息不足时输出 `text="平静"`、`evidence=null`、`confidence=0`；该默认分类不作为客户内心平静的证据。多种明确情绪无法确定主导时也输出 `text="平静"`、`evidence=null`、`confidence=0`。模型成功输出的 `text` 必须为七类标签之一。后端拒绝额外字段、重复字段和 JSON 尾随内容，并校验当前原文证据。历史已保存结果不改写；前端业务结果按已保存的 `summary.text` 原文展示，支持“平静”。

新增业务回传检查：

```sh
DEEPSEEK_API_KEY=local-check-only ./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.EmotionBusinessContractCheck -Dexec.classpathScope=test
```

```sh
./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.EmotionContextContractCheck -Dexec.classpathScope=test
./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.BusinessHarnessContractCheck -Dexec.classpathScope=test
```

### 基础信息分析

新增 `basic-info-analyst`（基础信息分析 Agent），使用 Java Harness 2.0.4、独立 `.agentscope/basic-info-workspace/` 和逐请求 `basic-info-{request_id}` 会话。Python 接待按原业务会话隔离并读取正式历史。

`BasicInfoContext` 定义 `basic-info-v2`，模型仅输出 `address`、`gender`、`phone`、`diseases`。称呼区分本人自述姓名、姓氏与偏好称呼；性别仅取本人明确表达；电话仅输出 `value/status/evidence`，不判断格式或分类，异常和残缺号码也按原文记录，第三人归属保留在证据中；疾病区分本人/第三人及自述、转述诊断、疑似、症状、既往、否认和纠正。所有候选包含本轮原文证据及变更状态；前三项为 null、疾病为空数组时表示本轮无候选，不清空旧资料。

模型使用 `deepseek:deepseek-flash`、独立 temperature=0.1 和 `enableThinking(false)`。专用 query 只传 `prior_messages` 与 `new_customer_message`；历史统一为 `role/content`，包含当前会话本轮消息之前全部客户与销售消息，按时间升序，不取最近 N 条。提示词包含26组边界示例及严格 JSON Schema。疾病不扩展字段，完整相关原文保留既往、诊断来源、否定、纠正等信息。

只读取当前原文和截至该消息的历史；历史用于指代与纠正，不复写历史字段。后端拒绝重复 JSON 键、附加字段、尾随文本、无效枚举、越界长度及不属于当前原文的证据。称呼、电话、疾病候选值必须出现在对应证据中，不扩写诊断或补全号码。结构校验不能证明模型对本人归属、否定、性别等语义的判断总是正确。

原任务先持久化标准化 `basic_info_input`、实际发送的 `basic_info_query`、`basic_info_binding` 和运行状态，再调用模型。绑定包含原客户、企业/账户（业务范围）、画像及版本（有画像时）、会话、原 request_id、原消息 key/seq、控制版本、实际发送 query 的输入哈希及提示版本。历史 v1 结果按原请求保留，不迁移或重跑；新 v2 电话候选不接受 kind。`basic_info_raw`、校验后的 `basic_info_analysis` 与失败分别保留。重复消息、重启及回复同步恢复不重新分析。完整主链路中的调用失败可按共享预算重试原输入；候选输出无效仍按现有辅助隔离规则标记 unavailable 并继续，非冲突资料写入失败也保留其原有处理。身份、控制或消息绑定冲突停止下游调用。`BASIC_INFO_STARTED/COMPLETED/FAILED/WRITEBACK_BLOCKED` 事件用于诊断。

业务基础资料通过现有 `PATCH /customer/{customer_id}` 保存本轮明确的 `name/gender/mobile/diseases`，并独立 GET 回读确认后标记 `basic_info_persistence_status=saved`。候选原文、称呼类型、本人归属、原请求与消息绑定保留在原任务和业务回执中；电话维持 `value/status/evidence` 三字段提取契约，保存适配层核对本人归属。疾病按当前可写客户列表合并，目标配置不作为客户患病事实。本轮没有可写变化时为 `no_changes`，省略未提及字段并保留旧资料；失败和冲突保留实际状态及错误，本地客户为 `local_only`。同客户写入串行，原请求幂等恢复通过回读核对，随后冻结销售分析上下文。现有客户 PATCH 没有原生版本 CAS，跨系统并发编辑仍需核对前后值。Python 直接回复继续使用原客户对话与 SOP 采集投影，资料保存只由服务端适配执行。

```sh
# 纯结构与证据验证，不调用模型
./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.BasicInfoContextContractCheck -Dexec.classpathScope=test
# 隔离业务 fixture：原请求持久化、重复/重启不重跑、失败保留与回复会话连续性
DEEPSEEK_API_KEY=local-check-only ./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.BusinessHarnessContractCheck -Dexec.classpathScope=test
```

本次验证不包含真实模型语义、真实业务消息或在线加载验收；源码实现后未重启现有服务。

### 专门轮次计分

`round-score-analyst` 使用独立 `round-score-workspace/` 和逐请求会话。Agent只识别当前原文行为、事实关系及升降级信号，中文行为名称无编号；`RoundScoreCalculator` 在后端按固定规则计算，行为加减与跨档门槛分开，不设置累计额度，不添加业务待核实状态。

初始化按最近订单的 `paid_at` 倒序选一单，以 `received_at` 起算 `ceil(quantity × 2)` 天。数量取当前目标周期商品的订单行，同商品多行合计，不将赠品或目标种类数当服用数量。无订单0，周期内61，周期外或有单缺有效字段41。问价可从0直接到61/LV4，暂缓扣1.5保留小数；已知事实去重、同源升级补差，纠正从原账本重放。

正式业务创建路径在创建回执后，由 AgentScope 根据冻结订单、目标和服务端时间执行确定性积分初始化，不调用对话计分模型。通过现有完整分析提交接口保存积分和等级，其余分析字段传 null、客户状态传空数组；接口返回 READY、analyzed_at 与分析修订号仅按实际保存结果记录。业务独立 GET 核验及本地客户/画像/目标账本落盘均完成后，创建状态才为 confirmed。失败保留原创建身份和冻结提交，使用原请求恢复；后续消息延续空对话轮次的初始化账本，不重新初始化。历史创建回执不自动补写或覆盖。

业务请求在独立尝试情绪摘要保存后，共同冻结画像、目标、订单和服务端同步上下文；计分与购买意向、顾虑并行。模型原始文本、输入/hash/版本、证据、候选和结果保存到原任务 `round_score_*` 字段，账本保存在客户范围 `round_score_ledgers`。计分结构或确定性投影失败时保留原始公开分析，不填零或继承旧分数；该项保存失败不阻止正文。重复和重启不自动重跑历史模型。

客户在当前购买上下文明确表示“已下单”“已经付款”等，计为独立行为“自述已下单或付款”，加20分并补到至少81/LV5；“已下单但未付款”也满足。原话、消息绑定和自述来源保留在原任务及评分账本；同次成交重复告知不再加分，明确更正为未下单时撤回该自述分数和升级门槛。将来意向、否定、失败、他人自己的购买、其他商品及旧单不作为本次成交；有效降级规则继续生效。规则版本为 `round-score-business-20261019-v2`，旧v1账本可在新轮次继续使用，历史请求和回执保留。

现有上游原始订单缺少正式支付状态映射及本次任务唯一关联，因此本次链路仍不生成后端“有效支付订单”事件；客户自述只作为阶段评分依据，不生成订单或更改支付状态。计算器对自述与首次后端支付核实只计一次成交奖励，撤回自述不会撤销真实订单依据。等待账本及发送关联尚未由业务提供，运行链路按时间扣分0；确定性计算器已支持有完整证明的等待记录，未新增自动跟进或定时调度。

计分结果先保存原请求，状态为 `pending`；本轮完整分析提交并回读后标记为 `saved`，面板读取业务 `dynamics`。回复 Agent 会话身份及客户可见消息链路保持连续。

```sh
# 不调用模型的结构、算术、原请求及恢复检查
DEEPSEEK_API_KEY=local-check-only ./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.RoundScoreContextContractCheck -Dexec.classpathScope=test
DEEPSEEK_API_KEY=local-check-only ./mvnw -q exec:java -Dapp.mainClass=local.sales.RoundScoreCalculatorContractCheck -Dexec.classpathScope=test
DEEPSEEK_API_KEY=local-check-only ./mvnw -q exec:java -Dapp.mainClass=local.sales.RoundScoreOrderReportContractCheck -Dexec.classpathScope=test
DEEPSEEK_API_KEY=local-check-only ./mvnw -q exec:java -Dapp.mainClass=local.sales.RoundScoreHarnessContractCheck -Dexec.classpathScope=test
# 可选：独立合成对话模型检查，不调用业务API或发送客户消息
./run.sh -Dapp.mainClass=local.sales.RoundScoreModelCheck -Dexec.classpathScope=test
./run.sh -Dapp.mainClass=local.sales.RoundScoreOrderReportModelCheck -Dexec.classpathScope=test
```

基础业务规则与依赖见 `outputs/round-score-agent-design-20261014.md`；该历史设计中的Lv5订单限制已由上述v2自述成交规则扩展。原有合成模型结果保存在 `outputs/round-score-model-check.json`。v2新增契约检查通过60项，真实模型隔离合成消息16/16通过，结果见 `outputs/round-score-order-report-model-check.json`；隔离HTTP上游验证了61→81/LV5、重复不加分、原请求与重启恢复，日志见 `outputs/round-score-order-report-harness-check.log`。这些检查不访问正式业务，也不发送真实客户消息；本次尚未重启现有服务或部署，隔离结果不等同线上端到端验收。

### 独立购买意向分析

`src/main/java/local/sales/PurchaseIntentContext.java` 定义 `purchase-intent-v2`。分析使用 Java Harness 2.0.4，独立 `purchase-intent-analyst` / `.agentscope/purchase-intent-workspace/`，userId沿用客户隔离范围，sessionId为 `purchase-intent-{request_id}`。每个新请求保留一个成功意向结果；完整主链路只对失败步骤按共享预算重试原输入。重复消息、服务重启及回复同步恢复均复用已成功结果。

输入只包含 `prior_messages` 与 `new_customer_message`，复用当前请求已读取的历史，不把商品推荐、疾病严重度、情绪结果或旧评分作为购买承诺。Python 接待按原业务会话隔离，追加本轮分析，保留当前原文及既存历史。

```json
{
  "purchase_intent_score": 60,
  "category": "explicit_purchase",
  "evidence": "我想买一盒",
  "response_guidance": "回答购买问题并核对规格"
}
```

模型只输出上述四字段。后端补充 `request_id`、`prompt_version`；严格校验类别、评分、当前原文证据和回复参考长度（最多80字）。模型回复参考保留诊断；实际注入回复Agent时，后端按类别替换为简短原则，避免带入未经依据的优惠申请或后续操作建议。评分是本项目版本化的表达指数，未经过业务校准，不表示累计等级分、轮次评分或购买概率。

| 当前表达 | category | purchase_intent_score |
| --- | --- | --- |
| 依据不足或普通交流 | unknown | null |
| 明确不买 / 暂缓 | declined / postponed | 0 |
| 仅咨询含一般问价 / 未确认购买的顾虑 | consultation / concern | 20 |
| 明确条件满足才买 | conditional | 40 |
| 明确要买 | explicit_purchase | 60 |
| 明确购买并确认数量、规格、下单或付款安排 | purchase_details | 80 |
| 客户自述已下单 / 已付款 | order_report / payment_report | null |

当前否定、暂缓或纠正优先于历史承诺。助手推荐、情绪强烈、疾病严重及认可效果均不能单独提高购买意向。已下单/付款自述保留原文，不能作为核实的订单或支付事实，也不能据此判断新的购买意向或生成100分。未知时证据为null；其他类别要求当前原文中的连续证据，涵盖否定或条件。

本地源码现为 `purchase-intent-v3`：模型 `deepseek:deepseek-flash`，独立 `temperature=0.1`，`enableThinking(false)`。专用 query 仅包含统一 `role/content` 的完整 `prior_messages` 与 `new_customer_message`，并明确禁止引入外部知识或缺失上下文。system prompt 声明输入输出、10类原有分值、20组边界示例及严格 JSON Schema；Java继续强制校验结构、映射、null语义及当前连续原文证据。历史媒体保留位置并标记内容不可读取，不推测媒体内容。历史仍由现有分页完整读取，超限报错，不取最近N条。本地修改不代表运行服务已加载v3；未执行本轮真实模型或业务消息验收。

原任务先持久化 `purchase_intent_input`、实际发送的 `purchase_intent_query` 和 `purchase_intent_binding` 后调用模型。绑定包括企业、账户、客户、分析开始时的画像及版本、会话、原request、原消息key+seq、控制版本、实际发送query的SHA-256及prompt版本；业务消息key从原同步回执取得并核对会话/正文/序号，不另造消息身份。本地客户没有业务画像/企业字段。模型完整公开原文、可用结构投影和失败状态分别保存在原任务，不回填历史。

当前[业务OpenAPI](https://ai-dev.xcjk.com/openapi.json)及 `outputs/business-openapi.json` 的 `purchase_intent_score` 均为0–100的number/integer或null。但唯一写入接口 `POST /customer/realtime-dynamics/{customer_id}` 要求完整替换10个销售分析字段，并提交阶段评估、画像版本、分析revision、会话控制版本及消息水位。画像PATCH没有购买意向字段。现有GET也不返回完整的calibration_metadata，复制旧分析无法无损构造新提交。

购买意向先保存本地原请求，完整编排中为 `pending`；后端与本轮顾虑、计分和回复草稿聚合，完整 POST 并独立回读后标记为 `saved`。本地客户仍为 `local_only`。工作台只读取业务已保存的 `dynamics`。

事件包含 `PURCHASE_INTENT_STARTED`、`PURCHASE_INTENT_COMPLETED`、`PURCHASE_INTENT_WRITEBACK_BLOCKED`、`PURCHASE_INTENT_FAILED`。校验或调用失败保留输入、原始结果及错误，完整主链路按共享预算重试失败步骤，耗尽或绑定冲突后进入待核对。有效分析保持复用；完整销售分析未保存并回读确认前不正式发送客户回复。回复发送仍核验原客户/会话/接待版本及新客户消息，过期回复不得投递。

前端购买意向只读取业务API保存的 `dynamics.purchase_intent_score`，支持小数；内部 `purchase_intent_analysis` 不覆盖业务字段。显示还须校验当前画像、会话和最新客户消息水位；缺少绑定、未保存、未知或过期时显示 `—`。现有业务摘要仍缺少原生消息绑定，不能用情绪回执证明购买意向已保存。

```sh
# 不调用模型的结构、评分、证据及业务编排验证
./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.PurchaseIntentContextContractCheck -Dexec.classpathScope=test
DEEPSEEK_API_KEY=local-check-only ./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.BusinessHarnessContractCheck -Dexec.classpathScope=test
npm run test:unit --prefix frontend -- src/purchase-intent-display.test.ts src/components/workbench-flows.test.tsx
```

隔离fixture验证结构、证据、失败保留、原请求绑定、幂等与恢复；fixture不能证明模型语义。可选 `PurchaseIntentContextContractCheck --model` 使用独立临时workspace执行短句模型检查，结果保存到 `outputs/purchase-intent-model-check.json`，不访问业务API、不发送客户测试消息。实际隔离模型首轮v1严格通过6/9，三个格式失败保留在 `outputs/purchase-intent-model-check-v1-initial.json`；收紧提示后的v2为9/9通过，原始输出保存在 `outputs/purchase-intent-model-check.json`。小样本不保证所有自然语言语义正确。本地8098已回读新链路 `emotion_then_purchase_intent_then_reply` 和v2提示版本；加载前执行中任务为0，业务状态与回执备份于 `outputs/purchase-intent-state-backup-20261014-113342/`。恢复后仅业务范围增加企业/账户绑定元数据，原任务、消息和同步回执保留。真实业务新消息的端到端调用与保存链路尚未验证；意向业务写入受上述接口契约限制。

### 意图、顾虑与销售建议保存

本地 `concern-joint-v4` 使用 `deepseek:deepseek-flash`，concern 专用 resolver 显式设置 `temperature=0.1`、`enableThinking(false)`。专用 query 使用当前消息之前全部历史聊天，包含客户及销售回复、按时间排列，并明确当前客户消息，不取最近 N 条；缺页、无效历史或超过分页上限时明确失败。业务资料保留知识库、`target-products` 与同一冻结目标的 `target-context`，不将旧分析摘要当作客户事实。

同次调用输出 `intent`、`concerns`、`ai_action_suggestion`。intent 只描述本轮表达，证据必须来自当前客户原文；concern 可以只引用历史客户原文。历史中本人已明确表达、尚未消除且仍适用的顾虑，即使本轮没有再提也继续 active。销售解释、优惠、礼貌回应、转移话题及物流/下单流程询问，不能单独证明顾虑消除；须检查后续客户明确否认、撤回、纠正、解决及对象变化。建议优先处理本轮问题，不必每轮重复劝说历史顾虑。

业务面板从业务 API 读取 `panel.dynamics.concern.description`、`panel.dynamics.intent`、`panel.dynamics.ai_action_suggestion`。多个 active 顾虑按现有规则合并，完整列表留在原任务；resolved/negated/reported 不写成当前本人阻碍。合并字段超长明确失败，不截断证据。模型输出严格 JSON、26 组完整边界示例及原文校验不能代替实际语义评测。

当前业务主链路在情绪保存并回读后冻结快照，购买意向、顾虑和确定性计分并行，接待 Agent/SOP 生成回复草稿后，由 `FullSalesAnalysisPayload` 构造完整十字段 `RealtimeSyncRequest`。`saveFullSalesAnalysis` 在发送前独立尝试完整提交及 GET 核对，保存失败不决定实际正文的发送资格，不将全量接口当作三个字段补丁，也不沿用旧评分拼装本轮分析。原 request/message/profile/target 及版本绑定保留；后端 `execution_binding` 保存冻结执行身份、目标哈希及输入哈希，模型不生成这些绑定。分析结构投影或统一保存失败时保留本轮公开原文、可用结果与错误，已有正文仍按当前接待权正式发送；身份和输入版本冲突仍阻止错误轮次发布。

完整结果保存在原任务 `concern_analysis` 和 `concern_record`；统一业务保存回执为 `analysis_writeback_receipt`，成功回读后 `concern_persistence_status=saved`。历史 `concern_writeback_receipt` 仍保留。客户原回复历史及回复身份保留，销售面板另外接收带当前身份和 input_revision 的 generated_reply，保存失败不遮住当前建议。

历史 v1—v3 模型评测及失败原文保留，包含 v3 “不怕没用”状态正确但建议错误推进下单的失败。v4 已收紧规则和示例，尚待模型评测，不宣称语义通过。隔离固定输出检查不是模型准确率；旧 `ConcernBusinessContractCheck` 的辅助路径验收不能代替当前全量链路，后者由 `FullSalesAnalysisContractCheck` 等检查覆盖。本地源码变更不代表服务已加载；本次未重启或发布服务，未完成真实客户新消息、业务回执与页面验收。详见 `docs/concern-agent.md`。

### 事件日志

点击客户列表顶部的「客户会话」，打开当前客户的事件日志弹窗。销售工作台和客户聊天页共用此入口。
选择请求可回读历史，默认展示最新请求；弹窗打开时每 2 秒刷新，关闭后停止轮询。
默认使用「流程分支」查看已记录节点。节点的开始与结束事件合并显示，连线按已记录依赖或已知编排版本展示；不按时间先后跨分支连线。新版本采集直接连接接待回复，完整分析保存汇合回复与三项销售分析；历史请求保留对应旧编排关系，未知节点不猜测连线。点击节点打开原事件、相邻间隔与 JSON 详情；没有节点归属的底层事件独立保留。可切换「事件列表」，勾选「显示增量事件」查看文本和工具参数片段。事件到达时自动更新，打开时每 2 秒补充读取，关闭后停止。

Python 接待分析 Agent、回复 Agent 和原生 SOP 步骤以 `source=python` 接入原请求日志，使用父开始事件 ID 关联内部节点。Python 进程运行时增量投影开始、结束、失败事件；步骤 `awaiting` 显示为待客户回复。历史节点在服务启动时从原请求输入绑定的本地诊断及 SDK 步骤事件回填，保留原时间和稳定身份，重复启动不重复追加。缺少时间或结束记录不补造成功耗时；事件 GET 不导入、不重放、不写业务。

Python 接待使用原生 `Agent.reply` 的结构化输出，验证回复正文与追问目标后，将完整正文交回 Java。当前 Python 路径不向客户暴露中间 JSON 或模型工具输出；Java 的状态与 SSE 仍通知处理进度，客户最终收到一条完整回复。正式消息经过原保存、同步和独立回读链路确认。五个 Java 分析 Agent 的事件继续保留在原事件日志中，Python 侧使用 `PYTHON_RECEPTION_STARTED`、`PYTHON_RECEPTION_COMPLETED` 记录接入与流程投影。
SDK事件保留原 `id`、`created_at`、`reply_id`、`block_id`、`tool_call_id`，并关联本地请求与会话。
`AGENT_END` 表示本次 Agent 调用结束；应用事件 `REPLY_PERSISTED` 在本地消息保存成功后记录。
工具事件显示实际工具名称和结束状态，模型调用结束事件包含实际 token 用量。
推理增量只记录类型和字符统计；密钥、任意 SDK metadata 和二进制正文不进入弹窗数据。

事件持久化路径：`.agentscope/observability/{customer_id}.jsonl`。
接口：`GET /api/business/customers/{customer_id}/events?conversation_id=...&request_id=...&after_seq=...&limit=200`。
事件序号在客户范围内单调递增，分页后仍按请求隔离，服务重启后可继续回读。
启用日志采集之前的请求保留原消息和状态，事件列表为空，不根据状态补造 SDK事件。

参考 [Java 消息与事件文档](https://java.agentscope.io/v2/zh/docs/building-blocks/message-and-event)。

```sh
# 不调用模型的事件持久化/隔离检查
./mvnw test-compile exec:java -Dapp.mainClass=local.sales.EventJournalContractCheck -Dexec.classpathScope=test

# 事件弹窗与回读检查
npm run test:unit --prefix frontend -- src/harness-events.test.tsx
```

首次在新电脑运行时，先安装 JDK/Maven 并执行 `npm ci --prefix frontend`，再配置 DeepSeek 密钥。

## 命令行对话

如已通过本地输入框配置密钥，直接运行：

```sh
./run.sh
```

`run.sh` 优先使用当前环境的 `DEEPSEEK_API_KEY`，否则读取 `.secrets/deepseek-api-key`。
密钥文件仅允许当前用户读写，且已排除 Git 提交。

```sh
cd /Users/zhongzifeng/Desktop/sales-agentscope
read -s 'DEEPSEEK_API_KEY?输入 DeepSeek API Key: '; echo
export DEEPSEEK_API_KEY
./mvnw -q compile exec:java
```

上面的密钥输入命令适用于 macOS 默认 zsh，输入内容不会显示，也不会作为命令记录保存。
输入 `/exit` 退出。默认模型为 `deepseek:deepseek-flash`，实际推理需要有效的 DeepSeek Key 和模型额度。

## 构建与示例

```sh
# 编译和打包，不调用模型
./mvnw clean package

# 验证 Agent 初始化，不调用模型；该占位密钥仅用于初始化检查
DEEPSEEK_API_KEY=local-check-only ./mvnw -q compile exec:java -Dexec.args=--check

# 官方两轮记忆示例，需要先设置真实密钥
./mvnw -q compile exec:java -Dexec.args=--demo
```

使用已保存的本地密钥运行两轮示例：`./run.sh -Dexec.args=--demo`。
设置 `AGENTSCOPE_SESSION_ID` 可选择独立会话，默认使用 `dev-session`。
设置 `AGENTSCOPE_USER_ID` 可隔离不同用户的记忆，默认使用 `local-user`。

入口为 `src/main/java/local/sales/FirstAgent.java`。每轮从共享 Builder 创建 Agent 并关闭，
相同 `agentId`、`userId`、`sessionId` 继续同一会话。会话文件存放在 `.agentscope/workspace` 下。
要开启独立对话，可修改代码中的 `sessionId`。

## IDE 配置

使用 IntelliJ IDEA 或其他 Java IDE 打开此目录并导入 `pom.xml`。

- Project SDK：`/Users/zhongzifeng/Desktop/sales-agentscope/.tools/jdk/Contents/Home`
- Maven home：`/Users/zhongzifeng/Desktop/sales-agentscope/.tools/maven`
- 运行类：`local.sales.FirstAgent`
- 运行环境变量：`DEEPSEEK_API_KEY`，值为你的密钥。

`./mvnw` 是本项目的本地 Maven 启动脚本，会自动选择 `.tools` 中的 JDK 和 Maven。
工具链仅安装在当前项目中；换电脑时需要重新安装 macOS ARM64 JDK 21 和 Maven 3.9+，
或者将启动脚本改为使用目标电脑的工具链。
构建产物、工具链和会话数据已加入 `.gitignore`。

## 业务 API 对接

Java 适配入口为 `src/main/java/local/sales/BusinessGateway.java`。浏览器继续调用同源 `/api`，业务上游路径不含 `/api` 前缀。

服务端配置 `.secrets/business-auth.json`，字段为 `base_url`、`account_name`、`password`、`expected_user_id`、`expected_enterprise_id`。配置文件需要限制为仅本人可读写，并已排除提交。也可使用 `SALES_BUSINESS_TOKEN`；认证令牌不返回浏览器。

| 页面数据 | 上游接口 |
| --- | --- |
| 企业、员工 | `/enterprise/current`、`/employee/me` |
| 客户目录、会话 | `/conversation`、`/customer/{id}`、`/conversation/{id}` |
| 画像、目标、订单 | `/customer-profile/{id}`、`/repurchase-target/{id}` |
| 实时动态 | `/customer/{id}/realtime-dynamics` |
| 聊天记录 | `/conversation/messages/{id}` |
| 话术、产品资料 | `/knowledge-base` |

用户来源使用工作台配置的单选项，当前为“短信”。创建客户表单默认选中“短信”，将所选 value 直接提交到业务 JSON 的 `user_source` 字段。待恢复创建请求仍保留原始来源值。

首次咨询创建时选择目标商品，前端提交 `repurchase_target_id` 和 `product_id`。服务端先创建无订单客户，再按需 PATCH 客户目标；商品 ID 用于校验目标成员关系，绑定范围为整个复购目标。客户、当前画像及固定会话回读一致后，才初始化积分并返回完成回执。绑定失败沿用原请求和已创建的客户编号恢复；创建状态在绑定和积分初始化完成前保持 pending。

目标与订单使用客户当前画像中的业务快照。商品使用天数依据最近有效订单的签收日期计算；缺少签收日期则保持未知。分析数据保留上游 READY、STALE、NOT_ANALYZED 状态。疾病标签保留业务接口中的来源合并结果；添加疾病通过客户 PATCH 保存人工疾病字段，并回读确认。

本项目未接入 Dify 工作流、Dify 配置或分析生成接口。个人话术、疾病、接待状态和测试客户创建在页面操作时写入业务服务。当前客户对话页与销售工作台共用网页消息库，通过消息同步接口保存并回读即可完成网页收发，无需额外企微或短信发送接口。客户网页可继续业务旧会话，人工接待时销售工作台也可发送网页回复。外部企微、短信等渠道发送不在本项目范围。

## 业务旧会话续聊

业务接待状态是唯一依据：`AUTO` 对应 AgentScope 自动接待，`HUMAN` 对应人工接待。客户页、销售工作台和服务端缓存均按业务接口回读显示接待模式和控制版本。销售的「转人工 / 转 AI」调用业务接待切换接口。已有会话只读时不切换状态、不补发消息。

情绪分析具有当前客户证据且主情绪为「愤怒」时，以原请求派生的永久事件键提交转人工，并独立回读。显式 SOP 转人工也必须绑定当前客户原话。HUMAN 后继续执行五项分析及回复生成，销售面板通过 generated_reply 展示当前完整建议，保存失败也可查看；建议不自动填入人工输入框，不进入客户消息。AUTO 切 HUMAN 的在途正文仍作为建议保留，HUMAN 切 AUTO 不补发旧建议。交接回执异常独立记录，不能把该状态当成正文质量审核。实际人工或 AI 正式消息才推进客户已答水位；建议仅推进面板水位。

AI 消息发送要求上游 `AUTO`，销售人工发送要求上游 `HUMAN`，并验证当前控制版本、消息水位和原请求幂等键。现有 `/conversation/message/sync` 未提供原子接待版本前置条件，因此本进程已串行核对状态，跨进程外部切换与上游消息提交之间仍受该业务接口能力限制。

Harness 每轮读取原会话历史、当前业务资料及知识库。SDK userId/sessionId 通过业务地址、企业、员工、客户和会话的组合隔离。任务、原消息、生成文本与同步回执持久保存在 `.agentscope/web-store.json`；完整回复先保存，再同步到业务库。控制版本变化或出现更新的客户消息时取消过期回复。

完整销售回复主链路在当前在线请求中自动重试失败步骤；服务重启发现的中断任务保留待核对。已生成回复可使用 `POST /api/business/customers/{id}/reply/recover` 和原 `request_id` 核对或补齐原消息同步；恢复复用原消息标识和已保存文本。

```sh
DEEPSEEK_API_KEY=local-check-only ./mvnw -q test-compile exec:java -Dapp.mainClass=local.sales.BusinessHarnessContractCheck -Dexec.classpathScope=test
```

部署时 Java 服务的 `.agentscope/` 必须持久挂载并由当前服务实例独占；服务地址仍可通过同一域名的 `/api` 反向代理。

### 接待阶段脱敏诊断

`GET /api/health` 的 `reception_diagnostics_version=reception-diagnostics-v1` 表示后端已启用诊断接入。每个新接待请求的任务字段 `reception_diagnostics_ref` 指向 `.agentscope/reception-diagnostics/<binding-sha256>.jsonl`；该文件独立于临时 stdout/stderr，进程退出或达到原有 240 秒总超时后仍保留。已有任务不补写、不自动重跑。

日志仅记录阶段开始/完成/失败、单次模型调用序号、迭代次数、耗时、输入字符数、token 数、结构化工具状态、固定校验分类、异常类型及 HTTP 状态码。阶段包括 `analysis_state_restore`、`analysis_model`、`analysis_validation`、`sop_advance`、`reply_state_restore`、`reply_model`、`reply_validation`。`process_timeout` 前最后一个未结束的阶段/模型调用可定位卡点。结构化工具校验失败可导致同一 Agent 内继续迭代；`model_call` 的次数与供应商重试次数不是同一概念。

主诊断日志不记录客户正文、模型正文、工具参数、异常消息、堆栈或密钥。分析校验失败记录 `validation_code`、`failure_field` 和适用时的零起始 `update_index`，并保留原请求、会话和 invocation_id。每次接待分析返回后、进入业务校验前，将原始分析结果及复现所需的客户原文、历史消息、旧 projection、SOP 标识追加保存到同路径加 `.analysis.jsonl` 的独立证据文件，权限强制为 0600。证据文件包含客户原文，仅供本地排障，不投影到事件列表或发送给模型。通过 invocation_id 与失败日志关联，使用 `validate_analysis(raw_analysis, context, saved, REGISTRY[(sop_id, sop_version)])` 离线复现；不调用模型或重放业务请求。保存成功/失败分别记录 `analysis_snapshot_saved` / `analysis_snapshot_failed`，保存失败不改变业务执行。诊断不会延长原有模型 100 秒或进程 240 秒超时，不增加模型重试，也不会重放失败任务。日志写入失败不改变接待结果；启用后仍应核对实际文件产生情况。
## 原请求自动重试

`runBusinessFull` 新链路每轮正常生成一次纯文本答复，不设置时长替代答复，不增加二次审核。分析结构解析和辅助保存失败分别记录；有正文仍按当前输入版本和接待权发送。真实模型或通道故障记为 failed，可以没有客户回复。历史 review 只读，新消息正常开始新轮次。

重试继续使用原 `request_id`、客户消息、冻结输入、prepare 结果、分析提交和 `reply_client_message_id`。成功分析、已保存资料、情绪和正式消息不会再次推理或产生第二次成功写入。每次重试前重新核对业务身份、画像、会话、接待控制版本和消息水位；冲突、取消、出现更新消息、人工接待切换或鉴权失败停止原重试。原本处于 `HUMAN` 的请求仍可生成并保存销售建议，终态为 `suggested`，不会自动发送。

提交结果不明时只恢复原幂等请求和独立回读。已有正式发送回执的消息不会重复发送；消息响应完全丢失且历史也缺少 `message_key` 时，无法证明消息身份，保留原正文及真实失败状态，不按相同正文猜测或新建消息。消息已确认发送但 SOP `delivered` 确认失败时仍为 `reception_delivery_status=pending`，保留流程待核对，不重发客户消息。重启历史任务、旧版辅助链路及显式恢复入口不增加自动模型重跑。

隔离契约验证（注入固定输出、只访问临时本地 HTTP fixture）：

```sh
DEEPSEEK_API_KEY=local-check-only ./mvnw -q test-compile exec:java -Dexec.classpathScope=test -Dapp.mainClass=local.sales.ReplyExecutionContractCheck
```


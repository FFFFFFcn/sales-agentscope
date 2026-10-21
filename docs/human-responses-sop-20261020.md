# 指定真人回答接入说明

本说明记录 2026-10-20 已确认的实施范围和验收入口。话术来源为本次用户提供的表格；商品事实来源仍为现有商品表。本文不另行定义疗效、诊断或适用性规则。

## 1. 来源与模板映射

`scripts/human_response_templates.py` 的 `SOURCE_RESPONSES` 保存原表 21 个非空“真人回答”单元格；`TEMPLATES` 保存发送正文及提问属性。`source_text` 用于检查原文，`body` 用于填入商品变量。原表 `<br>` 转为换行，其他正文保留。

| 原表场景 | 模板 `scene_id` | 接入位置或识别依据 |
|---|---|---|
| 探索需求 | `explore_needs` | 首诊当前目标为需求部位时 |
| 确认理解 | `confirm_understanding` | 客户本轮明确表示考虑、犹豫 |
| 价格顾虑确认 | `clarify_price_concern` | 本轮考虑价格，尚未明确表示嫌贵 |
| 提出推荐 | `recommend_package` | 套餐推荐节点及本轮推荐请求 |
| 承接购买 | `purchase_entry` | 已有明确套餐的购买入口节点 |
| 一个疗程能否治好、是否有效 | `efficacy_answer` | 现有疗效问题及小周期顾虑字段 |
| 客户反馈效果好 | `positive_feedback` | 本轮明确反馈改善 |
| 投诉 | `complaint` | 仅保存来源；`existing_sop=True`、`active=False`，当前投诉 SOP 负责回复和转人工 |
| 正在用其他药，能否合用 | `other_medication` | 本轮合用问题 |
| 没用过，询问是否适合 | `first_use_suitability` | 现有适用性咨询字段 |
| 太贵，能否便宜 | `price_objection` | 现有价格异议节点 |
| 多久能看到效果 | `efficacy_time` | 现有见效时间咨询字段 |
| 询问 2 疗程价格 | `two_course_price` | 本轮指定套餐询价及完整报价节点；数字按实际询价套餐填入 |
| 套餐推荐逻辑 | `package_logic` | 本轮询问疗程档位、推荐逻辑 |
| 产品优势 | `product_advantages` | 本轮询问优势、特点、产品比较 |
| 产品介绍多轮示例 | `product_intro`、`product_intro_confirmation`、`product_explanation`、`product_intro_recommendation` | 按原表顾问轮次分别介绍、承接、解释和推荐；示例客户发言不输出 |
| 2 疗程推荐 | `two_course_recommendation` | 对应套餐推荐节点 |
| 3 疗程推荐 | `three_course_recommendation` | 对应套餐推荐节点 |
| 田七镇痛膏价格、作用、用法 | `gift_intro` | 本轮赠品咨询 |
| 保健、增强体质 | `preventive_care` | 本轮保健咨询及现有对应 SOP |
| 药品一般多少钱 | `price_overview` | 未指定某个套餐的一般价格档位咨询 |

产品介绍的四段只输出原表顾问应答，不带“顾问：”“用户：”。`product_intro` 保存开头两句介绍；`product_intro_confirmation` 保留“这个药的组方……”事实正文，原表“是的哈，”保留在来源中，发送时按上下文选择是否使用肯定承接；`product_explanation` 保存“一方面活血化瘀……”；`product_intro_recommendation` 保存最后的套餐建议。

原表另有 4 行“真人回答”为空，已放入 `EMPTY_RESPONSE_ROWS` 作为来源说明，不自动扩写为指定回复。它们分别是恢复时间补充、按疗程稳定、继续巩固，以及另一段价格说明。

## 2. 商品变量

`render_human_response(scene_id, package=None, catalog=None, entry=None)` 不导入复购模块，不另建商品价格表。商业模板从调用方传入的当前 `catalog` 渲染。已传入的投影套餐按 `id` 或瓶数与当前商品表重新对应，避免旧投影金额覆盖当前金额。

| 变量 | 来源 |
|---|---|
| 疗程、瓶数、天数 | `catalog.packages` 对应套餐的 `courses`、`bottles`、`days` |
| 优惠价、原价、节省金额 | 对应套餐的 `total`、`original_total`、`saving`；原价缺省时使用 `original_unit_price × bottles` |
| 单瓶价格、各档价格 | `catalog.packages` 的单瓶及 1／2／3 疗程条目 |
| 赠品名称、价值、盒数 | `catalog.repurchase_gift` 的 `name`、`value_yuan` 及套餐 `gift_boxes` |
| 规格、购买链接 | 当前 `catalog.specification`、`catalog.entry` 或本轮传入的入口 |

本次商品表的对应结果为：1 疗程 6 瓶、12 天、456 元；2 疗程 12 瓶、24 天、852 元；3 疗程 18 瓶、36 天、1278 元。单瓶当前价 76 元、原价 89 元。上述内容是本次核对值，运行时继续读取当前商品表。

原文商业数字的修正包括“12 盒→12 瓶”“3 疗程 36 瓶→18 瓶”“2 疗程原价 1164／省 312→1068／216”“单瓶售价 89→76”。产品优势中的排行编号、原文疗效描述中的数字、贴膏更换时间等不属于套餐变量，按提供原文保留。

## 3. 套餐推荐

`scripts/package_recommendation_policy.py` 提供所有推荐入口共用的方法。

| 条件 | 结果 |
|---|---|
| 客户已有明确套餐或数量选择 | 原有选择流程优先使用客户选择 |
| 明确提到陈旧骨伤或同一问题反复 | 推荐 3 疗程；轻症但反复同样推荐 3 疗程 |
| 其他情况，包括只有病程信息或信息不完整 | 默认推荐 2 疗程，不为选档追加追问 |

新增 `reported_recurrence`、`reported_old_injury` 只记录客户原话所表达的推荐依据，不设置轻重症或病程天数阈值。否定、更正、假设和引用保留原有限定。推荐结果与客户套餐选择、报价确认、发送回执分别记录。

## 4. 正文与钩子

`scripts/human_response_policy.py` 在现有 SOP 已产出本轮投影后，选取本轮指定正文。它不代替原生 SOP 修改客户选择、流程节点或发送权限。

接待输入包含 `specified_reply`。生产 `native_runner` 直接返回渲染后的 `specified_reply.body`，不经过模型改写。需要钩子时仅让模型生成一句后缀，再由程序接在完整原文之后。`scripts/reply_guidance.py` 决定是否允许追加钩子；它不创建发送回执。

成分段不再固定以“是的哈”开头。普通“好、了解”直接承接事实，本轮明确问题优先于产品认可字段。有后续引导的成分答疑复用原有回复模型调用，由模型根据当前命题、已知配方及最近对话选择简短肯定或直接回答；开放式成分问、否定、排他、未知成分、个人适用性与疗效保证不能套用肯定。程序保留完整事实正文，只接纳简短承接词；模型未保留正文时回退中性原文。无后续引导的正文直接发送，不增加模型调用。

正文已提问或已说明当前操作时，使用原文目标。其余允许引导的销售轮次，在完整正文后空一行追加一个与当前话题相关的问题或下一步引导。存在当前业务目标时仍只问该目标。钩子不替客户确认套餐、报价或预约。

投诉、退款、暂停、停止、人工控制及现有异常处理继续由原流程执行。投诉来源模板不会激活新安抚发送步骤。低于 1 疗程的瓶装报价、通用购买入口和完整服用指南继续使用相应已有节点。

## 5. 验收入口与证据范围

模板层可独立执行：

```sh
python3 -m unittest discover -s scripts -p test_human_response_templates.py -v
```

本次已执行上述模板测试，17 项通过。覆盖非空来源单元格、4 个空回答来源说明、正文一致、产品介绍角色拆分、投诉不激活、商品变量、旧金额刷新、完整链接和缺少商品事实时报错。

推荐规则入口：

```sh
python3 -m unittest discover -s scripts -p test_package_recommendation_policy.py -v
```

本轮另外已执行以下回归，均使用本地隔离数据和注入的模拟 runner：

| 测试文件 | 已通过测试数 | 主要覆盖范围 |
|---|---:|---|
| `test_human_response_templates.py` | 17 | 原文来源及商业变量渲染 |
| `test_efficacy_questions.py` | 14 | 原文替换、当前消息证据、原有分支优先级及业务进度保持 |
| `test_reception_product_context.py` | 5 | 各 SOP 的当前商品资料、规格、疗程数量及上下文隔离 |
| `test_first_purchase_gift.py` | 15 | 首购各路径的指定原文、赠品咨询对象及真实业务状态分离 |
| `test_repurchase_gift.py` | 21 | 复购及效果一般路径的赠品正文、旧套餐/报价保持和回执 |

上述 72 项测试全部通过。组合问题覆盖赠品价格问题不追加主药报价、完整服用指南与赠品正文各出现一次、已送达指南由独立模拟观察更新对应交付状态。所有身份、客户明确选择、旧报价、未选套餐、收货/使用状态和控制优先级断言保留。

日志在 `outputs/sop-human-answers-20261020-01/templates-final.log`；分组日志为同目录下的 `efficacy-final.log`、`product-context-final.log`、`first-gift-final.log` 和 `repeat-gift-final.log`。

对本次备份 `outputs/sop-human-answers-20261020-01/before` 做过只读核对：原有未知诊断、其他用药、事实否定语义、退款、老客开场模块未改；首诊控制正文和商品目录事实未改。疗效模块的提取提示、字段、分支函数和原有优先级未改，只将两段固定回答替换为本次指定原文，并允许按统一引导补钩子。新增的场景字段选择本轮话术，新增的陈旧/反复字段用于已确认的套餐推荐。

最终全量 Python 回归为 785 项通过，日志为 `outputs/sop-human-answers-20261020-01/python-suite-final-3.log`。Java 调用边界检查为 79 项断言通过，日志为同目录 `java-boundary.log`。17 项商品事实、控制正文和既有判断规则对照均一致，见 `protected-rules-check.json`。

按用户最新要求，停止继续执行模型对话回放，由用户进行真人对话验收。已发现的成分与作用解释混淆，已分别映射到对应原文；钩子提示进一步明确只接一句引导，不补答案。这两处最终调整后仅做语法检查，未继续执行模型回放。上述自动检查不代表真人对话已经验收；已产生的隔离回放记录保存在同目录 `model-replay/`，不作为最终真人验收结果。本次未部署，也未向真实客户发送消息。

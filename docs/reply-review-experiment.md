# 回复审查实验

实验模块位于 `scripts/reply_review.py`，模型固定为 `deepseek-flash`，温度 `1.0`，关闭思考。链路为“回复生成 → 上下文与表达审查 → 最终正文”。真实模型效果由人工测试，自动验证使用离线替身。

## 审查与输出

审查输入包含同轮完整上下文、全部未答原消息、当前客户纠正、历史对话、画像、情绪、回复指引、候选正文和宿主 binding。职责是检查是否回应当前诉求、是否遗漏或重复、对话是否连贯、引导次序和语气是否合适，以及表达是否自然清楚。

审查最高优先级是完整保留本轮 SOP 必须执行的动作，动作以当前 `projection` 与 `reply_guidance` 为准。推荐套餐、当前目标的实际提问、报价、发送入口、索取资料和办理步骤均保留其动作、对象、必要信息和下一步；审查只调整措辞、语序和冗余。重复说法可合并成一次，既定动作及问题目标继续保留。这项要求优先于简短、自然、去重、语气和销售力度等表达规则。模型在提交改写前对照检查，不能确定动作完整保留时选择 `pass`。该要求通过提示词约束，不新增模型或发送准入校验；实际遵循效果由人工测试评估。

审查同时识别“我已经记下了”“已为您记录”等空泛确认。没有直接回应客户当前问题、也不承担必要办理说明时，仅删除其中的空泛确认成分，保留同句承担的推荐、追问和办理动作，直接回应当前诉求，并保留既定提问目标；删除后不额外添加问题或销售步骤。客户明确要求记录、询问记录状态、原话引用及固定正文按原约束处理。

共用表达规则仅约束审查 JSON 的 `text` 字段；审查整体始终返回 `decision`、`reason`、`text`，其中理由留在内部记录。

合格时逐字保留候选稿；确有问题时，在一次调用内输出完整改写稿。商品信息、数字、完整链接、承诺、条件和确定程度沿用原文；固定全文按 `reply_guidance.fixed_body` 与指定正文保留，仅调整既有指引允许的尾句。固定正文没有可编辑部分时跳过额外调用。

审查 Agent 每轮新建，不恢复历史状态。改写后的最终正文同步到回复 Agent 的本轮公开 assistant 记忆。SOP 运行、客户资料、接待权、正式发送和回执继续由原链路处理。销售面板和客户消息只使用最终正文，审查内部 JSON 和理由保留在内部结果中。

单次审查最多 20 秒，不自动重试。超时、通道异常、空改写或无效结果均保留原稿。新客户消息的中断会继续取消整轮调用，审查不会把已过期的旧稿重新放行。

## 开关

代码随附的 `config/reply-review.json` 为 `{"enabled": true}`。在仓库根目录执行：

```sh
# 立即关闭，后续回复跳过额外模型调用
.tools/sop-venv/bin/python scripts/reply_review.py --disable

# 重新开启
.tools/sop-venv/bin/python scripts/reply_review.py --enable

# 回读实际开关、来源、模型与温度
.tools/sop-venv/bin/python scripts/reply_review.py --status
```

文件逐轮读取，无需重启服务。已开始的审查按其原配置完成或中断。`SALES_REPLY_REVIEW_ENABLED=0/1` 环境变量优先于文件；状态命令显示 `source=environment` 时，应在服务进程环境中调整该变量。配置缺失、无法读取或格式无效时关闭。

## 人工效果对照

Python 返回结果的 `metadata.reply_review` 保存 `enabled`、`config_source`、`model`、`temperature`、`status` 和 `duration_ms`。改写时保存 `original_text` 和简短 `reason`；最终稿为同一结果的 `reply_text`。Java 随任务的 `reception_result` 保存这些数据，关闭实验后仍可读取已存记录。

`status` 为 `passed`、`rewritten`、`disabled`、`skipped_empty`、`skipped_fixed_body` 或 `fallback`。`fallback` 另有技术错误类型；耗时和完成状态来自实际调用。系统操作日志提供“回复审查 Agent”“审查模型”节点。日志展示代码需要当前 Java 构建，前端沿用现有事件流。

人工测试建议覆盖以下 4 项：

1. 发送一条普通问候或致谢，检查合格回复是否直接放行。
2. 连续发送问题和更正，检查最终回复是否接住全部未答消息和最新更正。
3. 对照原稿与改写稿，检查重复提问、回应顺序和表达是否改善。
4. 关闭实验后再发一条消息，检查新回复的审查状态为 `disabled`。

## 移除

日常停止实验使用 `--disable` 即可。删除配置文件也会关闭审查。

彻底移除时，删除 `reception_agent.py` 内标注为 optional experiment 的单个调用块，再移除 `reply_review.py`、专项测试和配置。日志展示的阶段白名单及名称映射可随之删除；历史审查元数据为可选字段，无需迁移历史客户记录。仅删除模块时，原回复仍会保留，内部结果记录可选模块加载失败。

## 离线验证

```sh
PYTHONPATH=scripts .tools/sop-venv/bin/python -m unittest test_reply_review test_plaintext_reception test_reception_interrupt test_reception_diagnostics
```

验证覆盖放行原样、改写输出、完整上下文、固定正文、关闭零调用、实时读配置、异常与超时、客户中断、模型参数及最终公开记忆。离线通过表示程序行为符合这些边界；真实模型回复效果由人工测试评估。

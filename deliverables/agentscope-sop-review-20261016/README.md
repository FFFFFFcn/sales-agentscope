# AgentScope SOP 核心代码 Review 包

快照日期：2026-10-16。来源：sales-agentscope 当前工作目录。该目录没有 Git 元数据，采用 SHA-256 标识文件快照。本包保持源码原样；未执行重构或修改业务逻辑。

## 1. 建议阅读顺序

1. `scripts/intake_sop.py`：状态模型、`SOPDefinition`、注册表、`advance`；查看 `SOPEngine` 的创建、恢复、事件和状态投影。
2. `scripts/reception_agent.py`：`handle` 总入口、原话校验、`transition_after_intake` 分流、`validate_prepared` 同轮复用，以及回复校验。
3. `scripts/*_sop.py`：各业务流程的入口条件、步骤推进、回复模板及完成条件。精确函数行号见 `CODE_INDEX.md`。
4. `src/main/java/local/sales/PythonReception.java`：跨语言协议、版本和身份校验；随后阅读 `HarnessServer.java` 中 `prepareReception`、`receptionReply`、`confirmReceptionDelivery`、`rememberReceptionRun` 与 `syncBusinessReply`。
5. `scripts/test_*.py`：用合成输入检查状态、切换、回执和恢复。执行结果见 `validation/`。

## 2. 执行与状态边界

```text
Java 冻结请求与会话身份
  → Python prepare：采集理解 → 原话校验 → SOP 推进/分流
  → Python reply_prepared：复用本轮结果 → 回复 Agent → 正文校验
  → Java 业务分析保存、发送与正式正文回读
  → Python delivered：确认原发送回执，更新提问及流程状态
  → Java 保存当前运行与历史独立运行
```

Python 使用 AgentScope 2.0.9 原生 Agent 和 SOPEngine。Java 使用 AgentScope Harness 2.0.4，负责业务发送、持久化和恢复。Python 通过标准输入/输出传递 JSON。`run_state` 保存原生 SOP 状态，`agent_state` 保存 Agent 状态，`projection` 提供业务可读视图。

`conversation_policy.py` 管理自然对话暂离与事实暂存；`reception_diagnostics.py` 管理诊断事件；`repurchase_usage_guide.json` 是复购使用指南的静态依赖。

## 3. 流程文件

| 文件 | SOP 标识 / 职责 |
|---|---|
| intake_sop.py | first_consultation：首诊采集、公共注册和原生引擎驱动 |
| repurchase_sop.py | repurchase_positive_feedback：使用史回访、复购、售后 |
| negative_feedback_sop.py | consultation_negative_feedback：负面反馈与问诊引导 |
| first_use_sop.py | first_use_recommendation：首次使用推荐 |
| consultation_purchase_sop.py | first_consultation_purchase：首诊后产品及购买咨询 |
| other_medication_sop.py | first_use_other_medication：其他药物咨询 |
| internet_hospital_sop.py | internet_hospital_referral：疾病分流问诊 |
| unknown_diagnosis_sop.py | consultation_unknown_diagnosis：诊断不明问诊 |
| preventive_care_sop.py | preventive_care_consultation：预防保健咨询 |

实际优先级由 `transition_after_intake` 的分支顺序与各 `eligible` 条件共同决定，建议结合测试逐条审阅。

## 4. Review 重点

- 身份与恢复：scope / conversation_id / request_id / through_seq、SOP 版本和 run ID 是否在 prepare、reply_prepared、delivered 全链路一致。
- 业务证据：否定、条件句、更正、历史信息和本轮控制信号是否正确区分；分流条件及优先级是否符合业务要求。
- 发送回执：草稿生成与实际投递是否分开；发送失败、重复回执、套餐变更时是否避免错误推进。
- 流程转换：旧运行归档、新运行建立、已采集事实继承，以及自然对话返回时是否保持一致。
- 完成含义：对话完成、自述已下单、真实下单/支付/预约分别依据什么证据；逐流程检查，不能用统一“成功”替代。

## 5. 离线运行测试

在解压目录执行：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r scripts/requirements-sop.txt
.venv/bin/python -m unittest discover -s scripts -p 'test_*.py'
```

测试使用注入的合成 runner；此次验证不调用真实模型或业务发送接口。Java 文件用于审查业务边界，包含完整 HarnessServer 上下文，但本包未收录完整 Java 应用及全部依赖源码，不能单独执行 Maven 应用。完整项目说明见 `PROJECT_README.md`，其中历史路径和验证记录需要在原项目核对。

本包未收录运行时客户状态、诊断日志、环境文件或凭据。验证结果只证明本次离线测试范围；真实模型语义、在线服务、客户消息发送、下单及预约未在此次整理中验证。

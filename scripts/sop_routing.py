"""Model-owned business routing; code checks provenance and run boundaries."""

MODEL_ROUTING_VERSION = 'model-sop-routing-v1'
MODEL_ROUTING_TARGETS = (
    'first_consultation_purchase', 'repurchase_positive_feedback',
    'repurchase_moderate_feedback', 'consultation_negative_feedback',
    'first_use_other_medication', 'internet_hospital_referral',
    'consultation_unknown_diagnosis', 'preventive_care_consultation',
)
MODEL_ROUTING_SOURCES = ('first_consultation', 'repurchase_opening')
MODEL_GUIDANCE_SOURCES = (
    'first_use_other_medication', 'first_use_recommendation',
    'first_consultation_purchase', 'repurchase_positive_feedback',
    'repurchase_moderate_feedback', 'consultation_negative_feedback',
    'preventive_care_consultation',
)
DOCTOR_ROUTING_TARGETS = ('internet_hospital_referral', 'consultation_unknown_diagnosis')
SALES_ROUTING_TARGETS = (
    'first_consultation_purchase', 'repurchase_positive_feedback',
    'repurchase_moderate_feedback', 'first_use_other_medication',
)

MODEL_ROUTING_PROMPT = '''你同时负责采集结束后的业务分流，使用routing_decision提交判断，不能把是否进入销售SOP交给原话关键词白名单。
结合完整prior_messages、new_customer_message、intake_state与本轮提取判断客户实际意思。“没有哦/没用过呢/以前没吃过”等均按上一条实际问题理解，value/evidence仍完整保留原话。
所有字段的拒答统一status=refused；unknown是不知道；销售事实明确为否才用declined，首诊采集中的否定事实是answered。拒答某项资料不表示拒绝继续接待、拒绝购买或拒绝问诊。
首诊六项已经回答、明确不知道、拒答或已实际问过时，采集可以结束。此时必须主动选择下一步，不用“有需要随时联系”结束接待，也不要新增年龄、禁忌等采集关卡来挡住产品介绍或问诊邀请。
明确未用过且可继续了解产品，选first_consultation_purchase，开始产品介绍和套餐沟通；用过且效果好选repurchase_positive_feedback，效果一般选repurchase_moderate_feedback，明确效果不好或用后不适选consultation_negative_feedback。
明确未用过且正在用其他药可选first_use_other_medication；本人明确不知道诊断选consultation_unknown_diagnosis；其他疾病、用药适用性需评估、关键情况未知或拒答且无法可靠推荐时选internet_hospital_referral，主动邀请医生评估。无症状且明确想保健才选preventive_care_consultation。
不能判断适合哪个销售分支时，优先推荐医生问诊，不因资料未知、拒答或没有购买意向停止服务；邀请不等于客户已经同意预约。不能从症状宣称个体适用，不能把否定事实改成客户拒绝。
客户明确暂不买时不推荐套餐；客户明确拒绝问诊时不重复邀请。暂停交流、停止、人工接待控制优先；退款请求由退款流程处理。
尚在正常采集、客户当前在问具体问题需要先答、自然聊天或已有SOP可以正常执行当前节点时routing_decision=null。首诊或老客开场的采集结束时提交后续SOP；旧状态已completed但未接上后续流程时也应继续分流。
已在首购、其他用药、复购、负反馈或保健SOP中，若关键情况未知或拒答，当前分支无法可靠推进套餐，不要只说“由医生判断”就结束，routing_decision选择internet_hospital_referral，主动邀请医生评估。此类活动流程只允许转向问诊，不跳过套餐或报价确认。已经明确拒绝问诊时保持其决定。
已在首购SOP，客户已明确骨折、骨关节病等商品适用范围内的咨询背景，普通“这个药适合我用吗”先由当前SOP结合已知症状说明产品作用并推荐套餐，routing_decision=null。不能仅因提问涉及适用性、药品是处方药或部分非必要资料未提供就改转问诊；产品范围说明和套餐推荐不代表已判断客户可以服药。客户明确要求医生评估，或有用后不适、合用风险、禁忌等不能由当前商品资料回答的实际问题时，才依据具体事实转问诊。
routing_decision结构为{target_sop_id,rationale,evidence,source}，目标只用允许SOP名称；rationale简要说明为什么应推荐该方向；evidence为一条真实客户消息中的连续原话，source为current或prior:索引，不引用顾问话术。
选择下一步只授权产品介绍、套餐沟通或问诊邀请；不代表客户接受套餐、同意预约、已经开方、下单、付款或已发送。'''


def route_source_ready(projection, source_id, target_id):
    return (projection.get('control') not in ('pause', 'stop', 'handoff')
            and (source_id in MODEL_ROUTING_SOURCES and projection.get('phase') == 'completed'
                 or source_id in MODEL_GUIDANCE_SOURCES and target_id in DOCTOR_ROUTING_TARGETS))


def selected_model_route(projection, analysis, source_id):
    analysis = analysis or {}
    decision = analysis.get('routing_decision')
    if (not decision or not route_source_ready(projection, source_id, decision['target_sop_id'])
            or analysis.get('control') in ('pause', 'stop', 'handoff')):
        return None
    if any(item['field'] == 'refund_request' and item['status'] == 'answered'
           and item.get('source', 'current') == 'current'
           for item in analysis.get('updates', [])):
        return None
    return decision

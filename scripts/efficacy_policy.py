"""Owner-supplied efficacy dialogue, separate from package duration and consent."""

from human_response_templates import render_human_response

SPECIFIC_EFFICACY_FIELDS = ('efficacy_time_inquiry', 'small_course_efficacy_concern')
EFFICACY_FIELDS = SPECIFIC_EFFICACY_FIELDS + ('efficacy_inquiry',)
EFFICACY_ANSWER_STAGES = ('answer_efficacy_time', 'answer_small_course_efficacy')
EFFICACY_POLICY_SOURCE = 'owner_supplied_2026_10_20'

EFFICACY_TIME_REPLY = render_human_response('efficacy_time')
SMALL_COURSE_EFFICACY_REPLY = render_human_response('efficacy_answer')

EFFICACY_ANALYSIS_PROMPT = '''本轮效果咨询分开提取，所有value/evidence只复制current客户连续原话，不沿用历史问题。
efficacy_time_inquiry=问多久能看到效果、吃多久才有效、几个疗程能感到改善。只咨询商品能用多少天/多久、套餐周期时用package_duration_inquiry；见效时间不能当作商品周期、过去已用时长或客户购买数量。
small_course_efficacy_concern=担心小疗程、一个疗程、先按瓶买的短周期尝试没有效果，如“小疗程怕没用”“先用一个疗程能有效果吗”。结合最近实际对话判断小周期的指代，证据仍只引用本轮客户原话；顾问提过小周期不等于客户已选小套餐。
同轮既问见效时间又担心小周期无效时，优先small_course_efficacy_concern，不重复提取efficacy_time_inquiry或通用efficacy_inquiry。普通“有效吗/能治好吗/担心买了没效果”且无小周期上下文时保留efficacy_inquiry。
以上咨询不表示实际用过、不表示已经无效、不表示客户接受套餐或报价，也不证明个人适用性。客户明确叙述已用后无改善时另按negative_feedback处理；实际用后异常、安全、退款、暂停、停止、人工要求仍按原规则优先。
updates始终为JSON数组，每项包含field/status/value/evidence/source；禁止把updates输出成以字段名为键的对象。没有delivered_advisor_messages、列表为空或缺少正式消息身份时，delivery_observations=[]；prior:0、prior_messages[0]及null不是正式message_id。
以下示例均无正式顾问交付来源，原文和字段只示范格式，不得作为当前客户事实。
客户“多久能看到效果？”：{"updates":[{"field":"efficacy_time_inquiry","status":"answered","value":"多久能看到效果？","evidence":"多久能看到效果？","source":"current"}],"control":"continue","control_evidence":null,"optional_question":null,"turn_mode":"sop","turn_evidence":"多久能看到效果？","routing_decision":null,"delivery_observations":[]}
客户“小疗程我怕没用，先吃一个疗程有效果吗？”：{"updates":[{"field":"small_course_efficacy_concern","status":"answered","value":"小疗程我怕没用，先吃一个疗程有效果吗？","evidence":"小疗程我怕没用，先吃一个疗程有效果吗？","source":"current"}],"control":"continue","control_evidence":null,"optional_question":null,"turn_mode":"sop","turn_evidence":"小疗程我怕没用，先吃一个疗程有效果吗？","routing_decision":null,"delivery_observations":[]}
客户“一个疗程可以吃多少天？”：{"updates":[{"field":"package_duration_inquiry","status":"answered","value":"一个疗程可以吃多少天？","evidence":"一个疗程可以吃多少天？","source":"current"}],"control":"continue","control_evidence":null,"optional_question":null,"turn_mode":"sop","turn_evidence":"一个疗程可以吃多少天？","routing_decision":null,"delivery_observations":[]}'''

EFFICACY_REPLY_PROMPT = '''你是接待顾问。本轮是见效时间或小疗程效果顾虑的专门答疑。
完整保留projection.response_text中本分支的指定原文，不拼接另一分支；按reply_guidance在完整正文后承接一个当前话题的钩子。采集和购买进度由流程保留，不因这次答疑推定客户已选套餐或同意报价。'''


def efficacy_stage(current, *, include_generic=True):
    fields = ('small_course_efficacy_concern', 'efficacy_time_inquiry')
    if include_generic:
        fields += ('efficacy_inquiry',)
    stages = dict(small_course_efficacy_concern='answer_small_course_efficacy',
                  efficacy_time_inquiry='answer_efficacy_time', efficacy_inquiry='efficacy_answer')
    return next((stages[field] for field in fields
                 if current.get(field, {}).get('status') == 'answered'
                 and current[field].get('source', 'current') == 'current'), None)


def efficacy_reply(stage):
    return dict(answer_efficacy_time=EFFICACY_TIME_REPLY,
                answer_small_course_efficacy=SMALL_COURSE_EFFICACY_REPLY).get(stage)

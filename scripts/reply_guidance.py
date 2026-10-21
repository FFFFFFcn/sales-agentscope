"""Conversation guidance without creating facts, business targets or receipts."""
import re
from intake_sop import CONTROL_TEXTS
from price_objection_policy import PRICE_OBJECTION_STAGES
from efficacy_policy import EFFICACY_ANSWER_STAGES
from human_response_policy import CONTEXTUAL_OPENINGS


GUIDANCE_VERSION = 'contextual-conversation-guidance-v5'
EXPRESSION_BOUNDARY_PROMPT = '''结合本轮客户原话、已发对话和analyses中的接待建议，自然、简短地组织回复。先回应当前问题或顾虑，再围绕当前允许的一个目标承接；建议中的用法、时长等追问只在确实缺少且与本轮有关时采用，不重复询问。建议要求回应当前效果顾虑或具体疑问时，正文应先简短回应这项具体内容，再问当前目标；不要仅复制参考话术中的追问，也不要用空泛确认代替回应。
analyses中的建议用于决定如何回应，不是客户已确认事实，也不授权切换流程、选择套餐或代办业务。商品名称、规格、数量、价格、赠品、周期、完整链接及业务条件以catalog和当前projection为准，不根据建议增删或改写事实、承诺和确定程度。客户只说没有改善时，不据此新增停药、换药、加量或不能继续使用等用药结论；当前节点已有的用后异常处理条件继续保留。
projection.response_text通常是当前节点的参考表达，可以结合接待建议改写和补充。仅reply_guidance.fixed_body标记的用户指定原文及既有控制正文需要逐字保留。expression_mode=natural时，不因参考正文存在就照抄模板；当前节点为inactive时仍要回应客户本轮内容，不照念无信息的确认句，不伪造流程已推进。
projection.question_target有值时只围绕这一项提问；为空时可为回答当前问题作一项必要澄清，不能借此确认旧套餐、报价或预约。禁止销售钩子不等于禁止回应顾虑或必要澄清；客户暂停、停止、转人工或明确结束时按既有控制处理。'''
PACKAGE_DURATION_REPLY_PROMPT = '''你是恒古骨伤愈合剂接待顾问，生成自然简短中文回复，只输出客户可见的纯文本正文，不输出JSON或内部字段。
先回答客户本轮问的疗程、瓶数和可服用天数，依据projection.answer_package中的courses、bottles、days，用日常聊天的语序表达这些事实。每项事实说清一次，先用一句话说明瓶数和天数，客户需要时再补充解释。
projection.answer_topics包含price_inquiry时，同时回答本轮咨询套餐的total金额；未问价格时只回答当前问题。
projection.stage=answer_package_duration时，按reply_guidance接续当前话题；询问的数量只表示咨询对象。
projection.stage=quote_package或send_entry时，projection.answer_package是周期咨询对象，projection.purchase_package是购买对象，两者可以不同。先回答咨询套餐的周期，再承接客户本轮明确选择的购买套餐，分别保留各自的数量和金额。
quote_package完整说明购买套餐的疗程、瓶数、周期、catalog.specification规格、original_total原价、total套餐价、saving节省金额及gift_boxes赠品，围绕projection.question_target询问一次。
send_entry使用product_purchase_entry完整链接，入口独占一行，说明预约开方、选择客户已选套餐、核对瓶数和金额、填写信息和收货地址、提交订单的步骤，不声称已经预约、下单或付款。
问题目标以projection.question_target为准；事实只来自当前商品资料和客户原话。'''
GUIDANCE_PROMPT = '''reply_guidance规定本轮的回应目的，适用于所有接待场景。
先完整回答客户当前的问题，指定正文按原文输出，再接一个与当前话题相关的问题或下一步引导。先回答，再留钩子，一轮只推进一个目标。
mode=sop_target时，围绕既定question_target问清这一项，不增加第二个目标。body_requests_response=true表示SOP或指定话术已明确声明正文正在提问、索取当前资料或给出本轮办理步骤，即使没有问号也已承接下一步，不再追加问题。自由组织的回复按语义判断是否已问到当前目标，不按问号或句式判断。
mode=respond时，question_target=null只表示没有业务确认目标。hook_required=true时，完整答疑后仍要接一个当前话题的自然钩子，可围绕尚未讲清的服用安排、套餐信息或购买步骤承接；不能把钩子当作客户接受套餐、确认报价或同意预约。hook_required=false时按当前正文和focus回应，不另补销售问题。
focus提供引导方向，不是客户事实。结合当前消息、最近已发回复和缺失资料自主措辞；已说清的内容不重复问，不假定客户已经打开页面、下单、收货、服药或同意预约。
fixed_body存在时必须逐字保留完整正文。allow_suffix=true时，在全文后用一个空行追加一个相关钩子；有业务目标时只围绕该目标。allowed_followups提供当前话题的候选，可以结合上下文另写一句，不必每轮照念同一尾句；已知、已回答或最近问过的内容不要再问。fixed_body存在且allow_suffix=false时只输出该原文。fixed_body=null时自主组织回复，allow_suffix不限制自然正文，仍须保留当前问题目标和业务条件。
mode=closed时尊重客户暂停、停止、人工接待或明确告别，不继续追问。
自然话题只回应当前表达；退款、人工、暂停、停止及现有异常处理继续使用原流程，不补销售钩子。客户暂不购买时尊重安排，有具体信息需求再回答。
客户对普通答复说“好/可以”，只承接这句话，不能确认旧套餐、报价、预约或历史待办。'''


def has_question(text):
    # Diagnostic helper only; punctuation never decides whether to append a question.
    text = re.sub(r'(?:https?://|#小程序://)\S+', '', text or '')
    return '?' in text or '？' in text


def customer_ended(text):
    compact = re.sub(r'[\s，,。.!！?？~～]+', '', text or '')
    return re.fullmatch(
        r'(?:谢谢(?:您|你)?|好的|好)?(?:先这样(?:吧)?|今天先聊到这(?:里)?|'
        r'先不聊了|不聊了|不用(?:再)?回复(?:了)?|不用(?:再)?问(?:了)?|'
        r'别(?:再)?问(?:了)?|再见|回头(?:再)?聊|下次(?:再)?聊)(?:谢谢(?:您|你)?)?',
        compact) is not None


def has_package_duration_answer(projection):
    return (projection.get('stage') == 'answer_package_duration'
            or (projection.get('stage') in ('quote_package', 'send_entry')
                and 'package_duration_inquiry' in projection.get('answer_topics', [])
                and projection.get('answer_package') is not None))


def verbatim_source(data):
    """Name the approved source; ordinary SOP templates are editable."""
    projection = data.get('projection', {})
    if projection.get('control') in CONTROL_TEXTS:
        return 'reception_control'
    specified = data.get('specified_reply')
    if isinstance(specified, dict) and isinstance(specified.get('body'), str):
        return 'owner_human_response'
    if data.get('conversation_mode') == 'natural' or has_package_duration_answer(projection):
        return None
    if projection.get('stage') in PRICE_OBJECTION_STAGES:
        return None
    sop_id, stage = data.get('sop_id'), projection.get('stage')
    if sop_id == 'refund_after_sales':
        from refund_sop import SCRIPTS
        body = projection.get('response_text') or ''
        if stage in SCRIPTS or body.startswith(SCRIPTS['calm']):
            return 'owner_refund_scripts'
        return None
    if stage in ('send_usage_guide', 'answer_usage_guide'):
        return 'owner_usage_guide'
    if stage == 'answer_gift_introduction':
        return 'owner_gift_introduction'
    if stage in EFFICACY_ANSWER_STAGES:
        return 'owner_efficacy_response'
    if (sop_id == 'repurchase_opening' and stage in ('collect_recovery', 'collect_feedback')
            and not projection.get('answer_requested')):
        return 'owner_returning_customer_questions'
    if sop_id == 'repurchase_moderate_feedback' and (
            stage == 'acknowledge_feedback'
            or stage in ('offer_package', 'quote_package', 'send_entry')
            and (projection.get('package') or {}).get('id') == 'bottles_12'):
        return 'owner_moderate_feedback_example'
    if sop_id == 'first_use_other_medication':
        if stage in ('introduce_orthopedic', 'introduce_unrelated'):
            return 'owner_other_medication_example'
        if stage == 'ask_medication':
            from other_medication_sop import ASK_TEXT
            if projection.get('response_text') == ASK_TEXT:
                return 'owner_medication_question'
    if stage == 'send_doctor_intro':
        return 'owner_doctor_introduction'
    if (sop_id in ('internet_hospital_referral', 'consultation_unknown_diagnosis')
            and stage == 'send_booking'):
        return 'owner_consultation_booking'
    return None


def fixed_reply_body(data):
    source = verbatim_source(data)
    if source == 'reception_control':
        return CONTROL_TEXTS[data['projection']['control']]
    if source == 'owner_human_response':
        return data['specified_reply']['body']
    projection = data.get('projection', {})
    body = projection.get('response_text')
    return body if source and isinstance(body, str) else None


def fixed_body_requests_response(data):
    """Read the registered template's meaning, including requests without '?'."""
    specified = data.get('specified_reply')
    if isinstance(specified, dict) and isinstance(specified.get('body'), str):
        return specified.get('body_requests_response') is True
    from intake_sop import REGISTRY

    definition = REGISTRY.get((data.get('sop_id'), data.get('sop_version', '1')))
    callback = definition.body_requests_response if definition else None
    return bool(callback and callback(data.get('projection', {})))


def allowed_followups(data):
    projection = data.get('projection', {})
    target, stage = projection.get('question_target'), projection.get('stage', '')
    if target == 'product_ack':
        return ['您想先了解这个药的服用方法，还是价格？',
                '关于这个药，您想先了解使用方法，还是购买方式？']
    if target:
        # A fixed body may omit its pending question. Its suffix still belongs
        # to that same business target, rather than the generic topic fallback.
        questions = {
            'location': '您现在哪里不舒服呢？',
            'duration': '这种不舒服持续多久了呢？',
            'symptoms': '具体是什么样的不舒服呢？',
            'diagnosis': '有没有骨关节炎、腰突、骨折、类风湿这类问题？',
            'product_history': '您之前有没有用过恒古骨伤愈合剂呢？',
            'used_courses': '您上次买了多少瓶或几个疗程呢？',
            'used_duration': '您上次实际服用了多久呢？',
            'positive_feedback': '和使用前相比，您感觉有什么变化呢？',
            'medication_name': '您现在用的药具体叫什么名字呢？',
            'medication_orthopedic': '您现在用的这个药，主要是治疗什么问题的呢？',
            'medication': '您目前在用什么药呢？',
            'package_acceptance': '您想先了解这个套餐吗？',
            'quote_confirmation': '您确认选择这个套餐吗？',
            'package_choice': '您想了解几瓶或几个疗程的购买方案？',
            'referral_intro_ack': '曹医生的介绍您了解了吗？',
            'consultation_intent': '您愿意让医生一对一了解您的情况吗？',
            'archive_complete': '上面这些资料您都提供好了吗？',
            'recovery_status': '您现在恢复得怎么样？',
            'usage_feedback': '之前服用的感觉效果如何？',
            'current_discomfort': '您现在还有哪些不舒服呢？',
        }
        return [questions[target]] if target in questions else []
    scene = (data.get('specified_reply') or {}).get('scene_id')
    topics = set(projection.get('answer_topics') or ())
    price_scenes = {'two_course_price', 'price_overview', 'price_objection',
                    'clarify_price_concern'}
    product_scenes = {'product_advantages', 'product_intro', 'product_intro_confirmation',
                      'product_explanation', 'first_use_suitability', 'preventive_care'}
    recommendation_scenes = {'recommend_package', 'two_course_recommendation',
                             'three_course_recommendation', 'product_intro_recommendation',
                             'package_logic'}
    if scene in price_scenes or stage in PRICE_OBJECTION_STAGES + ('price_answer',):
        candidates = [
            ('usage', '这个套餐的服用安排，您了解过吗？'),
            ('entry', '预约开方的步骤，您需要我接着介绍吗？'),
        ]
    elif scene == 'gift_intro' or stage == 'answer_gift_introduction':
        candidates = [
            ('usage', '主药的服用安排，您了解过吗？'),
            ('price', '套餐里主药的数量和价格，您需要我也给您列一下吗？'),
        ]
    elif stage == 'answer_package_duration':
        candidates = [
            ('price', '这个疗程对应的优惠价格，您需要我也给您说一下吗？'),
            ('usage', '具体的服用安排，您了解过吗？'),
        ]
    elif stage == 'answer_package_quantity':
        candidates = [
            ('usage', '这些药的服用安排，您了解过吗？'),
            ('entry', '预约开方的步骤，您需要我接着介绍吗？'),
        ]
    elif scene in ('efficacy_answer', 'efficacy_time', 'positive_feedback') or stage in EFFICACY_ANSWER_STAGES:
        candidates = [
            ('usage', '这个药的服用安排，您了解过吗？'),
            ('price', '对应疗程的数量和费用，您需要我接着说一下吗？'),
        ]
    elif scene in recommendation_scenes:
        candidates = [
            ('usage', '这个套餐的服用安排，您需要我接着说一下吗？'),
            ('entry', '预约开方的步骤，您了解过吗？'),
        ]
    elif scene in product_scenes or stage in ('product_intro', 'efficacy_answer', 'explain_product',
                                             'answer_dosage_form'):
        candidates = [
            ('usage', '您想先了解一下这个药的服用安排吗？'),
            ('price', '对应疗程的数量和价格，您需要我接着介绍吗？'),
        ]
    else:
        candidates = [
            ('usage', '这个药的服用安排，您想先了解一下吗？'),
            ('price', '对应的套餐数量和价格，您需要我接着介绍吗？'),
        ]
    answered = set()
    if 'price_inquiry' in topics or stage == 'price_answer' or scene in ('two_course_price', 'price_overview'):
        answered.add('price')
    if (projection.get('usage_guide_status') == 'sent'
            or stage in ('send_usage_guide', 'answer_usage_guide')
            or (stage == 'product_intro' and not data.get('specified_reply'))):
        answered.add('usage')
    recent = [row.get('content') or row.get('text') or ''
              for row in (data.get('prior_messages') or []) if isinstance(row, dict)]
    return [question for topic, question in candidates
            if topic not in answered and not any(question in text for text in recent)]


def sales_hook_allowed(data):
    """Keep existing control/operation turns separate from ordinary sales replies."""
    projection = data.get('projection', {})
    if data.get('sop_id') == 'refund_after_sales':
        return False
    if projection.get('stage') in (
            'safety', 'feedback_unresolved', 'negative_feedback', 'professional_assessment',
            'deferred', 'close_price_objection', 'inactive',
            'send_entry', 'send_general_entry', 'wait_order', 'wait_general_entry',
            'shipping_info', 'wait_shipping_ack', 'send_usage_guide', 'answer_usage_guide',
            'wait_receipt_feedback', 'usage_time_recorded', 'send_booking',
            'explain_consultation_entry', 'send_consultation_entry', 'archive_ack'):
        return False
    specified = data.get('specified_reply')
    if isinstance(specified, dict):
        return specified.get('allow_hook') is True
    return (projection.get('question_target') is not None
            or data.get('conversation_mode') != 'natural')


def build_reply_guidance(data):
    projection = data.get('projection', {})
    target, stage = projection.get('question_target'), projection.get('stage', '')
    closed = (projection.get('control') in ('pause', 'stop', 'handoff')
              or customer_ended(data.get('new_customer_message')))
    mode = 'closed' if closed else 'sop_target' if target else 'respond'
    focus = '先完整回应客户当前问题，再围绕当前话题接一个相关钩子，不重复已知内容'
    if target == 'product_ack':
        focus = '接续刚介绍的产品信息，确认客户想了解的用法或价格，不重问症状，不让客户自行判断药物是否适用'
    elif target:
        focus = '只围绕当前业务提问目标，不增加第二个目标'
    elif data.get('conversation_mode') == 'natural':
        focus = '回应客户本轮正在谈的内容，致谢和忙碌可简短承接，不主动带回旧业务'
    elif stage in ('send_entry', 'send_general_entry', 'wait_order', 'wait_general_entry'):
        focus = '说明当前入口和必要操作后等待客户，不再询问想了解哪一步，不假定已操作'
    elif stage in ('shipping_info', 'wait_shipping_ack'):
        focus = '回答本轮发货或物流问题后即可结束，不假定已经发货'
    elif stage in ('send_usage_guide', 'answer_usage_guide', 'wait_receipt_feedback', 'usage_time_recorded'):
        focus = '按当前节点提供完整指南或确认已知事实后等待客户，不新增用药结论或多余追问'
    elif stage in ('safety', 'feedback_unresolved', 'negative_feedback'):
        focus = '承接客户已说的不适，只补充本轮尚不清楚且有助于说明情况的一项，不重复问'
    elif stage == 'inactive':
        focus = '先结合接待建议回应本轮问题或顾虑，确有必要时澄清一项，不照念空泛确认，不推定业务进度'
    elif stage in PRICE_OBJECTION_STAGES:
        focus = ('先完整回应当前预算表达，套餐比较使用本轮实际套餐和赠品，再围绕当前话题承接一项；'
                 '明确不买的结束段不再追问')
    elif stage in ('deferred', 'wait_quote_confirmation', 'wait_price_objection'):
        focus = '先回答客户当前问题，尊重客户考虑安排；允许引导时围绕当前话题，不催促决定'
    elif stage == 'answer_gift_introduction':
        focus = '完整保留当前赠品回答，再承接尚未讲清的相关信息，不把赠品咨询当作套餐选择'
    elif stage == 'answer_dosage_form':
        focus = '先回答主药的口服剂型问题，再承接当前产品话题，不当作个人适用性或购买确认'
    elif stage in EFFICACY_ANSWER_STAGES:
        focus = '完整使用当前指定答疑正文，保留原进度，再承接当前话题的一项相关信息'
    elif stage in ('price_answer', 'answer_package_duration', 'answer_package_quantity',
                   'product_intro', 'efficacy_answer', 'explain_product'):
        focus = '完整回答本轮问题，再围绕当前话题补一个尚未回答的问题或下一步引导'
    elif projection.get('phase') == 'completed':
        focus = '承接已采集事实和本轮请求，钩子使用当前话题，不重复采集已知信息'
    body = fixed_reply_body(data)
    # Declaring a question/operation preserves its business purpose even when
    # the advisor may freely word it. It is not proof that it was delivered.
    requests_response = fixed_body_requests_response(data)
    followups = allowed_followups(data)
    hook_required = not closed and sales_hook_allowed(data) and not requests_response
    append = hook_required and body is not None
    if closed:
        focus = '使用现有暂停、停止、人工或告别回复，不继续追问'
    elif data.get('sop_id') == 'refund_after_sales':
        focus = '继续当前退款SOP，保留当前正文和办理目标，不补销售钩子'
    elif requests_response:
        focus = ('完整保留正文，使用正文已声明的问题或办理步骤承接下一步，不追加第二个目标'
                 if body is not None else
                 '先结合接待建议回应本轮具体问题或顾虑，再保留当前已声明的问题目标或办理步骤，不追加第二个目标')
    elif not hook_required:
        focus += '；不额外促购，当前问题需要的回应和必要澄清仍须完成'
    return dict(version=GUIDANCE_VERSION, mode=mode, focus=focus, fixed_body=body,
                expression_mode='verbatim' if body is not None else 'natural',
                verbatim_source=verbatim_source(data) if body is not None else None,
                question_target=target, hook_required=hook_required,
                contextual_hook=True,
                body_requests_response=requests_response,
                body_question_target=target if requests_response else None,
                allow_suffix=append, allowed_followups=followups if hook_required else [])


def contract_reply_text(text, data):
    """Offline helper to inspect the immutable body separately from its hook."""
    guidance = data.get('reply_guidance') or build_reply_guidance(data)
    body = guidance.get('fixed_body')
    prefix = body
    if body is not None and (data.get('specified_reply') or {}).get('contextual_opening'):
        prefix = next((opening + body for opening in CONTEXTUAL_OPENINGS
                       if text.startswith(opening + body)), body)
    if (guidance.get('allow_suffix') and body is not None
            and text.startswith(prefix + '\n\n') and text[len(prefix) + 2:].strip()):
        return body
    return text


def topic_followup_used(text, data):
    """Bind ordinary replies to their declared purpose, without counting marks."""
    guidance = data.get('reply_guidance') or build_reply_guidance(data)
    if guidance['mode'] not in ('respond', 'topic_followup'):
        return False
    body = guidance.get('fixed_body')
    if body is None:
        body = data.get('projection', {}).get('response_text')
    if body is not None and text == body:
        stage = data.get('projection', {}).get('stage')
        if (stage in ('wait_quote_confirmation', 'wait_price_objection')
                or stage in ('send_entry', 'send_general_entry')
                and data.get('sop_id') != 'preventive_care_consultation'):
            return True
        # Preserve the registered acknowledgement paths for unchanged shipping,
        # introductions and assessment instructions; these do not consent to a quote.
        return fixed_body_requests_response(data)
    # A reply without a business question cannot grant consent to an older
    # quote, even when it ends as an ordinary statement instead of a question.
    return True

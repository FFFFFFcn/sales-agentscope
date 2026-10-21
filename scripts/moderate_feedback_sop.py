"""Owner-supplied continuation dialogue for previous use with an average effect."""
import copy
import re

from agentscope.sop import SOP
from intake_sop import SOPDefinition, SALES_FIELDS, FIELDS, OPTIONAL, register_sop
from repurchase_sop import (RepurchaseState, RepurchaseStep, CATALOG, CATALOG_FACTS, ENTRY,
                           SIGNAL_PROMPT as PURCHASE_SIGNALS, affirmative, merge_facts,
                           package_from, chosen_package, inquiry_without_selection, package_selected_this_turn,
                           project as purchase_project, response as purchase_response,
                           actual_question, ANSWER_STAGES)

SOP_ID = 'repurchase_moderate_feedback'
SIGNAL_PROMPT = '''moderate_feedback表示客户本人明确评价本品“效果一般/感觉一般/效果不太明显/有点效果”。
“效果一般”不提取negative_feedback或positive_feedback；“没有效果/没有改善/效果不好”提取negative_feedback，不当作moderate_feedback；“现在还是腰痛不舒服”只说明current_discomfort，不表示用后异常或效果变差。不能把旧效果好覆盖本轮效果一般。
首次采集结束后，使用过且效果一般进入专门承接流程；本流程不追问旧购买数量或旧服用时长，先了解现在身体情况。已有明确current_discomfort时直接复用，不重复问。
acknowledge_feedback后客户说当前症状，提取current_discomfort；推荐offer_package实际送达后“那继续吃看看”提取package_acceptance；完整报价quote_package实际送达后“好”仅提取quote_confirmation。不能将一次短答同时确认推荐和报价，不能把回答当前症状当作同意购买。
客户只是问套餐可吃多久或价格时只提取对应咨询字段，不当作选择套餐。客户明确暂不继续时defer_purchase=answered；只有本轮明确恢复购买才继续。退款/人工/暂停/用后异常保持原控制规则。
本轮只评价别人使用、引用、假设、反问或否认“效果一般”时，不提取moderate_feedback=answered。'''
ANALYSIS_PROMPT = '''分析客户原文，提交结构化分析，不回复客户。只输出allowed_fields。value和evidence保留客户连续原文，不补写语义结论。optional_question固定null。''' + PURCHASE_SIGNALS + '\n' + SIGNAL_PROMPT
REPLY_PROMPT = '''只输出客户可见的纯文本正文，不输出JSON或内部字段。结合本轮使用感受和接待建议自然回应，保留当前业务目标和条件；reply_guidance.fixed_body标记的用户示例正文逐字保留，其余projection.response_text仅供表达参考。只围绕projection.question_target表达业务问题。不跨步，不改写主药单位、套餐、赠品总量或完整入口。主药单位为瓶；田七镇痛膏为盒。指南仅在本节点提供意向，不表示已经发送资料。不声称已经预约、开方、下单、付款或已完成其他操作。'''
CATALOG_DATA = copy.deepcopy(CATALOG_FACTS)
CATALOG_DATA.update(default_package='bottles_12', script_source='owner_supplied_2026_10_19',
                    gift_note='2疗程赠品总量为1盒田七镇痛膏')
ACKNOWLEDGEMENT_TEXT = ('坚持按疗程调理效果才稳定，很多客户症状缓解后中断服用很容易反复。\n'
                        '您现在的身体情况是什么样的呢？我帮您看看后续服用周期、忌口和居家养护搭配，'
                        '您需要的话发您骨关节养护指南，帮您加快恢复。\n'
                        '后面续购巩固疗程，咱们套餐活动囤货性价比更高哈。')


def is_moderate_feedback(text):
    text = re.sub(r'(?:并不是|不是|并非|不能说)(?:完全|一点)?(?:没(?:有)?效果|没(?:有)?改善|效果不好)', '', text)
    reports = list(re.finditer(r'(?:效果|疗效|感觉)(?:也|还|就)?(?:比较|很|挺)?一般|'
                               r'(?:用着|吃着)(?:感觉)?一般|效果不(?:太|怎么)明显|有(?:一)?点(?:效果|改善)', text))
    if not reports:
        return False
    report = reports[-1]
    before = text[:report.start()]
    left = max((m.end() for m in re.finditer(r'[，,。；;！!？?\n]', before)), default=0)
    following = re.search(r'[，,。；;！!？?\n]', text[report.end():])
    right = report.end() + following.start() + 1 if following else len(text)
    clause = text[left:right]
    owners = re.findall(r'我|别人|朋友|家人|同事', before)
    return (not re.search(r'如果|假如|要是', before)
            and (not owners or owners[-1] == '我')
            and not re.search(r'(?:不是|并非|不算).{0,4}一般|'
                              r'(?:没(?:有)?|不)(?:觉得|认为|感觉).{0,4}一般|'
                              r'(?:是不是|是否|会不会).{0,6}(?:效果|疗效|感觉)|'
                              r'(?:一般|明显|效果|改善)(?:吗|么)[？?]?|(?:一般|明显)[？?]', clause)
            and not re.search(r'没(?:有)?效果|没(?:有)?改善|效果不好', text[report.end():]))


def moderate_feedback_confirmed(facts):
    moderate = facts.get('moderate_feedback', {})
    if moderate.get('status') != 'answered' or not is_moderate_feedback(moderate.get('evidence', '')):
        return False
    negative = facts.get('negative_feedback', {})
    if negative.get('status') != 'answered':
        return True
    moderate_seq, negative_seq = moderate.get('through_seq'), negative.get('through_seq')
    return (isinstance(moderate_seq, int) and isinstance(negative_seq, int)
            and moderate_seq > negative_seq)


def negative_feedback_confirmed(facts):
    if not affirmative(facts, 'negative_feedback'):
        return False
    moderate = facts.get('moderate_feedback', {})
    if moderate.get('status') != 'answered':
        return True
    negative_seq = facts['negative_feedback'].get('through_seq')
    moderate_seq = moderate.get('through_seq')
    return (isinstance(negative_seq, int) and isinstance(moderate_seq, int)
            and negative_seq >= moderate_seq)


def eligible(projection, source_id):
    facts = projection.get('sales_facts', {})
    if (projection.get('control') in ('pause', 'stop', 'handoff')
            or not affirmative(facts, 'used_before')
            or any(affirmative(facts, name) for name in ('safety_issue', 'defer_purchase'))
            or not moderate_feedback_confirmed(facts)):
        return False
    if source_id == 'first_consultation':
        return projection.get('phase') == 'completed' and projection.get('outcome') in ('complete', 'incomplete')
    if source_id == 'repurchase_opening':
        from repurchase_opening_sop import collection_complete
        return collection_complete(projection)
    return source_id == 'repurchase_positive_feedback'


class ModerateFeedbackState(RepurchaseState):
    acknowledgement_delivered: bool = False


class ModerateFeedbackStep(RepurchaseStep):
    state_type = ModerateFeedbackState

    def __init__(self, payload):
        super().__init__(payload)
        self.name = 'moderate_feedback_continuation'

    def apply(self, state):
        p = self.payload
        if p['action'] == 'delivered':
            return super().apply(state)
        if p['action'] != 'advance':
            return
        seed = p.get('inherited_projection')
        if seed and not state.sales_facts:
            state.sales_facts = copy.deepcopy(seed.get('sales_facts', {}))
            state.inherited_slots = copy.deepcopy(seed.get('slots', {}))
            if p.get('inherited_sop_id') == 'repurchase_positive_feedback':
                state.package = copy.deepcopy(seed.get('purchase_package'))
                if state.package is not None and state.package not in CATALOG:
                    raise ValueError('Inherited moderate feedback package violates catalog')
                for name in ('offered_package', 'quoted_package', 'accepted_package', 'link_package',
                             'after_sales_started', 'shipping_answered', 'receipt_reminder_sent',
                             'receipt_reported', 'usage_start_time', 'general_entry_delivered',
                             'price_objection_delivered_step'):
                    if name in seed:
                        setattr(state, name, copy.deepcopy(seed[name]))
                state.guide_delivered = seed.get('usage_guide_status') == 'sent'
        analysis = p.get('analysis') or {}
        updates = analysis.get('updates', [])
        opening_seed = seed and p.get('inherited_sop_id') == 'repurchase_opening'
        if not opening_seed:
            merge_facts(state.sales_facts, updates, p['binding'])
        for update in ([] if opening_seed else updates):
            name = update['field']
            if name in FIELDS + OPTIONAL and (name not in state.inherited_slots or update.get('source', 'current') == 'current'):
                old = state.inherited_slots.get(name, {})
                incoming = {key: copy.deepcopy(update.get(key)) for key in ('status', 'value', 'evidence', 'source')}
                incoming.update(request_id=p['binding']['request_id'], through_seq=p['binding'].get('through_seq'))
                previous = {key: value for key, value in old.items() if key != 'history'}
                if incoming != previous:
                    history = copy.deepcopy(old.get('history', []))
                    if previous:
                        history.append(previous)
                    state.inherited_slots[name] = {**incoming, 'history': history}
        current = {u['field']: u for u in updates if u.get('source', 'current') == 'current'}
        control = analysis.get('control', 'continue')
        if control == 'handoff':
            state.control = 'handoff'
        elif control == 'resume':
            state.control = 'continue'
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
        state.pending_action = state.pending_question = None
        reference = self.restore_answer(state)
        if state.control in ('pause', 'stop', 'handoff'):
            state.stage = state.control
            return
        if affirmative(state.sales_facts, 'safety_issue'):
            state.stage = 'safety'
            return
        if negative_feedback_confirmed(state.sales_facts):
            state.stage = 'negative_feedback'
            return
        if not affirmative(state.sales_facts, 'used_before') or not moderate_feedback_confirmed(state.sales_facts):
            state.stage = 'inactive'
            return
        if self.usage_guide_request(state, current):
            return
        if self.efficacy_question(state, current):
            return
        if self.gift_question(state, current):
            return
        if self.price_objection(state, current, reference):
            return
        if affirmative(state.sales_facts, 'defer_purchase'):
            state.stage = 'deferred'
            return
        if self.catalog_question(state, current, reference):
            return
        self.advance_purchase(state, current)
        answer = next((stage for field, stage in (('efficacy_inquiry', 'efficacy_answer'),
                                                  ('product_intro_request', 'product_intro'))
                       if affirmative(current, field)), None)
        if answer:
            state.resume_stage = state.stage
            state.answer_package = copy.deepcopy(state.package or CATALOG[4])
            state.stage = answer
            state.pending_question = state.pending_action = None
            self.pending(state)

    def advance_purchase(self, state, current):
        if self.after_sales(state, current):
            return
        yes = lambda name: affirmative(current, name)
        choice = current.get('package_choice')
        if choice and choice['status'] == 'answered' and not inquiry_without_selection(choice['evidence']):
            package = package_from(choice['value'])
            if package is None:
                state.package = None
                state.offered_package = state.quoted_package = state.accepted_package = state.link_package = None
                state.stage = 'clarify_package'
                self.pending(state, 'package_choice')
                return
            if state.package != package:
                state.package = package
                state.offered_package = state.quoted_package = state.accepted_package = state.link_package = None
            state.accepted_package = package['id']
        if state.package is None and affirmative(state.sales_facts, 'package_choice'):
            fact = state.sales_facts['package_choice']
            package = None if inquiry_without_selection(fact['evidence']) else package_from(fact['value'])
            if package is None:
                state.stage = 'clarify_package'
                self.pending(state, 'package_choice')
                return
            state.package = package
            state.accepted_package = package['id']
        state.package = self.recommendation_package(state, current)
        package_id = state.package['id']
        if yes('request_link') and chosen_package(state):
            state.stage = 'send_entry'
        elif yes('request_link'):
            state.stage = 'send_general_entry'
        elif package_selected_this_turn(state, current):
            state.accepted_package = package_id
            state.stage = 'send_entry'
        elif state.link_package == package_id:
            state.stage = 'wait_order'
        elif state.quoted_package == package_id:
            state.stage = 'wait_quote_confirmation'
        elif state.accepted_package == package_id:
            state.stage = 'quote_package'
        elif 'current_discomfort' not in state.sales_facts:
            state.stage = 'acknowledge_feedback'
        else:
            state.followup_complete = True
            state.stage = 'offer_package'
        target = {'acknowledge_feedback': 'current_discomfort', 'offer_package': 'package_acceptance',
                  'quote_package': 'quote_confirmation'}.get(state.stage)
        self.pending(state, target)


def response(state):
    package = state.package
    if state.stage == 'acknowledge_feedback':
        return ACKNOWLEDGEMENT_TEXT
    if state.stage == 'offer_package':
        if package['id'] != 'bottles_12':
            return purchase_response(state)
        return ('按照您现在的情况，不少同类型患者朋友会继续选择24天2疗程标准套餐来继续巩固，'
                '坚持下来调理效果也会更稳定，边调边补，也会更好。您看要不要继续服用呢？')
    if state.stage == 'quote_package':
        if package['id'] != 'bottles_12':
            return purchase_response(state)
        return ('好的哈，咱们2个疗程是用24天，有12瓶，优惠后的套餐价852元，直接省216元，'
                '您是有用过的，也算是老客户啦，我这边特别申请再赠送您1盒田七镇痛膏哈，'
                '这个是外用的，可以贴在疼痛不舒服的地方')
    if state.stage == 'send_entry':
        if package['id'] != 'bottles_12':
            return purchase_response(state)
        return (f'好的，您点这个链接进入下单：\n{ENTRY}\n'
                f"点预约开方，选择套餐是2个疗程，核对{package['bottles']}瓶、{package['total']}元，并预约开方填写您的信息，"
                '直到填写地址提交订单就好哈，不清楚的就随时跟我说')
    return purchase_response(state)


def project(run):
    result = purchase_project(run)
    result.update(response_text=response(run.steps[0]),
                  acknowledgement_delivered=run.steps[0].acknowledgement_delivered,
                  flow_version='moderate-feedback-2026-10-19')
    return result


def validate_reply(text, projection):
    if text != projection['response_text']:
        raise ValueError('Moderate feedback reply must match configured text')


def body_requests_response(projection):
    if projection.get('stage') == 'quote_package':
        return (projection.get('package') or {}).get('id') != 'bottles_12'
    return projection.get('stage') in (
        'acknowledge_feedback', 'offer_package', 'answer_package_quantity',
        'clarify_package', 'collect_courses', 'collect_duration',
        'collect_current_condition', 'collect_feedback',
        'confirm_usage_start', 'ask_usage_time',
    )


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [ModerateFeedbackStep(p)]), project,
             lambda *args: None, actual_question, fields=FIELDS + OPTIONAL + SALES_FIELDS,
             optional_fields=(), analysis_prompt=ANALYSIS_PROMPT, reply_prompt=REPLY_PROMPT,
             body_requests_response=body_requests_response))

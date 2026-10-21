"""Post-intake purchase consultation with receipt-bound introductions and quotes."""
import copy
import re
from agentscope.sop import SOP, SOPStepRunState
from intake_sop import SOPDefinition, SALES_FIELDS, FIELDS, OPTIONAL, register_sop
from first_use_sop import (FirstUseState, FirstUseStep, project as first_project,
                           response as first_response, CATALOG_DATA, ENTRY, FIRST_SIGNALS,
                           body_requests_response as first_body_requests_response)
from other_medication_sop import SCOPE_TEXT
from repurchase_sop import (affirmative, ANALYSIS_PROMPT, actual_question, ANSWER_STAGES,
                            catalog_answer_text, package_label, bottle_quote_text, bottle_entry_text)
from price_objection_policy import PRICE_OBJECTION_STAGES

SOP_ID = 'first_consultation_purchase'
ENTRY_FIELDS = ('recommendation_intent', 'product_ack', 'suitability_inquiry', 'dosage_form_inquiry', 'usage_guide_inquiry', 'price_inquiry', 'package_duration_inquiry',
                'price_objection', 'package_choice', 'package_acceptance', 'quote_confirmation', 'request_link')
SIGNALS = '''price_inquiry=客户询问价格；price_objection=客户明确认为贵或预算不够。“这个贵吗”是询价；“还是很贵啊”是价格异议，不要把二者混为一项。
完整报价已实际发送后，客户明确接受最近已报价套餐才提取quote_confirmation；尚未发送完整报价时不能当作报价确认。价格异议的价值说明、低投入选项和体面结束不是套餐确认问题，客户仅说“好/知道了”只承接本段，不提取购买同意；“就买这个/按这个套餐买”等明确表达才按原话提取。
不能把嫌贵当作拒绝购买或接受报价；只有明确暂不买时才提取defer_purchase。客户改变套餐时记录package_choice，不把顾问推荐当作客户选择。
medication记录当前治疗方式，理疗和贴膏等均可。已提供的症状、持续时间、治疗和本品使用经历不重复询问。
''' + FIRST_SIGNALS + '''
本SOP的introduce_product和explain_product在同一条回复中介绍产品、结合客户已说的症状并推荐当前套餐。按最近实际发送的正文理解回答：客户明确同意选用所推荐套餐才提取package_acceptance；仅表示看懂产品信息或同意继续了解仍是product_ack，不作为套餐选择。推荐不等于客户已经选购或确认报价。
'''
REPLY_PROMPT = '''你是接待顾问，只输出客户可见的纯文本正文，不输出JSON或内部字段。价格异议按projection.price_objection_step选定的本段主干回应，套餐比较表达适配上下文及当前商品资料；其他节点参考projection.response_text并结合接待建议自然回应，不重复产品介绍或报价。reply_guidance.fixed_body标记的用户原文完整保留。
introduce_product和explain_product必须同轮包含产品介绍、客户已提供的具体症状及当前套餐建议，使用projection.response_text中的已知事实和商品数量；不能只介绍通用适应症后让客户在用法和价格中二选一。症状联系只说明产品作用与客户咨询方向，不作个体用药、治愈或疗效保证，套餐天数取自catalog。普通适用范围咨询先在本SOP回答，购买仍沿用现有入口的预约开方步骤。
只围绕projection.question_target表达业务问题；目标为空时可为回应当前诉求作必要澄清，不借此确认套餐或购买。不暴露内部字段。'''
CATALOG_DATA = copy.deepcopy(CATALOG_DATA)
CATALOG_DATA.update(default_package='bottles_12', objection_gift='1盒田七镇痛膏',
                    objection_gift_source='owner_confirmed_2026_10_16')


def current_request(analysis):
    return any(u['field'] in ENTRY_FIELDS and u['status'] == 'answered'
               and u.get('source', 'current') == 'current'
               for u in (analysis or {}).get('updates', []))


def unused_after_intake(projection, source_id):
    """An explicit first-use fact starts the advisor's product introduction."""
    if (source_id != 'first_consultation' or projection.get('phase') != 'completed'
            or projection.get('outcome') not in ('complete', 'incomplete')):
        return False
    fact = projection.get('sales_facts', {}).get('used_before', {})
    value, evidence = fact.get('value'), fact.get('evidence')
    if (fact.get('status') != 'declined' or not isinstance(value, str) or not value.strip()
            or not isinstance(evidence, str) or not evidence.strip() or value not in evidence):
        return False
    if any(word in value + evidence for word in (
            '不想说', '不方便说', '不愿说', '不愿回答', '不想回答', '不说',
            '不知道', '不清楚', '不确定', '记不清', '不记得', '没印象', '没有印象',
            '不了解', '如果', '假如', '假设', '可能', '也许')):
        return False
    # Starting use is distinct from finishing a course or using it for long.
    if re.search(r'(?:没(?:有)?|未|从未|不曾)(?:开始)?'
                 r'(?:使用过|服用过|用过|服过|吃过|喝过|使用|服用|用|吃|喝)'
                 r'(?!过|完|够|好|尽|出|到|上|多久|多长|几|多少|太久|很久|效)', value):
        return True
    history = projection.get('slots', {}).get('product_history', {})
    return (value.strip(' \t\r\n，,。.!！?？') in ('没有', '没', '无')
            and history.get('status') == 'answered'
            and history.get('value') == value and history.get('evidence') == evidence)


def transition_reason(projection, analysis, source_id):
    return ('first_use_introduction' if unused_after_intake(projection, source_id)
            and not current_request(analysis) else 'consultation_purchase_requested')


def eligible(projection, analysis, source_id):
    if source_id == 'first_use_other_medication' and projection.get('owns_purchase_flow'):
        return False
    facts = projection.get('sales_facts', {})
    current = {u['field']: u for u in (analysis or {}).get('updates', [])
               if u.get('source', 'current') == 'current' and u['status'] == 'answered'}
    if (source_id == 'first_use_other_medication' and projection.get('answering_product_question')
            and not any(name in current for name in ('price_inquiry', 'price_objection',
                                                      'package_choice', 'package_acceptance',
                                                      'quote_confirmation', 'request_link'))):
        return False
    if (projection.get('control') in ('pause', 'stop', 'handoff')
            or facts.get('used_before', {}).get('status') == 'answered'
            or any(affirmative(facts, f) for f in ('safety_issue', 'defer_purchase'))):
        return False
    if source_id == 'first_consultation':
        if projection.get('phase') != 'completed' or projection.get('outcome') not in ('complete', 'incomplete'):
            return False
    elif source_id == 'first_use_other_medication':
        if projection.get('product_introduced') is not True:
            return False
    elif source_id != 'first_use_recommendation':
        return False
    return current_request(analysis) or unused_after_intake(projection, source_id)


class PurchaseState(FirstUseState):
    gift_package: str | None = None
    treatment_asked: bool = False


class PurchaseStep(FirstUseStep):
    state_type = PurchaseState
    default_bottles = 12
    requires_unused = False

    def __init__(self, payload):
        super().__init__(payload)
        self.name = 'consultation_purchase'

    def apply(self, state):
        p = self.payload
        if p['action'] == 'delivered':
            return super().apply(state)
        if p['action'] != 'advance':
            return
        seed = p.get('inherited_projection') or {}
        progress = p.get('inherited_purchase_state')
        if not p.get('saved') and progress:
            # Carry only business progress, never the source native step identity/phase.
            for key in FirstUseState.model_fields.keys() - SOPStepRunState.model_fields.keys():
                if key in progress and key not in ('pending_action', 'pending_question'):
                    setattr(state, key, copy.deepcopy(progress[key]))
            if not any((state.offered_package, state.quoted_package, state.accepted_package, state.link_package,
                        affirmative(state.sales_facts, 'package_choice'))):
                state.package = None
        if not p.get('saved') and seed.get('product_introduced') is True:
            state.product_introduced = True
        super().apply(state)
        if (not p.get('saved') and progress and state.stage in PRICE_OBJECTION_STAGES
                and progress.get('stage') == state.stage):
            # The source already resolved this turn's inquiry subject. Preserve
            # it separately from the older selected purchase package.
            state.answer_package = copy.deepcopy(progress.get('answer_package'))
        updates = (p.get('analysis') or {}).get('updates', [])
        current = {u['field']: u for u in updates if u.get('source', 'current') == 'current'}
        for update in updates:
            if update['field'] in FIELDS + OPTIONAL:
                if update['field'] not in state.inherited_slots or update.get('source', 'current') == 'current':
                    entry = {k: update.get(k) for k in ('status', 'value', 'evidence', 'source')}
                    entry.update(request_id=p['binding']['request_id'], through_seq=p['binding'].get('through_seq'))
                    old = state.inherited_slots.get(update['field'], {})
                    history = copy.deepcopy(old.get('history', []))
                    previous = {k: v for k, v in old.items() if k != 'history'}
                    if previous != entry:
                        if previous:
                            history.append(previous)
                        state.inherited_slots[update['field']] = {**entry, 'history': history}
        if state.package and state.gift_package != state.package['id']:
            state.gift_package = None
        if (state.control in ('pause', 'stop', 'handoff') or state.after_sales_started
                or state.stage in ANSWER_STAGES
                or state.stage in ('safety', 'deferred', 'clarify_package', 'send_general_entry', 'wait_general_entry')):
            return
        if affirmative(state.sales_facts, 'used_before'):
            state.stage = 'inactive'
            state.pending_action = state.pending_question = None
            return
        package_id = state.package['id']
        if state.gift_package != package_id:
            state.gift_package = None
        state.pending_action = state.pending_question = None
        if state.stage in ('send_entry', 'wait_order'):
            if state.stage == 'send_entry':
                self.pending(state, None)
            return
        if affirmative(current, 'suitability_inquiry'):
            state.stage = 'explain_product'
        elif state.quoted_package == package_id:
            state.stage = 'wait_price_objection' if state.gift_package == package_id else 'wait_quote_confirmation'
        elif (state.stage == 'quote_package' or state.product_introduced
              or state.accepted_package == package_id
              or affirmative(state.sales_facts, 'price_inquiry')
              or affirmative(state.sales_facts, 'price_objection')):
            state.stage = 'quote_package'
        elif (not state.treatment_asked and 'medication' not in state.inherited_slots
              and not any(affirmative(current, f) for f in ('price_inquiry', 'price_objection', 'request_link'))):
            state.stage = 'ask_treatment'
        target = {'ask_treatment': 'medication', 'introduce_product': 'package_acceptance',
                  'explain_product': 'package_acceptance', 'quote_package': 'quote_confirmation',
                  'price_objection': 'quote_confirmation', 'discuss_budget': 'package_choice'}.get(state.stage)
        if state.stage not in ('wait_price_objection', 'wait_quote_confirmation', 'inactive'):
            self.pending(state, target)


def symptom_connection(state):
    """Use confirmed customer wording without promoting symptoms into a diagnosis."""
    values = []
    for field in ('location', 'diagnosis', 'symptoms'):
        fact = state.inherited_slots.get(field, {})
        value, evidence = fact.get('value'), fact.get('evidence')
        if (fact.get('status') == 'answered' and isinstance(value, str) and value.strip()
                and isinstance(evidence, str) and value in evidence):
            if not any(value in known for known in values):
                values = [known for known in values if known not in value]
                values.append(value)
    if not values:
        return ''
    return ('结合您提到的' + '、'.join('“' + value + '”' for value in values)
            + '，可以重点了解本品消肿止痛、接骨续筋等骨伤方面的作用。')


def product_recommendation(state):
    package = state.package
    introduction = (first_response(state).removesuffix('您可以先了解一下这个药。')
                    if state.stage == 'introduce_product' else SCOPE_TEXT)
    recommendation = (f"套餐建议先了解{package_label(package)}，共{package['bottles']}瓶，"
                      f"可用{package['days']}天。您这次先选这个套餐吗？"
                      if package['courses'] else
                      f"购买方案可以先了解{package_label(package)}，您这次先选这个方案吗？")
    return '\n\n'.join(part for part in (introduction, symptom_connection(state), recommendation) if part)


def response(state):
    p = state.package
    if state.stage in ('introduce_product', 'explain_product'):
        return product_recommendation(state)
    if state.stage == 'ask_treatment':
        return '您现在在做什么治疗，或者在用什么药呢？'
    if state.stage == 'quote_package':
        label = f"{p['courses']}个疗程，" if p['courses'] else ''
        prefix = catalog_answer_text(state.answer_package, state.answer_topics)
        if not p['courses']:
            return (prefix + '\n' if prefix else '') + bottle_quote_text(p)
        return (prefix + '\n' if prefix else '') + f"您可以先了解这个套餐：{label}共{p['bottles']}瓶，{p['days']}天，套餐价{p['total']}元，省{p['saving']}元。您看这个套餐可以吗？"
    if state.stage == 'wait_price_objection':
        return '您可以先考虑一下，有想了解的再跟我说。'
    if state.stage == 'send_entry':
        label = package_label(p)
        prefix = catalog_answer_text(state.answer_package, state.answer_topics)
        if not p['courses']:
            return (prefix + '\n' if prefix else '') + bottle_entry_text(p)
        return (prefix + '\n' if prefix else '') + f"好的，您点这个链接进入下单：\n{ENTRY}\n点击预约开方，选择{label}，核对{p['bottles']}瓶、{p['total']}元，填写信息和收货地址，提交订单。有不清楚的地方随时跟我说。"
    return first_response(state)


def project(run):
    result = first_project(run)
    state = run.steps[0]
    result.update(response_text=response(state), gift_package=state.gift_package,
                  treatment_asked=state.treatment_asked,
                  quoted_package=state.quoted_package, link_package=state.link_package)
    return result


def validate_reply(text, projection):
    if text != projection['response_text']:
        raise ValueError('Consultation purchase reply must match configured text')


def body_requests_response(projection):
    if projection.get('stage') in ('ask_treatment', 'quote_package', 'introduce_product', 'explain_product'):
        return True
    return first_body_requests_response(projection)


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [PurchaseStep(p)]), project,
             lambda *args: None, actual_question, fields=FIELDS + OPTIONAL + SALES_FIELDS, optional_fields=(),
             analysis_prompt=ANALYSIS_PROMPT + '\n' + SIGNALS, reply_prompt=REPLY_PROMPT,
             body_requests_response=body_requests_response))

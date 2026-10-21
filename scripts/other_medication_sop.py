"""First-time consultation while the customer is using another medication."""
from delivery_observations import DeliveryTrackedState, record_delivery

import copy
from fact_semantics import is_explicit_negative_fact
from typing import Any
from pydantic import Field
from agentscope.sop import SOP, SOPPhase, SOPStepBase, SOPStepRunState
from intake_sop import SOPDefinition, register_sop, FIELDS, OPTIONAL, SALES_FIELDS, CONTROL_TEXTS
from efficacy_policy import SPECIFIC_EFFICACY_FIELDS, efficacy_stage, efficacy_reply
from repurchase_sop import (package_from, FIRST_PURCHASE_GIFT_INTRODUCTION,
                            package_label, package_quantity_text, bottle_quote_text, bottle_entry_text)

SOP_ID = 'first_use_other_medication'
FLOW_VERSION = 'other-medication-purchase-questions-2026-10-18'
SIGNALS = '''提取未用过本品但正在使用其他药物的事实。used_before明确没用过本品为declined，不能把没用其他药当作没用过本品。
拒绝回答用药事实为refused，不得记录为表示事实否定的declined；药名或用途不知道为unknown。用途未知或拒答不能推断与骨科无关，更不能推断合用不冲突。
other_medication明确目前正在用其他药为answered，明确现在没用其他药为declined；过去用过、假设、顾问话术不是当前用药事实。
medication_name记录客户正在使用的具体药名，只有“其他药/止痛药/消炎药/骨科药/膏药/药膏/腰痛的膏药”不算具体药名；不清楚为unknown，拒绝提供为refused。已知贴膏药只补问具体名字，不把贴药膏推断为已经缓解。
客户只说“在吃其他药”“在用止痛药”等泛称，表示具体药名尚未提供，不输出medication_name或medication_orthopedic，保留SOP询问药名。只有明确说不知道、记不清药名，或拒绝透露药名，才分别记录对应unknown或refused；不能把尚未提供当作客户不知道或拒答。
medication_orthopedic按明确药名及可靠用途区分：骨科相关为answered，骨科无关为declined，无法判断或多种药物用途混合为unknown。value和evidence保留对应客户连续原话，不生成分类标签充当证据。不得从骨科症状推断现用药用途。
客户已提供具体药名时同时提取medication_name和可确定的medication_orthopedic；回答药品用途时更新medication_orthopedic。当前更正优先，不将旧药用途套用到新药。
request_link=客户本轮明确索取购买链接或下单入口；同时明确数量时提取package_choice。介绍后的购买请求不能只记录为product_ack。
package_choice只记录明确选购数量。“三个疗程可以吃多久”“我问3个疗程可以吃多久”只提取package_duration_inquiry完整问题；“1个疗程多少钱”只提取price_inquiry完整问题，不提取套餐选择、套餐接受或报价确认。以上咨询只引用current。package_duration_inquiry是套餐周期，不是症状时长或过去使用时长。问“怎么购买”或仅索要入口不代表选择默认套餐。answer_package_quantity节点补问的数量只更新所问的咨询字段，不记为购买选择。
product_intro_request=本轮明确要求介绍本品、了解这个药；recommendation_intent=本轮明确要求推荐产品或用药；suitability_inquiry=本轮问自己能不能用、是否适合；efficacy_inquiry=本轮问效果、作用。只问介绍或推荐不表示已了解、有效、接受套餐或确认购买；否定、假设和顾问话术不算客户请求。
每项value必须是evidence中的连续原话，evidence必须是source客户消息中的连续原话，不把意图标签作为value。例如“1个疗程，给我链接”：package_choice.value="1个疗程"，request_link.value="给我链接"，不要写“索要购买链接”。
产品介绍后“我可以吃的是吧”仅提取suitability_inquiry，不确认购买。客户明确同意选用已送达套餐才提取package_acceptance；仅表示想了解套餐或同意继续介绍是product_ack，不当作选购。quote_package完整报价实际发送后的“好的”提取quote_confirmation。shipping_info发货答复实际发送后的“ok”提取shipping_ack。不得将旧问题的回答套到当前节点。
'''
REPLY_PROMPT = '''你是接待顾问，只输出客户可见的纯文本正文，不输出JSON或内部字段。结合客户当前用药表达和接待建议自然回应，projection.response_text是节点参考；reply_guidance.fixed_body标记的用户原文完整保留。只围绕projection.question_target表达业务问题，保留药名、用途分类和后续用药沟通的业务条件；普通话题引导不替代业务目标。仅按当前节点回复，不跨步、不重复欢迎，不暴露内部流程字段。'''
ASK_TEXT = '您现在是在用什么药呢'
ASK_PLASTER_TEXT = '您贴的膏药具体叫什么名字呢？'
PRODUCT_TEXT = ('咱们的恒古骨伤愈合剂，是一款骨伤科口服处方中药，彝药经典组方，主打活血益气、补肝肾、接骨续筋、消肿止痛，促进骨折愈合。'
                '\n\n同时它还能通补结合：一方面活血化瘀、快速缓解肿痛；另一方面补肝肾、强筋骨，兼顾治标止痛和固本修复。')
PRODUCT_INTRODUCTION_TEXT = PRODUCT_TEXT + '\n\n可以理解是不仅治标，也治本的，更好的调养好身体'
PRODUCT_USAGE_TEXT = '每2天服用1次，饭后半小时服用，12天为1个疗程，不用天天喝的'
PRODUCT_BRIEF_TEXT = '咱们的恒古骨伤愈合剂是一款骨伤科口服处方中药，兼顾治标止痛和固本修复的。'
ORTHOPEDIC_TEXT = '这个我知道，跟咱们这个是不一样的呢，' + PRODUCT_INTRODUCTION_TEXT
UNRELATED_TEXT = '您这个药不是调理咱们上面说的问题的，不冲突哈\n' + PRODUCT_TEXT
SCOPE_TEXT = '本品用于新鲜及陈旧骨折、腰椎间盘突出症、骨关节病、股骨头坏死。'
FORMULA_TEXT = ('这个药的组方由三七、红花、人参、黄芪、杜仲、鳖甲等九味药材配伍，是通补结合的。'
                '一方面活血化瘀；另一方面补肝肾、强筋骨，兼顾症状缓解和筋骨调理。')
PURCHASE_FIELDS = ('product_ack', 'suitability_inquiry', 'price_inquiry', 'package_duration_inquiry', 'price_objection',
                   'package_choice', 'package_acceptance', 'quote_confirmation', 'request_link',
                   'order_reported', 'shipping_inquiry', 'shipping_ack', 'receipt_reported',
                   'usage_started', 'usage_start_time')
PRODUCT_QUESTION_FIELDS = ('small_course_efficacy_concern', 'efficacy_time_inquiry',
                           'suitability_inquiry', 'efficacy_inquiry', 'product_intro_request', 'recommendation_intent')


def yes(facts, name):
    return facts.get(name, {}).get('status') == 'answered'


def eligible(projection):
    facts = projection.get('sales_facts', {})
    return (projection.get('control') not in ('pause', 'stop', 'handoff')
            and is_explicit_negative_fact(facts.get('used_before'))
            and yes(facts, 'other_medication') and not yes(facts, 'safety_issue'))


class MedicationState(DeliveryTrackedState):
    sales_facts: dict[str, Any] = Field(default_factory=dict)
    inherited_slots: dict[str, Any] = Field(default_factory=dict)
    stage: str = 'inactive'
    control: str = 'continue'
    asked: list[str] = Field(default_factory=list)
    pending_action: dict[str, Any] | None = None
    pending_question: dict[str, Any] | None = None
    deliveries: dict[str, Any] = Field(default_factory=dict)
    introduced_key: str | None = None
    product_overview_delivered: bool = False
    intent_text: str | None = None
    purchase_state: dict[str, Any] | None = None


def medication_facts_key(facts):
    return repr((facts.get('medication_name', {}).get('value'),
                 facts.get('medication_name', {}).get('status'),
                 facts.get('medication_orthopedic', {}).get('status')))


def medication_key(state):
    return medication_facts_key(state.sales_facts)


def validate_purchase_package(state):
    from repurchase_sop import CATALOG
    if state.package is not None and state.package not in CATALOG:
        raise ValueError('Medication purchase package violates catalog')
    package_id = state.package['id'] if state.package else None
    if any(value is not None and value != package_id for value in
           (state.offered_package, state.quoted_package, state.accepted_package, state.link_package)):
        raise ValueError('Medication purchase milestone violates package binding')


def medication_question(state):
    values = [state.inherited_slots.get('medication', {}).get('value') or '',
              state.sales_facts.get('other_medication', {}).get('value') or '']
    return ASK_PLASTER_TEXT if any('膏药' in value or '药膏' in value or '腰痛贴' in value for value in values) else ASK_TEXT


def product_question(current):
    """Use current requests only; old introductions never imply a fresh request."""
    if any(yes(current, field) for field in ('request_link', 'package_choice', 'price_inquiry', 'package_duration_inquiry', 'price_objection')):
        return None
    return next((field for field in PRODUCT_QUESTION_FIELDS if yes(current, field)), None)


def product_answer(state, field):
    delivered = state.product_overview_delivered or state.introduced_key is not None
    if field in SPECIFIC_EFFICACY_FIELDS:
        return efficacy_reply(efficacy_stage({field: dict(status='answered')}))
    if field == 'suitability_inquiry':
        if delivered:
            return SCOPE_TEXT
        introduction = ORTHOPEDIC_TEXT if yes(state.sales_facts, 'medication_orthopedic') else PRODUCT_BRIEF_TEXT
        return introduction + SCOPE_TEXT
    if field == 'recommendation_intent':
        if delivered:
            return '有哈，给您推荐的就是刚才介绍的恒古骨伤愈合剂。'
        return '有哈，给您推荐恒古骨伤愈合剂，这' + PRODUCT_INTRODUCTION_TEXT.removeprefix('咱们的恒古骨伤愈合剂，')
    if field == 'efficacy_inquiry':
        answer = '具体使用后的效果和恢复时间存在差异，不能承诺一定治好。'
        return answer + ('这款药的主要作用包括活血益气、补肝肾、接骨续筋、消肿止痛，促进骨折愈合。' if delivered else
                         PRODUCT_INTRODUCTION_TEXT)
    return PRODUCT_BRIEF_TEXT if delivered else PRODUCT_INTRODUCTION_TEXT


def purchase_requested(projection, analysis):
    current = {u['field']: u for u in (analysis or {}).get('updates', [])
               if u.get('source', 'current') == 'current'}
    return (not projection.get('owns_purchase_flow')
            and eligible(projection) and projection.get('product_introduced') is True
            and not yes(projection.get('sales_facts', {}), 'defer_purchase')
            and yes(current, 'package_choice') and yes(current, 'request_link')
            and package_from(current['package_choice']['value']) is not None)


class MedicationStep(SOPStepBase):
    state_type = MedicationState

    def __init__(self, payload):
        super().__init__('other_medication_consultation', 'Ask current medication and deliver the corresponding product introduction.')
        self.payload = payload

    def apply_purchase(self, state):
        # Import at execution time: first_use_sop also consumes this module's
        # medication identity. Reuse its reducer inside this native SOP step.
        from first_use_sop import FirstUseState, FirstUseStep
        purchase = (FirstUseState.model_validate(state.purchase_state) if state.purchase_state
                    else FirstUseState(product_introduced=(state.product_overview_delivered
                                                          or state.introduced_key is not None)))
        purchase.sales_facts = copy.deepcopy(state.sales_facts)
        purchase.inherited_slots = copy.deepcopy(state.inherited_slots)
        purchase.control = state.control
        validate_purchase_package(purchase)
        pending = copy.deepcopy(purchase.pending_action)
        command = {**self.payload}
        command.pop('inherited_projection', None)
        step = FirstUseStep(command)
        step.apply(purchase)
        choice = state.sales_facts.get('package_choice', {})
        if (self.payload['action'] == 'advance' and choice.get('status') == 'answered'
                and package_from(choice['value']) is None and not purchase.after_sales_started
                and purchase.stage not in ('pause', 'stop', 'handoff', 'safety', 'deferred', 'inactive',
                                           'answer_gift_introduction', 'answer_usage_guide')):
            purchase.package = None
            purchase.offered_package = purchase.quoted_package = purchase.accepted_package = purchase.link_package = None
            purchase.stage = 'clarify_package'
            purchase.pending_action = purchase.pending_question = None
            step.pending(purchase, 'package_choice')
        state.purchase_state = purchase.model_dump(mode='json')
        state.stage = purchase.stage
        state.sales_facts = copy.deepcopy(purchase.sales_facts)
        state.pending_action = copy.deepcopy(purchase.pending_action)
        if state.pending_action:
            state.pending_action['purchase_action'] = True
        state.pending_question = copy.deepcopy(purchase.pending_question)

    def apply(self, state):
        p = self.payload
        request = p['binding']['request_id']
        if p['action'] == 'delivered':
            record_delivery(state, p)
            return
        if p['action'] != 'advance':
            return
        seed = p.get('inherited_projection')
        if seed and not state.sales_facts:
            state.sales_facts = copy.deepcopy(seed.get('sales_facts', {}))
            state.inherited_slots = copy.deepcopy(seed.get('slots', {}))
        updates = (p.get('analysis') or {}).get('updates', [])
        # A changed medicine invalidates the previous classification unless reclassified this turn.
        current = {u['field']: u for u in updates if u.get('source', 'current') == 'current'}
        new_name = current.get('medication_name')
        if new_name and new_name.get('value') != state.sales_facts.get('medication_name', {}).get('value'):
            state.sales_facts.pop('medication_orthopedic', None)
        for update in updates:
            if seed and update['field'] in FIELDS + OPTIONAL:
                # The source SOP has already applied this turn to its slots.
                continue
            destination = state.inherited_slots if update['field'] in FIELDS + OPTIONAL else state.sales_facts
            if update['field'] not in destination or update.get('source', 'current') == 'current':
                destination[update['field']] = {**update, 'request_id': request, 'through_seq': p['binding'].get('through_seq')}
        control = (p.get('analysis') or {}).get('control', 'continue')
        if control == 'handoff':
            state.control = 'handoff'
        elif control == 'resume':
            state.control = 'continue'
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
        state.pending_action = state.pending_question = None
        state.intent_text = None
        target = None
        facts = state.sales_facts
        question = product_question(current)
        if state.control in ('pause', 'stop', 'handoff'):
            state.stage = state.control
        elif yes(facts, 'safety_issue'):
            state.stage = 'safety'
        elif any(yes(current, field) for field in ('order_reported', 'receipt_reported', 'usage_guide_inquiry')):
            self.apply_purchase(state)
            return
        elif efficacy_stage(current, include_generic=False) and state.purchase_state is not None:
            self.apply_purchase(state)
            return
        elif yes(current, 'gift_inquiry'):
            purchase_evidence = any(yes(current, field) for field in (
                'package_choice', 'package_acceptance', 'quote_confirmation', 'request_link'))
            after_sales_evidence = any(yes(current, field) for field in (
                'order_reported', 'shipping_inquiry', 'shipping_ack', 'receipt_reported',
                'usage_started', 'usage_start_time'))
            if (state.purchase_state is not None or after_sales_evidence
                    or (state.introduced_key == medication_key(state) and purchase_evidence)):
                self.apply_purchase(state)
                return
            state.stage = 'answer_gift_introduction'
            state.intent_text = FIRST_PURCHASE_GIFT_INTRODUCTION
            state.pending_action = dict(stage=state.stage, request_id=request,
                                        medication_key=medication_key(state),
                                        introduces_product=False, medication_identified=False)
            return
        elif not eligible(dict(sales_facts=facts, control=state.control)):
            state.stage = 'inactive'
        elif question and question != 'suitability_inquiry':
            state.stage = efficacy_stage(current, include_generic=False) or 'answer_' + question
            state.intent_text = product_answer(state, question)
        elif (state.purchase_state is not None
              and (state.introduced_key == medication_key(state)
                   or state.purchase_state.get('after_sales_started'))):
            self.apply_purchase(state)
            return
        elif (state.introduced_key == medication_key(state)
              and any(yes(current, field) for field in PURCHASE_FIELDS)
              and not (yes(current, 'package_choice') and yes(current, 'request_link')
                       and package_from(current['package_choice']['value']) is not None)):
            self.apply_purchase(state)
            return
        elif question:
            state.stage = 'answer_' + question
            state.intent_text = product_answer(state, question)
        elif facts.get('medication_name', {}).get('status') in ('unknown', 'declined', 'refused'):
            state.stage = 'wait_medication'
        elif not yes(facts, 'medication_name'):
            if 'medication_name' in state.asked:
                state.stage = 'wait_medication'
            else:
                state.stage, target = 'ask_medication', 'medication_name'
        elif facts.get('medication_orthopedic', {}).get('status') in ('unknown', 'refused'):
            state.stage = 'assess_medication'
        elif facts.get('medication_orthopedic', {}).get('status') not in ('answered', 'declined'):
            state.stage, target = 'clarify_use', 'medication_orthopedic'
        elif state.introduced_key == medication_key(state):
            state.stage = 'wait_customer'
        else:
            state.stage = 'introduce_orthopedic' if yes(facts, 'medication_orthopedic') else 'introduce_unrelated'
        if state.stage not in ('pause', 'stop', 'handoff', 'inactive', 'safety', 'wait_customer', 'wait_medication', 'assess_medication'):
            prior_introduction = state.product_overview_delivered or state.introduced_key is not None
            introduces = (state.stage in ('introduce_orthopedic', 'introduce_unrelated')
                          or (bool(question) and question not in SPECIFIC_EFFICACY_FIELDS
                              and (not prior_introduction or question != 'suitability_inquiry')))
            state.pending_action = dict(stage=state.stage, request_id=request, medication_key=medication_key(state),
                                        introduces_product=introduces,
                                        medication_identified=(yes(facts, 'medication_name') and
                                                               facts.get('medication_orthopedic', {}).get('status') in ('answered', 'declined')))
        if target:
            state.pending_question = dict(target=target, request_id=request)

    async def reply_stream(self, inputs, state):
        self.apply(state)
        state.phase = SOPPhase.AWAITING
        if False:
            yield None


def project(run):
    state = run.steps[0]
    texts = {'ask_medication': medication_question(state), 'clarify_use': '您现在用的这个药，主要是治疗什么问题的呢？',
             'introduce_orthopedic': ORTHOPEDIC_TEXT + '\n\n' + SCOPE_TEXT,
             'introduce_unrelated': UNRELATED_TEXT + '\n\n' + SCOPE_TEXT,
             'assess_medication': SCOPE_TEXT,
             'wait_customer': '好的，您有想了解的可以接着说。',
             'wait_medication': ('好的，药名您方便时再告诉我就行。' if state.sales_facts.get('medication_name', {}).get('status') in ('declined', 'refused')
                                 else '了解，具体药名您想起来或方便查看时，再告诉我就行。'),
             **CONTROL_TEXTS,
             'safety': '您提到用药后不舒服，建议先请医生或药师评估当前情况。', 'inactive': '好的，已了解您的情况。'}
    result = dict(phase=run.phase.value, outcome=state.stage, stage=state.stage, control=state.control,
                sales_facts=state.sales_facts, slots=state.inherited_slots, asked=state.asked,
                pending_action=state.pending_action, pending_question=state.pending_question,
                question_target=state.pending_question['target'] if state.pending_question else None,
                response_text=state.intent_text or texts.get(state.stage),
                flow_version=FLOW_VERSION, owns_purchase_flow=state.purchase_state is not None,
                answering_product_question=state.stage.startswith('answer_') or state.stage == 'price_answer',
                product_overview_delivered=state.product_overview_delivered or state.introduced_key is not None,
                product_introduced=state.introduced_key is not None and state.introduced_key == medication_key(state))
    if state.purchase_state is not None:
        from first_use_sop import FirstUseState
        from repurchase_sop import project as purchase_project
        purchase = FirstUseState.model_validate(state.purchase_state)
        validate_purchase_package(purchase)
        from types import SimpleNamespace
        inherited = purchase_project(SimpleNamespace(steps=[purchase], phase=run.phase))
        for name in ('package', 'offered_package', 'quoted_package', 'accepted_package', 'link_package',
                     'answer_package', 'answer_topics', 'purchase_package', 'resume_stage', 'general_entry_delivered',
                     'price_objection_step', 'price_objection_delivered_step',
                     'after_sales_started', 'shipping_answered', 'receipt_reminder_sent',
                     'usage_guide_text', 'usage_guide_status', 'receipt_reported', 'usage_start_time'):
            result[name] = inherited[name]
        result['order_status'] = 'reported' if yes(state.sales_facts, 'order_reported') else 'unknown'
        result['payment_status'] = 'unknown'
        if state.stage == purchase.stage:
            result['response_text'] = purchase_response(purchase)
    return result


def purchase_response(state):
    from first_use_sop import ENTRY, response as first_response
    p = state.package
    if state.stage == 'explain_product':
        subject = '套餐' if p['courses'] else '购买方案'
        return (FORMULA_TEXT
                + f"\n\n购买方案可以先了解{package_quantity_text(p)}，您想了解这个{subject}吗？")
    if state.stage == 'quote_package':
        from repurchase_sop import catalog_answer_text
        prefix = catalog_answer_text(state.answer_package, state.answer_topics)
        quote = (f"{p['courses']}个疗程是{p['days']}天，共{p['bottles']}瓶，优惠套餐价{p['total']}元，省{p['saving']}元。您确认选这个套餐吗？"
                 if p['courses'] else bottle_quote_text(p))
        return (prefix + '\n' if prefix else '') + quote
    if state.stage == 'send_entry':
        from repurchase_sop import catalog_answer_text
        prefix = catalog_answer_text(state.answer_package, state.answer_topics)
        if not p['courses']:
            return (prefix + '\n' if prefix else '') + bottle_entry_text(p)
        return (prefix + '\n' if prefix else '') + (f"好的，您点这个链接进入下单：\n{ENTRY}\n点击预约开方，选择{package_label(p)}，"
                f"核对{p['bottles']}瓶、{p['total']}元，再填写信息和收货地址，提交订单。不清楚的随时跟我说。")
    return first_response(state)


def actual_question(run, target):
    state = run.steps[0]
    expected = state.pending_question['target'] if state.pending_question else None
    if target is not None and target != expected:
        raise ValueError('Medication question target mismatch')
    if target is None:
        state.pending_question = None
        if state.purchase_state is not None:
            state.purchase_state['pending_question'] = None


def validate_reply(text, projection):
    if text != projection['response_text']:
        raise ValueError('Medication reply must match configured text')


def body_requests_response(projection):
    if projection.get('stage') in ('ask_medication', 'clarify_use'):
        return True
    if projection.get('owns_purchase_flow'):
        from first_use_sop import body_requests_response as purchase_body_requests_response
        return purchase_body_requests_response(projection)
    return False


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [MedicationStep(p)]), project,
             lambda *args: None, actual_question, fields=FIELDS + OPTIONAL + SALES_FIELDS,
             optional_fields=(), analysis_prompt=SIGNALS, reply_prompt=REPLY_PROMPT,
             body_requests_response=body_requests_response))

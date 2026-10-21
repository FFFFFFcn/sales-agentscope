"""Post-intake purchase consultation with receipt-bound introductions and quotes."""
import copy
from agentscope.sop import SOP, SOPStepRunState
from intake_sop import SOPDefinition, SALES_FIELDS, FIELDS, OPTIONAL, register_sop
from first_use_sop import (FirstUseState, FirstUseStep, project as first_project,
                           response as first_response, CATALOG_DATA, ENTRY, FIRST_SIGNALS)
from repurchase_sop import affirmative, ANALYSIS_PROMPT, actual_question

SOP_ID = 'first_consultation_purchase'
ENTRY_FIELDS = ('recommendation_intent', 'product_ack', 'suitability_inquiry', 'price_inquiry',
                'price_objection', 'package_choice', 'package_acceptance', 'quote_confirmation', 'request_link')
SIGNALS = '''price_inquiry=客户询问价格；price_objection=客户明确认为贵或预算不够。“这个贵吗”是询价；“还是很贵啊”是价格异议，不要把二者混为一项。
完整报价或赠品说明已实际发送后，“试试看吧/好/可以”表示接受最近的已报价套餐，提取quote_confirmation；尚未发送完整报价时不能当作报价确认。
不能把嫌贵当作拒绝购买或接受报价；只有明确暂不买时才提取defer_purchase。客户改变套餐时记录package_choice，不把顾问推荐当作客户选择。
medication记录当前治疗方式，理疗和贴膏等均可。已提供的症状、持续时间、治疗和本品使用经历不重复询问。
''' + FIRST_SIGNALS
REPLY_PROMPT = '''你是接待顾问，提交{text,asked_target}。严格使用projection.response_text全文，不增删、不重复产品介绍或报价。
asked_target必须等于projection.question_target，目标为空时才填null。不暴露内部字段，不虚构优惠申请，不追加疗效、适用性或合用结论。'''
CATALOG_DATA = copy.deepcopy(CATALOG_DATA)
CATALOG_DATA.update(default_package='bottles_12', objection_gift='1盒田七镇痛膏',
                    objection_gift_source='owner_confirmed_2026_10_16')


def eligible(projection, analysis, source_id):
    facts = projection.get('sales_facts', {})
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
    return any(u['field'] in ENTRY_FIELDS and u['status'] == 'answered' and u.get('source', 'current') == 'current'
               for u in (analysis or {}).get('updates', []))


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
            pending = copy.deepcopy(state.pending_action)
            already_delivered = p['binding']['request_id'] in state.deliveries
            super().apply(state)
            if pending and not already_delivered:
                if pending['stage'] == 'price_objection':
                    state.gift_package = pending['package_id']
                elif pending['stage'] == 'ask_treatment':
                    state.treatment_asked = True
            return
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
        if (state.control in ('pause', 'stop', 'handoff') or state.after_sales_started
                or state.stage in ('safety', 'deferred', 'clarify_package')):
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
        if affirmative(current, 'price_objection') and 'package_choice' not in current:
            state.stage = ('discuss_budget' if state.gift_package == package_id else 'price_objection') if state.quoted_package == package_id else 'quote_package'
        elif affirmative(current, 'suitability_inquiry'):
            state.stage = 'explain_product'
        elif state.quoted_package == package_id:
            state.stage = 'wait_price_objection' if state.gift_package == package_id else 'wait_quote_confirmation'
        elif (state.stage == 'quote_package' or state.product_introduced
              or affirmative(state.sales_facts, 'price_inquiry')
              or affirmative(state.sales_facts, 'price_objection')):
            state.stage = 'quote_package'
        elif (not state.treatment_asked and 'medication' not in state.inherited_slots
              and not any(affirmative(current, f) for f in ('price_inquiry', 'price_objection', 'request_link'))):
            state.stage = 'ask_treatment'
        target = {'ask_treatment': 'medication', 'introduce_product': 'product_ack',
                  'explain_product': None, 'quote_package': 'quote_confirmation',
                  'price_objection': 'quote_confirmation', 'discuss_budget': 'package_choice'}.get(state.stage)
        if state.stage not in ('wait_price_objection', 'wait_quote_confirmation', 'inactive'):
            self.pending(state, target)


def response(state):
    p = state.package
    if state.stage == 'explain_product':
        return '具体是否适合您，需要结合诊断和当前用药由开方医生判断。您可以在预约开方时说明这些情况。'
    if state.stage == 'ask_treatment':
        return '您现在在做什么治疗，或者在用什么药呢？'
    if state.stage == 'quote_package':
        label = f"{p['courses']}个疗程，" if p['courses'] else ''
        return f"您可以先了解这个套餐：{label}共{p['bottles']}瓶，{p['days']}天，套餐价{p['total']}元，省{p['saving']}元。具体服用方案按处方执行。您看这个套餐可以吗？"
    if state.stage == 'price_objection':
        if p['gift_boxes']:
            return f"明白，您觉得价格有些高。这个套餐可以赠送{p['gift_boxes']}盒田七镇痛膏，是外用的。您愿意选这个套餐试试看吗？"
        return '明白，您觉得价格有些高。您想了解更少瓶数的购买方案吗？'
    if state.stage == 'discuss_budget':
        return '如果这个套餐超出预算，也可以了解更少瓶数的购买方案。您想先了解几瓶或几个疗程？'
    if state.stage == 'wait_price_objection':
        return '您可以先考虑一下，有想了解的再跟我说。'
    if state.stage == 'send_entry':
        label = f"{p['courses']}个疗程套餐" if p['courses'] else f"{p['bottles']}瓶装"
        return f"好的，您点这个链接进入下单：\n{ENTRY}\n点击预约开方，选择{label}，填写信息和收货地址，提交订单。有不清楚的地方随时跟我说。"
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


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [PurchaseStep(p)]), project,
             lambda *args: None, actual_question, fields=FIELDS + OPTIONAL + SALES_FIELDS, optional_fields=(),
             analysis_prompt=ANALYSIS_PROMPT + '\n' + SIGNALS, reply_prompt=REPLY_PROMPT))

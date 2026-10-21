"""Evidence-backed preventive-care consultation; no automatic medication recommendation."""
import copy
from agentscope.sop import SOP, SOPPhase
from intake_sop import SOPDefinition, register_sop, FIELDS, OPTIONAL, SALES_FIELDS
from internet_hospital_sop import ReferralState, ReferralStep, actual_question, settled
from first_use_sop import ENTRY
from repurchase_sop import CATALOG, package_from

SOP_ID = 'preventive_care_consultation'
SIGNALS = '''preventive_care_intent仅客户本人明确表示单纯想预防保健、日常保养或增强体质时answered；不能从没有症状、没有疾病、没用过药推断保健意图。假设、转述他人、明确否认保健时declined或不输出。客户仅回答“是的/对/好”，只有最近实际已发送问题为preventive_care_intent时才表示确认该意图，其他问题的好不能确认。
客户本人明确当前没有任何不舒服时，必须同时输出symptoms=answered和current_discomfort=declined，保留否定原话；仅说没有疾病、未确诊或没用药不能推出无症状。单独“没有”只有最近实际问题询问哪里不舒服或当前症状时才按无症状解释。新增疼痛等症状时同步symptoms=answered、current_discomfort=answered；后来补充诊断时保留完整限定原话，不沿用保健适用结论。
preventive_care_intent与current_discomfort的value/evidence必须来自客户原话，不能来自顾问问句。问价只提取price_inquiry及明确套餐数量，不等于同意服药或购买；只说“好”不等于request_link。客户明确想继续预约开方、要入口时提取request_link=answered；暂不考虑提取defer_purchase=answered。product_ack仅产品介绍实际发送后的确认。
'''
REPLY_PROMPT = '''你是接待顾问，提交{text,asked_target}。用projection.response_text全文回复，不增删改写；asked_target必须等于projection.question_target。不得根据无症状保健需求断言适用、补虚、淤堵或推荐服药疗程。价格仅商品信息，医生评估与开方结果决定能否购药。不得声称已预约、已开方、已下单、已付款。'''
INTRO = ('了解了，您目前没有不舒服，主要想做日常预防保健。恒古骨伤愈合剂是骨伤科口服处方药，'
         '主要用于骨折、股骨头坏死、骨关节病、腰椎间盘突出症等。单纯想保健，不能据此判断需要用这个药。您先了解一下这个区别，可以吗？')
ASSESS = ('这个药由三七、红花、人参、黄芪、杜仲、鳖甲等九味药材配伍，功能包括活血益气、补肝肾、接骨续筋、消肿止痛，促进骨折愈合。'
          '这些功能不代表无症状时服用可以预防疾病或增强体质。如果考虑用药，需要先由医生结合您的情况判断是否有用药需要。')


def grounded(fact, status):
    return (fact.get('status') == status and bool(fact.get('value')) and bool(fact.get('evidence'))
            and fact['value'] in fact['evidence'])


def no_discomfort(projection):
    facts, slots = projection.get('sales_facts', {}), projection.get('slots', {})
    return (grounded(facts.get('current_discomfort', {}), 'declined')
            and grounded(slots.get('symptoms', {}), 'answered')
            and facts['current_discomfort']['evidence'] == slots['symptoms']['evidence'])


def eligible(projection):
    return (projection.get('control') not in ('pause', 'stop', 'handoff')
            and no_discomfort(projection)
            and grounded(projection.get('sales_facts', {}).get('preventive_care_intent', {}), 'answered')
            and not grounded(projection.get('sales_facts', {}).get('safety_issue', {}), 'answered'))


def reassessment_requested(projection, analysis):
    return (projection.get('stage') == 'reassess'
            and projection.get('control') not in ('pause', 'stop', 'handoff')
            and any(u.get('source', 'current') == 'current'
                    and u['field'] in ('symptoms', 'diagnosis', 'current_discomfort', 'preventive_care_intent')
                    and u.get('evidence') for u in (analysis or {}).get('updates', [])))


class PreventiveState(ReferralState):
    stage: str = 'introduce_product'
    progress: str = 'introduce_product'
    package: dict | None = None


class PreventiveStep(ReferralStep):
    state_type = PreventiveState

    def __init__(self, payload):
        super().__init__(payload)
        self.name = 'preventive_care_consultation'

    def apply(self, state):
        p = self.payload
        if p['action'] == 'delivered':
            super().apply(state)
            return
        if p['action'] != 'advance':
            return
        seed = p.get('inherited_projection')
        if seed and not state.sales_facts:
            state.sales_facts = copy.deepcopy(seed.get('sales_facts', {}))
            state.inherited_slots = copy.deepcopy(seed.get('slots', {}))
        analysis = p.get('analysis') or {}
        current = {u['field']: u for u in analysis.get('updates', []) if u.get('source', 'current') == 'current'}
        if 'diagnosis' in current:
            for key in ('diagnosis_unknown', 'disease_referral'):
                if key not in current:
                    state.sales_facts.pop(key, None)
        for update in ([] if seed else analysis.get('updates', [])):
            dest = state.inherited_slots if update['field'] in FIELDS + OPTIONAL else state.sales_facts
            if update['field'] not in dest or update.get('source', 'current') == 'current':
                entry = {**update, 'request_id': p['binding']['request_id'],
                         'through_seq': p['binding'].get('through_seq')}
                if dest is state.inherited_slots:
                    entry.pop('field', None)
                    old = dest.get(update['field'], {})
                    history = copy.deepcopy(old.get('history', []))
                    if old.get('status') not in (None, 'missing'):
                        prior = {k: v for k, v in old.items() if k != 'history'}
                        if prior != entry:
                            history.append(prior)
                    entry['history'] = history
                dest[update['field']] = entry
        control = analysis.get('control', 'continue')
        if control == 'resume':
            state.control = 'continue'
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
        state.pending_action = state.pending_question = None
        if state.control in ('pause', 'stop', 'handoff'):
            state.stage = state.control
            return
        yes = lambda key: current.get(key, {}).get('status') == 'answered'
        if not seed and (yes('current_discomfort') or 'diagnosis' in current
                         or current.get('preventive_care_intent', {}).get('status') == 'declined'
                         or ('symptoms' in current and not no_discomfort(dict(slots=state.inherited_slots, sales_facts=state.sales_facts)))):
            if 'preventive_care_intent' not in current:
                state.sales_facts.pop('preventive_care_intent', None)
            if 'symptoms' in current and 'current_discomfort' not in current:
                state.sales_facts.pop('current_discomfort', None)
            state.stage = 'reassess'
            return
        if state.sales_facts.get('safety_issue', {}).get('status') == 'answered':
            state.stage = 'safety'
            return
        if yes('request_link') or yes('recommendation_intent'):
            state.sales_facts.pop('defer_purchase', None)
        if state.sales_facts.get('defer_purchase', {}).get('status') == 'answered':
            state.stage = 'deferred'
            return
        choice = current.get('package_choice')
        if choice and choice['status'] == 'answered':
            package = package_from(choice['value'])
            if package is None:
                state.stage = 'clarify_package'
                state.pending_question = dict(target='package_choice', request_id=p['binding']['request_id'])
            else:
                state.package = package
        if state.package is None:
            state.package = copy.deepcopy(next(p for p in CATALOG if p['bottles'] == 6))
        if state.pending_question:
            pass
        elif yes('request_link'):
            state.stage = 'send_entry'
        elif yes('price_inquiry') or (choice and choice['status'] == 'answered'):
            state.stage = 'quote_package'
        elif 'send_entry' in state.delivered_stages:
            state.stage = 'wait_assessment'
        elif 'introduce_product' not in state.delivered_stages:
            state.stage = 'introduce_product'
            state.pending_question = dict(target='product_ack', request_id=p['binding']['request_id'])
        else:
            state.stage = 'explain_suitability'
        state.pending_action = dict(stage=state.stage, request_id=p['binding']['request_id'])

    async def reply_stream(self, inputs, state):
        self.apply(state)
        state.phase = SOPPhase.AWAITING
        if False:
            yield None


def project(run):
    state = run.steps[0]
    p = state.package
    quote = (f"{p['courses']}个疗程套餐共{p['bottles']}瓶，商品表周期为{p['days']}天，套餐价{p['total']}元，省{p['saving']}元。"
             '这是商品价格信息，具体是否需要用药、如何服用，需要由开方医生判断。') if p else ''
    texts = dict(introduce_product=INTRO, explain_suitability=ASSESS, quote_package=quote,
                 send_entry=('您可以先通过这个入口预约开方：\n' + ENTRY + '\n如实填写您的情况，由医生判断是否有用药需要。'
                             '只有医生评估适用并开具处方后，再核对套餐、填写收货地址并提交订单。'),
                 wait_assessment='您先按入口完成问诊，是否需要用药以医生评估和处方为准。',
                 clarify_package='您想了解几瓶或几个疗程套餐的价格？',
                 deferred='好的，您有需要了解的内容再跟我说。', pause='好的，先暂停。', stop='好的，收到。',
                 handoff='收到，您希望由人工继续沟通。',
                 safety='您提到的用药安全问题，需要先联系医生或药师评估，暂不推进购买。',
                 reassess='了解了，先按您补充的情况重新了解。')
    return dict(phase=run.phase.value, outcome=state.stage, stage=state.stage, control=state.control,
                sales_facts=state.sales_facts, slots=state.inherited_slots, asked=state.asked,
                pending_action=state.pending_action, pending_question=state.pending_question,
                question_target=state.pending_question['target'] if state.pending_question else None,
                response_text=texts[state.stage], package=p, order_status='unknown', payment_status='unknown',
                prescription_status='unknown', suitability='requires_doctor_assessment')


def validate_reply(text, projection):
    if text != projection['response_text']:
        raise ValueError('Preventive-care reply must match grounded response')


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [PreventiveStep(p)]), project,
             settled, actual_question, fields=FIELDS + OPTIONAL + SALES_FIELDS,
             optional_fields=(), analysis_prompt=SIGNALS, reply_prompt=REPLY_PROMPT))

"""Conversation-only hospital referral after an explicitly unrelated diagnosis."""
from delivery_observations import DeliveryTrackedState, record_delivery

import copy
from typing import Any
from pydantic import Field
from agentscope.sop import SOP, SOPPhase, SOPStepBase, SOPStepRunState
from intake_sop import SOPDefinition, register_sop, FIELDS, OPTIONAL, SALES_FIELDS, CONTROL_TEXTS
from negative_feedback_sop import DOCTOR_INTRODUCTION_MESSAGE, DOCTOR_INTRODUCTION_IMAGE, CONSULTATION_ENTRY
from consultation_archive import archive_missing, archive_details_complete, archive_request, merge_archive_update

SOP_ID = 'internet_hospital_referral'
SIGNALS = '''disease_referral为本次疾病分流信号：客户明确本次要咨询的疾病不属于骨关节炎、腰突（腰椎间盘突出）、骨折、类风湿这类问题时answered；属于这些问题时declined；疾病不明、只有疼痛等症状、疑似/假设、替别人问、同时有上述问题与其他疾病且主要咨询对象不清楚时unknown。不能因未命中四个名称就判answered。必须同时输出diagnosis，保留客户原文与归属、否定、疑似限定；diagnosis与disease_referral两个字段的value/evidence必须引用同一段完整连续原话，不能分别选择不同分句或跨不同消息。纠正diagnosis时同步更新此信号。
所有字段明确拒绝回答该问题时用refused，不把拒答当事实否定或业务决定。当前互联网医院分流按对话推进。consultation_intent为同意预约answered、明确拒绝或暂缓预约declined；不愿回答是否预约为refused，问费用不能算同意。“好的”仅按最近已发送问题解释，不能同时当作同意预约、看完医生介绍和资料填完。
referral_intro_ack仅客户在收到医生介绍后表示了解/好的/继续时answered。询问问诊入口怎么用不算已了解医生介绍，按consultation_entry_request提取本轮入口需求。
archive_complete仅客户表示“填完了/资料发好了/已填完回复/都发了”等全部提供完成时answered；仅说一张照片发了或单个资料不算全部完成。必须逐项提取客户提供的archive_age年龄、archive_gender性别、archive_phone手机号、archive_symptoms想调理的症状、archive_allergies过敏史；明确无过敏是answered。客户分多条发送时，结合当前消息、未答消息及历史客户原话补齐尚未记录的建档资料，当前更正优先。资料齐全由SOP根据已收五项自动判断，无需客户额外说“填完了”，不为推进而虚构archive_complete。保留客户明确完成资料的原有对话路径，不核验实际表单、照片或预约结果。'''
REPLY_PROMPT = '''你是接待顾问，只输出客户可见的纯文本正文，不输出JSON或内部字段。结合本轮诉求、接待建议和当前节点自然组织回应，保留既定业务目标和条件；reply_guidance.fixed_body标记的用户原文完整保留，其余projection.response_text仅供参考。collect_archive只索取尚缺项，不自行补回已提供的资料或要求客户重复填写。send_doctor_intro只输出当前短引导原句，不追加其他文字；医生介绍图片由前端追加，不输出医生长文字、历史长简介或图片Markdown。该SOP以对话推进，五项资料齐全或客户表示资料填完后，按当前投影使用用户配置的建档、已预约话术与完整问诊入口，不改变这些节点的业务条件。'''
OFFER = '您这次想调理的问题不太适合推荐这个骨伤愈合剂，建议先通过互联网医院跟医生一对一问诊，由医生评估怎么治疗、是否需要用药。需要我帮您转医助预约吗？'
GENERAL_ASSESSMENT_OFFER = '结合您刚才说的情况，建议先让医生评估具体怎么调理、是否需要用药。我这边帮您对接医助问诊，可以吗？'
INTRO = DOCTOR_INTRODUCTION_MESSAGE
ENTRY_HELP = '您可以点下面的入口进入问诊页面，按页面提示填写资料。\n' + CONSULTATION_ENTRY
ARCHIVE = ('您先发一下您的基本信息给我哈，我需要先帮您建档才能约。已经提供的信息不用重复发。\n'
           '1.年龄：\n2.性别：\n3.手机号：\n4.想调理的症状：\n5.过敏史（没有填写无）：\n\n【请完整提供上述信息哦~】')
BOOKED = ('好的，稍等，我先建档约医生，约好给您回复哈。\n\n'
          '已经帮您约好了，点这个链接进来哈\n' + CONSULTATION_ENTRY)


def eligible(projection):
    fact = projection.get('sales_facts', {}).get('disease_referral', {})
    diagnosis = projection.get('slots', {}).get('diagnosis', {})
    return (projection.get('control') not in ('pause', 'stop', 'handoff')
            and fact.get('status') == diagnosis.get('status') == 'answered'
            and bool(fact.get('evidence')) and bool(fact.get('value'))
            and fact['value'] in fact['evidence']
            and fact['evidence'] in diagnosis.get('evidence', ''))


class ReferralState(DeliveryTrackedState):
    sales_facts: dict[str, Any] = Field(default_factory=dict)
    inherited_slots: dict[str, Any] = Field(default_factory=dict)
    stage: str = 'offer_referral'
    progress: str = 'offer_referral'
    offer_context: str | None = None
    booking_basis: str | None = None
    control: str = 'continue'
    asked: list[str] = Field(default_factory=list)
    pending_action: dict[str, Any] | None = None
    pending_question: dict[str, Any] | None = None
    deliveries: dict[str, Any] = Field(default_factory=dict)
    delivered_stages: list[str] = Field(default_factory=list)


class ReferralStep(SOPStepBase):
    state_type = ReferralState

    def __init__(self, payload):
        super().__init__('hospital_referral', 'Offer consultation, introduce doctor, collect archive details and send the booking dialogue.')
        self.payload = payload

    def apply(self, state):
        p = self.payload
        request = p['binding']['request_id']
        if p['action'] == 'delivered':
            record_delivery(state, p)
            return
        if p['action'] != 'advance':
            return
        if (not p.get('saved')
                and (p.get('model_routing') or {}).get('target_sop_id') == SOP_ID):
            state.offer_context = 'general_assessment'
        if p.get('inherited_projection') and not state.sales_facts:
            state.sales_facts = copy.deepcopy(p['inherited_projection'].get('sales_facts', {}))
            state.inherited_slots = copy.deepcopy(p['inherited_projection'].get('slots', {}))
        analysis = p.get('analysis') or {}
        current = {u['field']: u for u in analysis.get('updates', []) if u.get('source', 'current') == 'current'}
        for update in ([] if p.get('inherited_projection') else analysis.get('updates', [])):
            if merge_archive_update(state, update, p['binding'], p.get('context')):
                continue
            dest = state.inherited_slots if update['field'] in FIELDS + OPTIONAL else state.sales_facts
            if update['field'] not in dest or update.get('source', 'current') == 'current':
                dest[update['field']] = {**update, 'request_id': request, 'through_seq': p['binding'].get('through_seq')}
        control = analysis.get('control', 'continue')
        if control == 'handoff':
            state.control = 'handoff'
        elif control == 'resume':
            state.control = 'continue'
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
        state.pending_action = state.pending_question = None
        if state.control in ('pause', 'stop', 'handoff'):
            state.stage = state.control
            return
        consent = current.get('consultation_intent', {}).get('status')
        if state.progress != 'complete' and consent == 'declined':
            state.progress = 'declined'
        elif state.progress in ('offer_referral', 'declined') and consent == 'answered' and 'offer_referral' in state.delivered_stages:
            state.progress = 'send_doctor_intro'
        elif state.progress == 'send_doctor_intro' and 'send_doctor_intro' in state.delivered_stages and current.get('referral_intro_ack', {}).get('status') == 'answered':
            state.progress = 'collect_archive'
        booking_delivered = ('send_booking' in state.delivered_stages
                             or any(request_id in state.deliveries and BOOKED in body
                                    for request_id, body in state.delivered_texts.items()))
        if (state.progress == 'send_booking' and state.booking_basis == 'details_received'
                and not archive_details_complete(state) and not booking_delivered):
            state.progress = 'collect_archive'
            state.booking_basis = None
        if (state.progress == 'collect_archive'
                and (archive_details_complete(state)
                     or ('collect_archive' in state.delivered_stages
                         and current.get('archive_complete', {}).get('status') == 'answered'))):
            state.progress = 'send_booking'
            state.booking_basis = ('self_reported' if current.get('archive_complete', {}).get('status') == 'answered'
                                   and 'collect_archive' in state.delivered_stages else 'details_received')
        state.stage = state.progress
        targets = {'offer_referral': 'consultation_intent', 'send_doctor_intro': 'referral_intro_ack', 'collect_archive': 'archive_complete'}
        if (state.progress == 'send_doctor_intro' and 'send_doctor_intro' in state.delivered_stages
                and current.get('consultation_entry_request', {}).get('status') == 'answered'):
            # Answer this turn without treating an entry question as an introduction acknowledgement.
            state.stage = 'explain_consultation_entry'
        if state.stage not in ('declined', 'complete'):
            state.pending_action = dict(stage=state.stage, request_id=request)
            if state.progress in targets:
                missing = archive_missing(state)
                if state.progress != 'collect_archive' or missing:
                    target = missing[0] if state.progress == 'collect_archive' and len(missing) == 1 else targets[state.progress]
                    state.pending_question = dict(target=target, request_id=request)

    async def reply_stream(self, inputs, state):
        self.apply(state)
        if state.progress == 'complete':
            self.record(state, True, 'conversation_complete', 'dialogue_policy')
        else:
            state.phase = SOPPhase.AWAITING
        if False:
            yield None


def project(run):
    state = run.steps[0]
    offer = GENERAL_ASSESSMENT_OFFER if state.offer_context == 'general_assessment' else OFFER
    texts = {'offer_referral': offer, 'send_doctor_intro': INTRO, 'collect_archive': archive_request(state, ARCHIVE),
             'explain_consultation_entry': ENTRY_HELP,
             'send_booking': BOOKED, 'complete': '好的，您按入口进入问诊就可以了。',
             'declined': '好的，您需要预约时再跟我说。', **CONTROL_TEXTS}
    return dict(phase=run.phase.value, outcome=state.stage, stage=state.stage, control=state.control,
                sales_facts=state.sales_facts, slots=state.inherited_slots, asked=state.asked,
                pending_action=state.pending_action, pending_question=state.pending_question,
                question_target=state.pending_question['target'] if state.pending_question else None,
                response_text=texts[state.stage], doctor_intro_text=DOCTOR_INTRODUCTION_MESSAGE,
                doctor_intro_image=DOCTOR_INTRODUCTION_IMAGE,
                doctor_intro_status='sent' if 'send_doctor_intro' in state.delivered_stages else 'ready',
                archive_missing=archive_missing(state),
                archive_completion_status=('details_received' if archive_details_complete(state) else
                                           'self_reported' if state.sales_facts.get('archive_complete', {}).get('status') == 'answered' else 'not_reported'),
                completion_basis='conversation_only',
                offer_context=state.offer_context)


def actual_question(run, target):
    state = run.steps[0]
    if target != (state.pending_question['target'] if state.pending_question else None):
        raise ValueError('Referral question target mismatch')


def settled(sop, run, payload):
    if run.steps[0].phase is SOPPhase.COMPLETED:
        sop.steps[0].apply(run.steps[0])


def validate_reply(text, projection):
    if text != projection['response_text']:
        raise ValueError('Referral reply must match configured text')


def body_requests_response(projection):
    # The short introduction already asks the customer to view the image.
    return (projection.get('stage') in ('offer_referral', 'send_doctor_intro')
            or (projection.get('stage') == 'collect_archive' and bool(projection.get('archive_missing'))))


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [ReferralStep(p)]), project,
             settled, actual_question, fields=FIELDS + OPTIONAL + SALES_FIELDS,
             optional_fields=(), analysis_prompt=SIGNALS, reply_prompt=REPLY_PROMPT,
             body_requests_response=body_requests_response))

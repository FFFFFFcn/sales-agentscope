"""Conversation-only hospital referral after an explicitly unrelated diagnosis."""
import copy
from typing import Any
from pydantic import Field
from agentscope.sop import SOP, SOPPhase, SOPStepBase, SOPStepRunState
from intake_sop import SOPDefinition, register_sop, FIELDS, OPTIONAL, SALES_FIELDS
from negative_feedback_sop import DOCTOR_INTRODUCTION, CONSULTATION_ENTRY

SOP_ID = 'internet_hospital_referral'
SIGNALS = '''disease_referral为本次疾病分流信号：客户明确本次要咨询的疾病不属于骨关节炎、腰突（腰椎间盘突出）、骨折、类风湿这类问题时answered；属于这些问题时declined；疾病不明、只有疼痛等症状、疑似/假设、替别人问、同时有上述问题与其他疾病且主要咨询对象不清楚时unknown。不能因未命中四个名称就判answered。必须同时输出diagnosis，保留客户原文与归属、否定、疑似限定；diagnosis与disease_referral两个字段的value/evidence必须引用同一段完整连续原话，不能分别选择不同分句或跨不同消息。纠正diagnosis时同步更新此信号。
当前互联网医院分流按对话推进。consultation_intent为同意预约answered、拒绝或暂缓declined；问费用不能算同意。“好的”仅按最近已发送问题解释，不能同时当作同意预约、看完医生介绍和资料填完。
referral_intro_ack仅客户在收到医生介绍后表示了解/好的/继续时answered。
archive_complete仅客户表示“填完了/资料发好了/已填完回复/都发了”等全部提供完成时answered；不用核验表单、照片和各字段。仅说一张照片发了或单个资料不算全部完成。可提取客户主动提供的archive_age、archive_gender、archive_phone、archive_symptoms、archive_allergies，但不以资料齐全为推进条件。'''
REPLY_PROMPT = '''你是接待顾问，提交{text,asked_target}。严格使用projection.response_text全文和projection.question_target，不增删改写，不额外追问。该SOP以对话推进，客户表示资料填完后直接使用配置的建档、已预约话术与问诊入口，不等待实际建档或预约结果。'''
OFFER = '您这次想调理的问题不太适合推荐这个骨伤愈合剂，建议先通过互联网医院跟医生一对一问诊，由医生评估怎么治疗、是否需要用药。需要我帮您转医助预约吗？'
INTRO = '好的，我先把曹医生的介绍发您，您可以了解一下。\n\n' + DOCTOR_INTRODUCTION
ARCHIVE = ('您先发一下您的基本信息给我哈，我需要先帮您建档才能约。已经提供的信息不用重复发。\n'
           '1.年龄：\n2.性别：\n3.手机号：\n4.想调理的症状：\n5.过敏史（没有填写无）：\n6.发送一下舌苔正反面照片\n\n【请完整提供上述信息哦~】')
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


class ReferralState(SOPStepRunState):
    sales_facts: dict[str, Any] = Field(default_factory=dict)
    inherited_slots: dict[str, Any] = Field(default_factory=dict)
    stage: str = 'offer_referral'
    progress: str = 'offer_referral'
    control: str = 'continue'
    asked: list[str] = Field(default_factory=list)
    pending_action: dict[str, Any] | None = None
    pending_question: dict[str, Any] | None = None
    deliveries: dict[str, Any] = Field(default_factory=dict)
    delivered_stages: list[str] = Field(default_factory=list)


class ReferralStep(SOPStepBase):
    state_type = ReferralState

    def __init__(self, payload):
        super().__init__('hospital_referral', 'Offer consultation, introduce doctor, collect a completion statement and send the booking dialogue.')
        self.payload = payload

    def apply(self, state):
        p = self.payload
        request = p['binding']['request_id']
        if p['action'] == 'delivered':
            if request in state.deliveries:
                return
            pending = state.pending_action
            if (not p.get('delivery_receipt') or request != p.get('saved', {}).get('binding', {}).get('request_id')
                    or (pending and pending['request_id'] != request)):
                raise ValueError('Referral delivery requires matching reply receipt')
            state.deliveries[request] = copy.deepcopy(p['delivery_receipt'])
            if pending:
                stage = pending['stage']
                if stage not in state.delivered_stages:
                    state.delivered_stages.append(stage)
                if stage == 'send_booking':
                    state.stage = state.progress = 'complete'
                if state.pending_question and state.pending_question['target'] not in state.asked:
                    state.asked.append(state.pending_question['target'])
            state.pending_action = state.pending_question = None
            return
        if p['action'] != 'advance':
            return
        if p.get('inherited_projection') and not state.sales_facts:
            state.sales_facts = copy.deepcopy(p['inherited_projection'].get('sales_facts', {}))
            state.inherited_slots = copy.deepcopy(p['inherited_projection'].get('slots', {}))
        analysis = p.get('analysis') or {}
        current = {u['field']: u for u in analysis.get('updates', []) if u.get('source', 'current') == 'current'}
        for update in ([] if p.get('inherited_projection') else analysis.get('updates', [])):
            dest = state.inherited_slots if update['field'] in FIELDS + OPTIONAL else state.sales_facts
            if update['field'] not in dest or update.get('source', 'current') == 'current':
                dest[update['field']] = {**update, 'request_id': request, 'through_seq': p['binding'].get('through_seq')}
        control = analysis.get('control', 'continue')
        if control == 'resume':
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
        elif state.progress == 'collect_archive' and 'collect_archive' in state.delivered_stages and current.get('archive_complete', {}).get('status') == 'answered':
            state.progress = 'send_booking'
        state.stage = state.progress
        targets = {'offer_referral': 'consultation_intent', 'send_doctor_intro': 'referral_intro_ack', 'collect_archive': 'archive_complete'}
        if state.stage not in ('declined', 'complete'):
            state.pending_action = dict(stage=state.stage, request_id=request)
            if state.stage in targets:
                state.pending_question = dict(target=targets[state.stage], request_id=request)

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
    texts = {'offer_referral': OFFER, 'send_doctor_intro': INTRO, 'collect_archive': ARCHIVE,
             'send_booking': BOOKED, 'complete': '好的，您按入口进入问诊就可以了。',
             'declined': '好的，您需要预约时再跟我说。', 'pause': '好的，先暂停。',
             'stop': '好的，收到。', 'handoff': '收到，您希望由人工继续沟通。'}
    return dict(phase=run.phase.value, outcome=state.stage, stage=state.stage, control=state.control,
                sales_facts=state.sales_facts, slots=state.inherited_slots, asked=state.asked,
                pending_action=state.pending_action, pending_question=state.pending_question,
                question_target=state.pending_question['target'] if state.pending_question else None,
                response_text=texts[state.stage], completion_basis='conversation_only')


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


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [ReferralStep(p)]), project,
             settled, actual_question, fields=FIELDS + OPTIONAL + SALES_FIELDS,
             optional_fields=(), analysis_prompt=SIGNALS, reply_prompt=REPLY_PROMPT))

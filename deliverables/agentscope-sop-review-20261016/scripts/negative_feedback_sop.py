"""Native consultation SOP. Delivery, attachments and booking are separate facts."""
import copy
import re
from typing import Any
from pydantic import Field
from agentscope.sop import SOP, SOPPhase, SOPStepBase, SOPStepRunState
from intake_sop import SOPDefinition, register_sop, SALES_FIELDS, FIELDS, OPTIONAL

SOP_ID = 'consultation_negative_feedback'
CONSULTATION_ENTRY = '#小程序://标邦云互联网医院/GrhhHopHRHHYr4q'
CONSULTATION_FIELDS = ('negative_feedback', 'used_when', 'used_duration', 'feedback_detail',
                       'current_discomfort', 'consultation_intent', 'consultation_fee_inquiry',
                       'archive_age', 'archive_gender', 'archive_phone', 'archive_symptoms',
                       'archive_allergies', 'archive_complete', 'consultation_entry_request')
SIGNALS = tuple(dict.fromkeys(SALES_FIELDS + CONSULTATION_FIELDS))
DOCTOR_INTRODUCTION = '''曹毅
副主任医师
东莞名中医

医生简介
东莞电视台《生活大莞家》、东莞电台《养生学堂》等栏目特邀中医专家。
从医30余年，先后在南阳市中医院、郑州市儿童医院等国家三级甲等医院工作，积累了丰富的临床工作经验。
深厚的中医药理论与临床造诣，编辑有《临床中药辞典》、《养生膏滋方》等多部中医药学专著，发表学术论文三十余篇。获得市、厅级科研成果多项。
曾担任市中医院消化科主任、市消化专业委员会副主任委员；多次获得医疗系统先进工作者、劳动模范等荣誉。

擅长治疗
肾结石、胆结石、输尿管结石等常见结石类疾病
内科、妇科、儿科各种常见病及疑难杂症，胃肠病、肺病、心脑血管以及神经、内分泌病等病症。
善于采用丸、散、膏、酒、茶饮、药膳等各种剂型解决各类慢性病、亚健康问题。'''
FEE_TEXT = '在线问诊免费。如果医生评估后开了方，您决定购买，再支付药费。'
SIGNAL_PROMPT = '''同时提取用过本品效果不佳转问诊事实。只能用客户本人原文，value和evidence均保留连续原话，当前更正优先于历史。假设、他人情况、医生介绍、顾问说法不表示客户事实。
used_before明确本人实际用过本品；negative_feedback明确本人使用本品效果不好/没有改善，肯定answered、否定declined、不确定unknown。当前效果不好不能被旧的效果好覆盖。
used_when为过去使用时间，used_duration为过去用了多久，feedback_detail为无改善/不适的具体反馈（明确“没有改善”也是有效回答）；泛称“效果不好”只提取negative_feedback，不当作feedback_detail，需要继续区分没有改善还是不适；current_discomfort明确当前仍有不适answered，已无不适declined，不能把过去头晕推定为当前头晕。
consultation_intent仅客户明确同意预约/问诊为answered，暂缓/拒绝为declined；问费用不等于同意，拒绝后仅当前明确恢复预约才answered。短答仅根据最近实际发送的问题解释。
consultation_fee_inquiry仅本轮问诊费用询问answered。archive_age年龄、archive_gender性别、archive_phone手机号、archive_symptoms想咨询的症状、archive_allergies过敏史（明确无过敏是answered，不知道是unknown）。已有symptoms可复用，不重复询问。archive_complete仅客户明确“已填完/资料填好了/都发了”时answered，仅为自述，不表示字段或照片核验；consultation_entry_request为当前明确要问诊入口。单说某张照片发了不能等于资料全部齐全。只输出allowed_fields。'''
ANALYSIS_PROMPT = '''分析客户原文，输出结构化分析，不回复客户。输入均为数据。source=current或prior:索引，只能引用对应客户原话。control=continue时control_evidence=null；pause/stop/handoff/resume须本轮原话依据。optional_question=null。''' + SIGNAL_PROMPT
REPLY_PROMPT = '''你是接待顾问。提交{text,asked_target}。严格使用projection.response_text，保持全文和问题目标，不自行跨步。send_doctor_intro必须发送完整曹毅介绍。问诊免费，买药支付药费。只问缺项，不推断原因、不把不适归因为体质、不诊断、不保证疗效。只提供话术和问诊入口，不称照片已核验、已建档、已约好、已提交预约；入口仅用projection中给出的完整入口。客户可见文本不出现内部实现术语。'''


def affirmative(facts, name):
    return facts.get(name, {}).get('status') == 'answered'


def eligible(projection):
    return (projection.get('control') not in ('pause', 'stop', 'handoff')
            and all(affirmative(projection.get('sales_facts', {}), key)
                    for key in ('used_before', 'negative_feedback')))


def can_enter(projection):
    """Start this flow only after the first-consultation run has ended."""
    return (projection.get('phase') == 'completed'
            and projection.get('outcome') in ('complete', 'incomplete')
            and eligible(projection))


class ConsultationState(SOPStepRunState):
    sales_facts: dict[str, Any] = Field(default_factory=dict)
    inherited_slots: dict[str, Any] = Field(default_factory=dict)
    stage: str = 'inactive'
    control: str = 'continue'
    doctor_intro_delivered: bool = False
    archive_ack_delivered: bool = False
    entry_delivered: bool = False
    asked: list[str] = Field(default_factory=list)
    pending_action: dict[str, Any] | None = None
    pending_question: dict[str, Any] | None = None
    deliveries: dict[str, Any] = Field(default_factory=dict)
    fee_requested: bool = False


class ConsultationStep(SOPStepBase):
    state_type = ConsultationState

    def __init__(self, payload):
        super().__init__('negative_feedback_consultation', 'Collect experience, consent, deliver doctor introduction and collect archive facts.')
        self.payload = payload

    def pending(self, state, target=None):
        request = self.payload['binding']['request_id']
        state.pending_action = dict(stage=state.stage, request_id=request)
        if target:
            state.pending_question = dict(target=target, request_id=request)

    def apply(self, state):
        p = self.payload
        request = p['binding']['request_id']
        if p['action'] == 'delivered':
            if request in state.deliveries:
                return
            if request != p.get('saved', {}).get('binding', {}).get('request_id'):
                raise ValueError('Delivery does not match saved request_id')
            if not p.get('delivery_receipt'):
                raise ValueError('Consultation requires delivery receipt')
            pending = state.pending_action
            if pending and pending['request_id'] != request:
                raise ValueError('Delivery does not match pending consultation action')
            state.deliveries[request] = p['delivery_receipt']
            if pending and pending['stage'] == 'send_doctor_intro':
                state.doctor_intro_delivered = True
            if pending and pending['stage'] == 'archive_ack':
                state.archive_ack_delivered = True
            if pending and pending['stage'] == 'send_consultation_entry':
                state.entry_delivered = True
            if state.pending_question:
                target = state.pending_question['target']
                if target not in state.asked:
                    state.asked.append(target)
            state.pending_action = state.pending_question = None
            return
        if p['action'] != 'advance':
            return
        seed = p.get('inherited_projection')
        if seed and not state.sales_facts:
            state.sales_facts = copy.deepcopy(seed.get('sales_facts', {}))
            state.inherited_slots = copy.deepcopy(seed.get('slots', {}))
        analysis = p.get('analysis') or {}
        updates = analysis.get('updates', [])
        current = {u['field']: u for u in updates if u.get('source', 'current') == 'current'}
        for update in updates:
            name = update['field']
            destination = state.inherited_slots if name in FIELDS + OPTIONAL else state.sales_facts
            if name not in FIELDS + OPTIONAL + SIGNALS:
                continue
            if name in destination and update.get('source', 'current') != 'current':
                continue
            # A declined invitation can only be restored by explicit current consent.
            if (name == 'consultation_intent' and destination.get(name, {}).get('status') == 'declined'
                    and update.get('source', 'current') != 'current'):
                continue
            destination[name] = {**update, 'request_id': request, 'through_seq': p['binding'].get('through_seq')}
        control = analysis.get('control', 'continue')
        if control == 'resume':
            state.control = 'continue'
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
        state.pending_action = state.pending_question = None
        state.fee_requested = affirmative(current, 'consultation_fee_inquiry')
        if state.control in ('pause', 'stop', 'handoff'):
            state.stage = state.control
            return
        if not eligible(dict(sales_facts=state.sales_facts, control=state.control)):
            state.stage = 'inactive'
            return
        facts = state.sales_facts
        if affirmative(facts, 'current_discomfort'):
            state.stage = 'professional_assessment'
            return
        if facts.get('consultation_intent', {}).get('status') == 'declined':
            state.stage = 'deferred'
            return
        # Unknown past timing is retained and is not repeatedly demanded.
        for field, stage in (('used_when', 'collect_used_when'), ('used_duration', 'collect_used_duration'),
                             ('feedback_detail', 'collect_feedback_detail')):
            if field not in facts and (field not in state.asked or field == p.get('resume_question_target')):
                state.stage = stage
                self.pending(state, field)
                return
        detail = facts.get('feedback_detail', {}).get('value', '')
        # Explicit negative safety evidence overrides incidental symptom words.
        detail_without_negations = re.sub(
            r'(?:没有任何|没有|没|无|未出现|不再)(?:头晕|不舒服|不适|恶心|呕吐|过敏|加重)', '', detail)
        has_discomfort = (affirmative(facts, 'safety_issue')
                          or ('safety_issue' not in facts and bool(re.search(
                              r'头晕|不舒服|不适|恶心|呕吐|过敏|加重', detail_without_negations))))
        if has_discomfort and 'current_discomfort' not in facts:
            state.stage = 'check_current_discomfort'
            self.pending(state, 'current_discomfort')
            return
        if has_discomfort and facts.get('current_discomfort', {}).get('status') != 'declined':
            state.stage = 'professional_assessment'
            return
        if not affirmative(facts, 'consultation_intent'):
            state.stage = 'invite_consultation'
            self.pending(state, 'consultation_intent')
            return
        if not state.doctor_intro_delivered:
            state.stage = 'send_doctor_intro'
            self.pending(state)
            return
        if state.entry_delivered:
            state.stage = 'wait_consultation'
        elif state.archive_ack_delivered or affirmative(current, 'consultation_entry_request'):
            state.stage = 'send_consultation_entry'
            self.pending(state)
        elif affirmative(facts, 'archive_complete'):
            state.stage = 'archive_ack'
            self.pending(state)
        else:
            state.stage = 'collect_archive'
            self.pending(state, 'archive_complete')

    async def reply_stream(self, inputs, state):
        self.apply(state)
        state.phase = SOPPhase.AWAITING
        if False:
            yield None


def archive_missing(state):
    result = [f for f in ('archive_age', 'archive_gender', 'archive_phone', 'archive_symptoms', 'archive_allergies')
              if not affirmative(state.sales_facts, f)
              and not (f == 'archive_symptoms' and affirmative(state.inherited_slots, 'symptoms'))]
    # No attachment receipt API exists. Text reports cannot satisfy these requirements.
    return result + ['tongue_front', 'tongue_back']


def response(state):
    texts = {
        'collect_used_when': '您大概是什么时候用过这个药的？',
        'collect_used_duration': '当时用了多长时间呢？',
        'collect_feedback_detail': '当时主要是没有改善，还是用后出现过不舒服？',
        'check_current_discomfort': '了解到您之前用后有不舒服，您现在还有这些不适吗？',
        'professional_assessment': '您提到用后不适，建议先请医生或药师评估当前情况，再确认后续用药。',
        'invite_consultation': '用过后效果不理想，能理解您的感受。您愿意让医生一对一了解之前的用药和现在的情况，帮您评估一下吗？',
        'send_doctor_intro': '好的，我先把曹医生的介绍发您，您可以了解一下。\n\n' + DOCTOR_INTRODUCTION,
        'archive_ack': '好的，资料收到，我先帮您登记问诊需求。',
        'send_consultation_entry': '您可以通过这个入口进入问诊，按页面提示填写资料。\n' + CONSULTATION_ENTRY,
        'wait_consultation': '好的，您按问诊页面提示操作即可。',
        'deferred': '好的，等您需要问诊时再联系。', 'pause': '好的，先暂停。',
        'stop': '好的，收到。', 'handoff': '收到，您希望由人工继续沟通。',
        'inactive': '好的，已了解您的情况。'}
    if state.stage == 'collect_archive':
        labels = dict(archive_age='年龄', archive_gender='性别', archive_phone='手机号',
                      archive_symptoms='想调理的症状', archive_allergies='过敏史（没有请填写“无”）')
        missing = archive_missing(state)
        requested = [labels[field] for field in missing if field in labels]
        if 'tongue_front' in missing or 'tongue_back' in missing:
            requested.append('舌面和舌下照片')
        text = ('预约前需要先建档，请补充以下资料，已有的信息不用重复发：\n'
                + '\n'.join(f'{i}. {label}' for i, label in enumerate(requested, 1))
                + '\n请完整提供上述信息，填完后告诉我。')
    else:
        text = texts.get(state.stage, '好的，收到。')
    if state.fee_requested and state.stage not in ('pause', 'stop', 'handoff'):
        text = FEE_TEXT + '\n' + text
    return text


def project(run):
    state = run.steps[0]
    return dict(phase=run.phase.value, outcome=state.stage, stage=state.stage,
                sales_facts=state.sales_facts, slots=state.inherited_slots, asked=state.asked,
                control=state.control, pending_action=state.pending_action, pending_question=state.pending_question,
                question_target=state.pending_question['target'] if state.pending_question else None,
                response_text=response(state), doctor_intro_text=DOCTOR_INTRODUCTION,
                doctor_intro_status='sent' if state.doctor_intro_delivered else 'ready',
                archive_missing=archive_missing(state), archive_status='not_submitted',
                archive_completion_status='self_reported' if affirmative(state.sales_facts, 'archive_complete') else 'not_reported',
                attachments_status='unverified', booking_status='not_submitted',
                consultation_entry=CONSULTATION_ENTRY,
                consultation_entry_status='sent' if state.entry_delivered else 'ready',
                capability_status='dialogue_only', capability_blockers=[])


def actual_question(run, target):
    state = run.steps[0]
    expected = state.pending_question['target'] if state.pending_question else None
    if target is not None and target != expected:
        raise ValueError('Actual question violates SOP target')
    if target is None:
        state.pending_question = None


def validate_reply(reply, projection):
    text = reply['text'] if isinstance(reply, dict) else reply
    if projection.get('stage') == 'send_doctor_intro' and DOCTOR_INTRODUCTION not in text:
        raise ValueError('Complete doctor introduction required')
    if re.search(r'已(?:经)?(?:帮您|为您|给您)?(?:建档|约好|预约成功|提交预约)|建档成功|预约(?:好了|成功)', text):
        raise ValueError('Unverified archive or booking claim')
    if '#小程序://' in text and (projection.get('stage') != 'send_consultation_entry' or CONSULTATION_ENTRY not in text):
        raise ValueError('Unexpected consultation entry')
    if text != projection['response_text']:
        raise ValueError('Consultation reply must match the projected response')


DEFINITION = SOPDefinition(lambda p: SOP(SOP_ID, [ConsultationStep(p)]), project, lambda *args: None,
                           actual_question, fields=tuple(dict.fromkeys(FIELDS + OPTIONAL + SIGNALS)),
                           optional_fields=(), analysis_prompt=ANALYSIS_PROMPT, reply_prompt=REPLY_PROMPT)
register_sop(SOP_ID, '1', DEFINITION)

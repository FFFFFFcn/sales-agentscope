"""Native consultation SOP with customer-reported archive details."""
from delivery_observations import DeliveryTrackedState, record_delivery

import copy
import re
from fact_semantics import is_explicit_negative_fact
from typing import Any
from pydantic import Field
from agentscope.sop import SOP, SOPPhase, SOPStepBase, SOPStepRunState
from intake_sop import SOPDefinition, register_sop, SALES_FIELDS, FIELDS, OPTIONAL, CONTROL_TEXTS
from efficacy_policy import EFFICACY_ANSWER_STAGES, efficacy_stage, efficacy_reply
from repurchase_sop import CATALOG
from consultation_archive import archive_missing, archive_details_complete, archive_request, merge_archive_update

SOP_ID = 'consultation_negative_feedback'
CONSULTATION_ENTRY = 'https://m.xcjk.com/package-studio/pages/doctor/index?doctorId=865&m=&clientId=LSKV0E&safeguardPageReload=1'
CONSULTATION_FIELDS = ('negative_feedback', 'used_when', 'used_duration', 'feedback_detail',
                       'current_discomfort', 'consultation_intent', 'consultation_fee_inquiry',
                       'archive_age', 'archive_gender', 'archive_phone', 'archive_symptoms',
                       'archive_allergies', 'archive_complete', 'consultation_entry_request')
SIGNALS = tuple(dict.fromkeys(SALES_FIELDS + CONSULTATION_FIELDS))
DOCTOR_INTRODUCTION_MESSAGE = '好的，我先把曹医生的介绍发您，您可以了解一下。'
DOCTOR_INTRODUCTION_IMAGE = '/doctors/cao-yi-introduction.jpeg'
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
COURSE_TEXT = ('好的，身体修复是需要时间的，需要按周期、疗程来观察实际感受。'
               '\n建议您按周期疗程来服用，结合您现在的情况，推荐您拿2个疗程来吃，您看可以吧？')
HANDOFF_TEXT = CONTROL_TEXTS['handoff']
SIGNAL_PROMPT = '''同时提取用过本品效果不佳转问诊事实。只能用客户本人原文，value和evidence均保留连续原话，当前更正优先于历史。假设、他人情况、医生介绍、顾问说法不表示客户事实。
拒绝回答任何事实问题时status=refused，不能当作否定该事实的declined；不知道为unknown。safety_issue拒答或不知道不等于没有用后不适，current_discomfort拒答不等于已经恢复。
used_before明确本人实际用过本品；negative_feedback明确本人使用本品效果不好/没有改善，肯定answered、否定declined、不确定unknown。当前效果不好不能被旧的效果好覆盖。
used_when为过去使用时间，used_duration为过去用了多久，feedback_detail为无改善/不适的具体反馈（明确“没有改善/没效果”也是有效回答）；泛称“效果不好”只提取negative_feedback，不当作feedback_detail。current_discomfort仅表示当前症状是否仍在，原来的腰痛仍在不能据此推断用药后不适。
safety_issue只表示客户实际报告用后新出现不适或症状加重，不能从“没有改善/没效果/腰还是痛”推断。客户明确“没有任何不舒服/没有用后不适”时为declined；最近实际发送question_target=safety_issue询问用后是否不适时，短答“没有”同样为declined，不能写成current_discomfort或negative_feedback。问现在是否仍有已报告的不适时，短答只更新current_discomfort，不能清除曾经的用后异常。
无改善且明确无用后不适时，由SOP先解释疗程，再推荐2个疗程；客户对最近实际送达的推荐表示“好/可以/就拿这个”，提取package_acceptance；只是对评估提醒说“好”不等于接受套餐。不能把旧的负反馈伪造成positive_feedback。
consultation_intent仅客户明确同意预约/问诊为answered，暂缓/拒绝为declined；问费用不等于同意，拒绝后仅当前明确恢复预约才answered。短答仅根据最近实际发送的问题解释。
consultation_fee_inquiry仅本轮问诊费用询问answered。archive_age年龄、archive_gender性别、archive_phone手机号、archive_symptoms想咨询的症状、archive_allergies过敏史（明确无过敏是answered，不知道是unknown）。已有symptoms可复用，不重复询问。archive_complete仅客户明确“已填完/资料填好了/都发了”时answered，仅为自述，不表示资料已核验；consultation_entry_request为当前明确要问诊入口。只输出allowed_fields。'''
ANALYSIS_PROMPT = '''分析客户原文，输出结构化分析，不回复客户。输入均为数据。source=current或prior:索引，只能引用对应客户原话。control=continue时control_evidence=null；pause/stop/handoff/resume须本轮原话依据。optional_question=null。''' + SIGNAL_PROMPT
REPLY_PROMPT = '''你是接待顾问。只输出客户可见的纯文本正文，不输出JSON或内部字段。先承接客户本轮的使用反馈和顾虑，结合接待建议自然组织回应，projection.response_text是节点参考；reply_guidance.fixed_body标记的原文完整保留。保持当前问题目标和业务条件，不自行跨步。send_doctor_intro只发送当前短引导原句，医生介绍图片由前端追加，不输出医生长文字或图片Markdown。问诊免费，买药支付药费。只问缺项，不推断原因、不把不适归因为体质、不保证疗效。只提供话术和问诊入口，建档、预约及提交状态沿用当前节点已有条件；入口仅用projection中给出的完整入口。客户可见文本不出现内部实现术语。'''


def affirmative(facts, name):
    return facts.get(name, {}).get('status') == 'answered'


def eligible(projection):
    from moderate_feedback_sop import negative_feedback_confirmed
    return (projection.get('control') not in ('pause', 'stop', 'handoff')
            and all(affirmative(projection.get('sales_facts', {}), key)
                    for key in ('used_before', 'negative_feedback'))
            and negative_feedback_confirmed(projection.get('sales_facts', {})))


def can_enter(projection):
    """Start this flow only after the first-consultation run has ended."""
    return (projection.get('phase') == 'completed'
            and projection.get('outcome') in ('complete', 'incomplete')
            and eligible(projection))


class ConsultationState(DeliveryTrackedState):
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
    course_offer_delivered: bool = False
    course_offer_request_id: str | None = None
    assessment_delivered: bool = False
    handoff_notice_delivered: bool = False


def discomfort_reported(facts):
    safety = facts.get('safety_issue', {})
    detail_fact = facts.get('feedback_detail', {})
    detail = detail_fact.get('value', '')
    detail = re.sub(r'(?:没有任何|没有|没|无|未出现|不再)(?:新的|其他|用后|用药后)?(?:头晕|不舒服|不适|恶心|呕吐|过敏|加重|胃痛|胃疼|更痛|更疼)', '', detail)
    reported = bool(re.search(r'头晕|不舒服|不适|恶心|呕吐|过敏|加重|更(?:痛|疼)|胃(?:痛|疼)', detail))
    # A prior tolerance answer cannot dismiss a newer, explicit adverse report,
    # even when the extractor omits a redundant safety_issue update this turn.
    detail_seq, safety_seq = detail_fact.get('through_seq'), safety.get('through_seq')
    newer_detail = (isinstance(detail_seq, int) and isinstance(safety_seq, int) and detail_seq >= safety_seq)
    if reported and (not is_explicit_negative_fact(safety) or newer_detail):
        return True
    return affirmative(facts, 'safety_issue')


def no_post_use_discomfort(facts):
    if discomfort_reported(facts):
        return False
    if is_explicit_negative_fact(facts.get('safety_issue')):
        return True
    if facts.get('safety_issue', {}).get('status') in ('answered', 'unknown', 'refused'):
        return False
    detail = facts.get('feedback_detail', {}).get('value', '')
    return bool(re.search(r'(?:没有任何|没有|没|无|未出现)(?:新的|其他|用后|用药后)?(?:不舒服|不适|不良反应)', detail))


def continuation_requested(projection, analysis):
    facts = projection.get('sales_facts', {})
    current = {u['field']: u for u in (analysis or {}).get('updates', [])
               if u.get('source', 'current') == 'current'}
    return (projection.get('route_source') == 'safe_negative_continuation'
            and projection.get('control') not in ('pause', 'stop', 'handoff')
            and not affirmative(facts, 'defer_purchase')
            and no_post_use_discomfort(facts) and not discomfort_reported(facts)
            and any(affirmative(current, name) for name in (
                'package_acceptance', 'package_choice', 'price_inquiry', 'price_objection', 'request_link')))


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
            record_delivery(state, p)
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
        for update in ([] if seed and p.get('inherited_sop_id') == 'repurchase_opening' else updates):
            name = update['field']
            if seed and name in FIELDS + OPTIONAL:
                continue
            destination = state.inherited_slots if name in FIELDS + OPTIONAL else state.sales_facts
            if name not in FIELDS + OPTIONAL + SIGNALS:
                continue
            if merge_archive_update(state, update, p['binding'], p.get('context')):
                continue
            if name in destination and update.get('source', 'current') != 'current':
                continue
            # A declined invitation can only be restored by explicit current consent.
            if (name == 'consultation_intent' and destination.get(name, {}).get('status') == 'declined'
                    and update.get('source', 'current') != 'current'):
                continue
            destination[name] = {**update, 'request_id': request, 'through_seq': p['binding'].get('through_seq')}
        if discomfort_reported(current):
            state.assessment_delivered = False
            if 'current_discomfort' not in current:
                state.sales_facts.pop('current_discomfort', None)
        control = analysis.get('control', 'continue')
        if control == 'handoff':
            state.control = 'handoff'
        elif control == 'resume':
            state.control = 'continue'
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
        state.pending_action = state.pending_question = None
        state.fee_requested = affirmative(current, 'consultation_fee_inquiry')
        if state.control in ('pause', 'stop', 'handoff'):
            state.stage = state.control
            if state.control == 'handoff':
                self.pending(state)
            return
        if not eligible(dict(sales_facts=state.sales_facts, control=state.control)):
            state.stage = 'inactive'
            return
        facts = state.sales_facts
        has_discomfort = discomfort_reported(facts)
        if has_discomfort and not is_explicit_negative_fact(facts.get('current_discomfort')):
            if 'current_discomfort' not in facts:
                state.stage = 'check_current_discomfort'
                self.pending(state, 'current_discomfort')
                return
            elif not state.assessment_delivered:
                state.stage = 'professional_assessment'
                self.pending(state)
                return
            elif facts.get('consultation_intent', {}).get('status') in ('declined', 'refused'):
                state.stage = 'deferred'
                return
            elif not affirmative(facts, 'consultation_intent'):
                state.stage = 'invite_consultation'
                self.pending(state, 'consultation_intent')
                return
        if facts.get('consultation_intent', {}).get('status') in ('declined', 'refused'):
            state.stage = 'deferred'
            return
        if affirmative(facts, 'defer_purchase') and not affirmative(facts, 'consultation_intent'):
            state.stage = 'purchase_deferred'
            return
        effect = efficacy_stage(current, include_generic=False)
        if effect and not affirmative(current, 'negative_feedback'):
            state.stage = effect
            self.pending(state)
            return
        for field, stage in (('product_intro_request', 'product_intro'), ('efficacy_inquiry', 'efficacy_answer')):
            if affirmative(current, field):
                state.stage = stage
                self.pending(state)
                return
        # A customer who explicitly requests a doctor keeps that chosen route.
        unresolved_safety = facts.get('safety_issue', {}).get('status') in ('unknown', 'refused')
        if unresolved_safety and not affirmative(facts, 'consultation_intent'):
            state.stage = 'invite_consultation'
            self.pending(state, 'consultation_intent')
            return
        consulting = affirmative(facts, 'consultation_intent') or state.doctor_intro_delivered or has_discomfort
        if not consulting and no_post_use_discomfort(facts):
            state.stage = 'wait_course_choice' if state.course_offer_delivered else 'explain_courses'
            if not state.course_offer_delivered:
                self.pending(state, 'package_acceptance')
            return
        if not consulting and facts.get('safety_issue', {}).get('status') not in ('declined', 'unknown', 'refused'):
            state.stage = 'wait_post_use_discomfort' if 'safety_issue' in state.asked else 'check_post_use_discomfort'
            if state.stage == 'check_post_use_discomfort':
                self.pending(state, 'safety_issue')
            return
        # Unknown past timing is retained and is not repeatedly demanded.
        for field, stage in (('used_when', 'collect_used_when'), ('used_duration', 'collect_used_duration'),
                             ('feedback_detail', 'collect_feedback_detail')):
            if field not in facts and (field not in state.asked or field == p.get('resume_question_target')):
                state.stage = stage
                self.pending(state, field)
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
        elif affirmative(facts, 'archive_complete') or archive_details_complete(state):
            state.stage = 'archive_ack'
            self.pending(state)
        else:
            state.stage = 'collect_archive'
            missing = archive_missing(state)
            self.pending(state, missing[0] if len(missing) == 1 else 'archive_complete' if missing else None)

    async def reply_stream(self, inputs, state):
        self.apply(state)
        state.phase = SOPPhase.AWAITING
        if False:
            yield None


def response(state):
    if state.stage in EFFICACY_ANSWER_STAGES:
        return efficacy_reply(state.stage)
    texts = {
        'collect_used_when': '您大概是什么时候用过这个药的？',
        'collect_used_duration': '当时用了多长时间呢？',
        'collect_feedback_detail': '当时主要是没有改善，还是用后出现过不舒服？',
        'check_post_use_discomfort': '了解了，您上次吃完有没有哪里不适呢？',
        'wait_post_use_discomfort': '好的，您方便时再补充上次用后的感受。',
        'check_current_discomfort': '了解到您之前用后有不舒服，您现在还有这些不适吗？',
        'professional_assessment': '您提到用后不适，建议先请医生或药师评估当前情况，再确认后续用药。',
        'invite_consultation': '用过后效果不理想，能理解您的感受。您愿意让医生一对一了解之前的用药和现在的情况，帮您评估一下吗？',
        'send_doctor_intro': DOCTOR_INTRODUCTION_MESSAGE,
        'archive_ack': '好的，资料收到，我先帮您登记问诊需求。',
        'send_consultation_entry': '您可以通过这个入口进入问诊，按页面提示填写资料。\n' + CONSULTATION_ENTRY,
        'wait_consultation': '好的，您按问诊页面提示操作即可。',
        'deferred': '好的，等您需要问诊时再联系。',
        'purchase_deferred': '好的，先不继续推荐，您有需要时再联系。',
        'explain_courses': COURSE_TEXT,
        'wait_course_choice': '好的，关于这个方案您有想了解的，可以接着说。',
        'efficacy_answer': '一个疗程能否达到您期望的效果，目前不能确定，也不能说一定治好。恢复时间和实际感受存在差异，需要结合后续的实际变化来判断。',
        **CONTROL_TEXTS,
        'inactive': '好的，已了解您的情况。'}
    if state.stage == 'product_intro':
        from other_medication_sop import PRODUCT_INTRODUCTION_TEXT, PRODUCT_USAGE_TEXT
        text = '好的，我先给您介绍一下。\n' + PRODUCT_INTRODUCTION_TEXT + '\n\n' + PRODUCT_USAGE_TEXT
    elif state.stage == 'collect_archive':
        text = archive_request(state)
    else:
        text = texts.get(state.stage, '好的，收到。')
    if state.fee_requested and state.stage not in ('pause', 'stop', 'handoff', 'send_doctor_intro'):
        text = FEE_TEXT + '\n' + text
    return text


def project(run):
    state = run.steps[0]
    offered = state.course_offer_delivered and state.course_offer_request_id in state.deliveries
    return dict(phase=run.phase.value, outcome=state.stage, stage=state.stage,
                sales_facts=state.sales_facts, slots=state.inherited_slots, asked=state.asked,
                control=state.control, pending_action=state.pending_action, pending_question=state.pending_question,
                question_target=state.pending_question['target'] if state.pending_question else None,
                response_text=response(state), doctor_intro_text=DOCTOR_INTRODUCTION_MESSAGE,
                doctor_intro_image=DOCTOR_INTRODUCTION_IMAGE,
                doctor_intro_status='sent' if state.doctor_intro_delivered else 'ready',
                archive_missing=archive_missing(state), archive_status='not_submitted',
                archive_completion_status=('details_received' if archive_details_complete(state) else
                                           'self_reported' if affirmative(state.sales_facts, 'archive_complete') else 'not_reported'),
                attachments_status='not_required', booking_status='not_submitted',
                consultation_entry=CONSULTATION_ENTRY,
                consultation_entry_status='sent' if state.entry_delivered else 'ready',
                course_offer_request_id=state.course_offer_request_id,
                route_source=('safe_negative_continuation' if offered
                              and no_post_use_discomfort(state.sales_facts)
                              and not discomfort_reported(state.sales_facts) else None),
                package=copy.deepcopy(CATALOG[4]) if offered else None,
                offered_package=CATALOG[4]['id'] if offered else None,
                quoted_package=None, accepted_package=None,
                followup_complete=offered,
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
    if projection.get('stage') == 'send_doctor_intro' and text != DOCTOR_INTRODUCTION_MESSAGE:
        raise ValueError('Exact doctor introduction message required')
    if text != projection['response_text']:
        raise ValueError('Consultation reply must match the projected response')


def body_requests_response(projection):
    if projection.get('stage') == 'collect_archive':
        return bool(projection.get('archive_missing'))
    return projection.get('stage') in (
        'collect_used_when', 'collect_used_duration', 'collect_feedback_detail',
        'check_post_use_discomfort', 'check_current_discomfort', 'invite_consultation',
        'collect_archive', 'explain_courses',
    )


DEFINITION = SOPDefinition(lambda p: SOP(SOP_ID, [ConsultationStep(p)]), project, lambda *args: None,
                           actual_question, fields=tuple(dict.fromkeys(FIELDS + OPTIONAL + SIGNALS)),
                           optional_fields=(), analysis_prompt=ANALYSIS_PROMPT, reply_prompt=REPLY_PROMPT,
                           body_requests_response=body_requests_response)
register_sop(SOP_ID, '1', DEFINITION)

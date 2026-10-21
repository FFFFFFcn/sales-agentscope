"""Customer-message-based refund dialogue; configured scripts are immutable."""
from delivery_observations import DeliveryTrackedState, record_delivery

import copy
import re
from typing import Any

from pydantic import Field
from agentscope.sop import SOP, SOPPhase, SOPStepBase, SOPStepRunState
from intake_sop import FIELDS, OPTIONAL, REFUND_FIELDS, SALES_FIELDS, SOPDefinition, register_sop, CONTROL_TEXTS


SOP_ID = 'refund_after_sales'
SIGNALS = '''退款流程只依据客户当前消息和同一会话的历史客户消息，不查询也不等待订单、处方、药房、退款或补发接口。只能引用客户连续原话，value/evidence保留原文，source=current或prior:索引，当前明确补充或更正覆盖历史。顾问和SOP输出不是客户事实；没提及的状态保持未知，不补造。
refund_request仅本轮明确要求退款/退货/取消订单为answered；否定退款、假设/举例/引用、单纯询问已经申请退款的到账或进度均不是新退款请求，历史退款不能触发新进入。退款本身control=continue、turn_mode=sop；明确要求人工或投诉仍handoff，明确暂停/停止仍pause/stop。
退款状态均指本次退款订单：refund_prescription是否已开处方，refund_outbound是否药房出库，refund_shipped是否发货，refund_received是否收到/签收，refund_opened是否拆封，refund_used是否已经服用。肯定answered、事实否定declined、不清楚unknown、明确拒绝回答refused；拒答不能当作否定。客户说“处方没开”是refund_prescription=declined，不能把否定误标answered；“吃了三天/吃完胃不舒服/吃了没效果”足以提取refund_used=answered，不需要再问拆封或物流；“收到了还没拆”同时提取refund_received=answered、refund_opened=declined。只保留明确语义，不因销售说过已退款、药房已录入等推断事实。
refund_no_effect为实际服用后没效果，担心效果不是服用后没效果；refund_discomfort为实际服用后胃不舒服或轻微不适，明确无不适为declined；refund_price为买贵/别处更便宜；refund_regret为单纯后悔/不想继续吃，按客户原话同时提取是否不适。refund_contraindication只表示客户明确为青光眼患者、精神病患者或孕妇而不知情下单要求退款，不能从其他疾病或假设推断。
refund_reason保留客户本次退款原因的连续原话；明确不愿说明原因时用refused，不用declined。漏发、少发、药品破损/损坏等直接按此记录，不等待凭证。refund_insists为执意/坚决/直接要退、别劝、不要补发只要退款等明确坚持；普通“我想退款/我要退款”本身不等于坚持。refund_angry为明确强烈不满、发火、情绪激动；一般顾虑不等于强烈不满。优先禁忌误购、漏发破损，其余按客户状态。客户愿意再考虑时不能强行标坚持。退款规则和配置的14段完整话术不可改写，拒退不能改为售后复核。
只问决定分支的一个缺失事实。最近实际问题的简短回答按该问题解释，例如refund_prescription问“开方了吗”时答“还没”是declined。客户说不知道时记录unknown，明确不愿回答记录refused，继续其他可回答的关键问题或等待客户确认，不重复追问已拒答的问题，也不能把拒答当作否。'''
REPLY_PROMPT = '''你是接待顾问，只输出客户可见的纯文本正文，不输出JSON或内部字段。reply_guidance.fixed_body标记的退款原文及安抚前缀逐字保留，包括换行、空格和标点；普通资料追问和等待节点结合客户本轮表达与接待建议自然回应，只问projection.question_target这一项，不促购。退款规则、拒退、退款承诺、时效、用药和补发话术均以当前配置的原文及业务条件为准。对应话术输出即完成本轮演示节点，不等待业务接口或业务动作回执。客户新事实出现后重新匹配，不把追问说成退款或补发已完成。'''

# Copied in full from the approved standalone design; no runtime file dependency.
SCRIPTS = {
    'calm': '我特别理解您现在的心情，换作是我也会不舒服，您先消消气，咱们好好沟通，我一定尽全力帮您协调最合适的解决办法。只是药品作为特殊处方药，有明确监管规定，还希望您多多理解。',
    'scene_1_v1': '实在不好意思让您有退款的想法，想问下是什么原因想退呢？是觉得套餐不合适，还是担心服用效果？我可以根据您的症状免费帮您更换适配疗程，或者赠送骨关节养护资料，您看可以再考虑一下吗？',
    'scene_1_v2': '理解您的想法，这边马上为您拦截订单，取消处方开具，款项会原路退回，1-3 个工作日到账。后续筋骨还有不适，随时可以再来咨询我，祝您早日恢复。',
    'scene_2_v1': '特别理解您的顾虑，处方医生是根据您的筋骨情况对症开具的，这款药针对腰突、骨折、骨关节不适调理效果反馈都很好。您是担心价格、服用副作用还是不对症？我给您详细讲解清楚，再考虑下好吗？\n跟您说明：处方药开具后药房流程已录入，若无质量问题无法办理退款，实在不建议您浪费调理机会。',
    'scene_2_v2': '我明白您现在不想购买的心情，但药品属于特殊处方药，处方生成后药房备案完成，按照药监规定不能随意撤销退款。您可以先留存，后续筋骨疼痛发作再服用，我把完整服用指南、居家养护方法发给您备用。',
    'scene_3_v1': '特别理解您现在想退款的想法，但恒古骨伤愈合剂是医用处方药，药品出库后无法二次入库售卖，药监明确规定药品不支持无理由退换。\n如果是担心不适合自己，您可以和我说下您的身体情况，我教您正确服用方式，很多用户坚持按疗程吃，腰腿疼痛缓解都很明显。',
    'scene_3_v2': '我完全理解您的不愉快，药品确实无法退货退款。如果您服用后出现皮肤 / 肠胃不适，随时拍照反馈给我，我们对接开药医生给您调整服用方案；另外我免费给您发送全套骨关节居家养护手册，帮您日常缓解疼痛。',
    'scene_4_no_effect': '您好，我特别理解您服用后没感受到改善的失落。筋骨慢性问题、陈旧骨伤调理周期本身偏长，短期服用很难看到明显变化，大多数用户坚持完整疗程后麻木、疼痛感才会逐步减轻。\n每个人骨骼吸收速度不同，我帮您核对服用方式、日常忌口，纠正错误养护习惯，坚持周期调理会更稳妥；药品已拆封服用，属于特殊医用药品，无法办理退款，还请您理解。',
    'scene_4_discomfort': '很抱歉服药给您带来不适感，中成药部分人群空腹服用会轻微刺激肠胃，建议您改为饭后半小时温服，能大幅缓解不适。\n这款处方药一经拆封使用，无法退回药房二次销售，不能办理退款。我马上对接开方医生，给您适配温和的服用方案，同步发给您养胃护骨的饮食建议。',
    'scene_4_price': '我理解您觉得价格不合适的心情，咱们套餐是药房正规正品，搭配互联网医院医生一对一开处方指导用药，全程合规可追溯。市面上低价渠道无法提供专业用药指导，药品货源也没法保障。\n药品已经签收拆封，按照药品管理规范，不支持退货退款，长期疗程套餐已经是活动最低价，单盒折算性价比很高，您坚持服用调理筋骨会更划算。',
    'scene_4_regret': '实在抱歉没能让您满意，药品属于特殊处方药，拆封后无法回收二次售卖，药监规定不支持无理由退款。您可以留存家中，后续骨折、腰腿关节疼痛时再使用，我把详细分阶段服用指南发给您，以备不时之需。',
    'scene_5': '非常抱歉！是我们前期沟通没有和您确认清楚身体情况，给您带来麻烦了。\n如果药品还未出库，我立刻拦截订单全额退款；如果药品已经发出签收，千万不要服用，本品为您明确的禁忌用药，存在健康风险。药品无法退货，您可以转赠符合服用条件的亲友，后续有任何筋骨问题，我再给您推荐安全适配的调理方式。',
    'scene_6_v1': '不退款，免费补发缺失 / 破损药品，额外赠送骨关节养护资料；',
    'scene_6_v2': '您坚持退款，药房核实凭证后，为您办理对应破损部分的金额退款，完整无破损药品需自行留存，无法全部退货。',
}

QUESTIONS = {
    'refund_received': '请问药品现在已经收到或签收了吗？',
    'refund_prescription': '请问处方已经开具了吗？',
    'refund_shipped': '请问药品已经发出了吗？',
    'refund_opened': '收到的药品拆封了吗？',
    'refund_used': '请问您服用过这款药吗？',
    'refund_discomfort': '服用后有出现不舒服的情况吗？',
    'refund_reason': '您这次想退款的具体原因是什么呢？',
}
def is_refund_request(text):
    """A current request, distinct from reported, negated or hypothetical refunds."""
    if not isinstance(text, str) or not text.strip():
        return False
    text = text.strip()
    text = re.sub(r'如果(?:可以|方便)(?:的话)?[，,]?', '', text)
    if re.search(r'假设|假如|比如|例如|举例|如果|要是|万一|倘若', text):
        return False
    text = re.sub(r'[“「"].*?[”」"]', '', text)
    text = re.sub(r'(?:他说|她说|别人说|客户说|顾客说|你说|您说|你们说|话术|原话|引用|(?:他|她|别人|客户|顾客)(?:想|要|要求))[^，,。；;]*', '', text)
    text = re.sub(r'(?:已经|已|上次|之前).{0,12}(?:申请(?:了)?退款|退款了|退(?:了|过)款|退货了|办理(?:了)?退款)', '', text)
    progress = bool(re.search(r'到账|退款进度|退到(?:哪|哪里)|多久|几天|什么时候|何时', text))
    if progress and (re.search(r'(?:已经|已|上次|之前).{0,12}(?:申请|办理|退)', text)
                     or not re.search(r'(?:我想|我要|要求|请|帮我|给我|直接|坚决|坚持|办理|申请|取消订单)', text)):
        return False
    # Remove a denial before looking for a separate positive request in the turn.
    positive = re.sub(r'(?:不想|不要|不用|不需要|不要求|不打算|不再|不能|无法|不支持|不可以)(?:办理)?(?:退款|退货|退钱|退了|退)|不退了|不退款|不退货', '', text)
    return bool(re.search(r'退款|退货|退钱|退掉|退了(?:吧)?|退一下|退给我|退我|(?:能|可以|能不能|可不可以)退(?:吗|不)|(?:给我|帮我|我要|想|要|直接|坚决|坚持|申请|办理).{0,6}退|取消订单', positive))


def eligible(projection, analysis=None):
    analysis = analysis or {}
    if (projection.get('control') in ('pause', 'stop', 'handoff')
            or analysis.get('control') in ('pause', 'stop', 'handoff')):
        return False
    current = {u['field']: u for u in analysis.get('updates', [])
               if u.get('source', 'current') == 'current'}
    if current.get('complaint_request', {}).get('status') == 'answered':
        return False
    fact = current.get('refund_request', {})
    value, evidence = fact.get('value'), fact.get('evidence')
    return (fact.get('status') == 'answered' and isinstance(value, str) and bool(value.strip())
            and isinstance(evidence, str) and value in evidence and is_refund_request(evidence))


def _boolean(facts, field):
    status = facts.get(field, {}).get('status')
    if status == 'refused':
        return None
    return {'answered': True, 'declined': False}.get(status)


def _quote(fact):
    if fact.get('status') == 'refused':
        return ''
    return fact.get('value') or fact.get('evidence') or ''


def _newer(facts, first, second):
    first_seq = facts.get(first, {}).get('through_seq')
    second_seq = facts.get(second, {}).get('through_seq')
    return isinstance(first_seq, int) and isinstance(second_seq, int) and first_seq > second_seq


def _actual_use(text):
    if re.search(r'担心|会不会|如果|假设|假如|要是|其他药|别的药|别款|以前|去年|朋友|家人', text):
        return False
    text = re.sub(r'(?:没有|没|未|从未|不曾)(?:吃过|服用过|吃|服用|用过|使用过)', '', text)
    return bool(re.search(r'吃了|吃过|吃完|服用了|服用过|已(?:经)?服用|用完|用了(?:[0-9一二三四五六七八九十两]+)', text))


def refund_status(facts):
    """Derived routing values; original facts and customer evidence stay untouched."""
    result = {field.removeprefix('refund_'): _boolean(facts, field)
              for field in REFUND_FIELDS if field != 'refund_reason'}
    reason = _quote(facts.get('refund_reason', {}))
    if not reason:
        reason = _quote(facts.get('refund_request', {}))
    defect_text = re.sub(r'(?:没有|没|无|不存在|不是)(?:漏发|少发|破损|损坏|破的|缺失)', '', reason)
    result['defect'] = bool(re.search(r'漏发|少发|少了|破损|损坏|破的|破了|缺失|缺了', defect_text))
    if 'refund_used' not in facts:
        use_quotes = [_quote(facts.get(name, {})) for name in
                      ('refund_reason', 'refund_request', 'refund_no_effect', 'refund_discomfort')]
        if any(_actual_use(text) for text in use_quotes):
            result['used'] = True
    # A later explicit correction takes precedence over an earlier implicit state.
    if result.get('opened') is False and _newer(facts, 'refund_opened', 'refund_used'):
        result['used'] = False
    elif result.get('used') is True:
        result['opened'] = True
    result['reason'] = reason or None
    return result


def _choose(facts, status):
    insist = status.get('insists') is True
    if status.get('contraindication') is True:
        return 'scene_5', None
    if status['defect']:
        return ('scene_6_v2' if insist else 'scene_6_v1'), None
    if status.get('used') is True:
        for reason in ('discomfort', 'no_effect', 'price'):
            if status.get(reason) is True:
                return 'scene_4_' + reason, None
        if status.get('regret') is True:
            if status.get('discomfort') is False:
                return 'scene_4_regret', None
            if 'refund_discomfort' in facts:
                return 'need_customer_confirmation', None
            return 'clarify_refund_discomfort', 'refund_discomfort'
        if facts.get('refund_reason', {}).get('status') in ('unknown', 'declined', 'refused'):
            return 'need_customer_confirmation', None
        return 'clarify_refund_reason', 'refund_reason'
    if status.get('received') is True and status.get('opened') is False:
        return ('scene_3_v2' if status.get('angry') is True else 'scene_3_v1'), None
    if status.get('received') is True:
        if 'refund_opened' not in facts:
            return 'clarify_refund_opened', 'refund_opened'
        if 'refund_used' not in facts:
            return 'clarify_refund_used', 'refund_used'
        if status.get('opened') is None or status.get('used') is None:
            return 'need_customer_confirmation', None
        if 'refund_reason' not in facts:
            return 'clarify_refund_reason', 'refund_reason'
        if facts['refund_reason'].get('status') == 'refused':
            return 'need_customer_confirmation', None
        return 'await_customer_update', None
    if status.get('shipped') is False and status.get('prescription') is not None:
        if not insist and facts.get('refund_reason', {}).get('status') == 'refused':
            return 'need_customer_confirmation', None
        return ('scene_2_' if status['prescription'] else 'scene_1_') + ('v2' if insist else 'v1'), 'refund_reason' if not insist else None
    if status.get('opened') is True and 'refund_used' not in facts:
        return 'clarify_refund_used', 'refund_used'
    if status.get('shipped') is False and 'refund_prescription' not in facts:
        return 'clarify_refund_prescription', 'refund_prescription'
    if status.get('prescription') is not None and 'refund_shipped' not in facts:
        return 'clarify_refund_shipped', 'refund_shipped'
    # Unknown is not false. Ask another useful missing fact before waiting.
    for field in ('refund_received', 'refund_shipped', 'refund_prescription', 'refund_used', 'refund_reason'):
        if field not in facts:
            return 'clarify_' + field, field
    if any(facts.get(field, {}).get('status') in ('unknown', 'refused') for field in QUESTIONS):
        return 'need_customer_confirmation', None
    # The approved design does not assign a refund rule to other state combinations.
    return 'await_customer_update', None


class RefundState(DeliveryTrackedState):
    sales_facts: dict[str, Any] = Field(default_factory=dict)
    inherited_slots: dict[str, Any] = Field(default_factory=dict)
    stage: str = 'clarify_refund_received'
    control: str = 'continue'
    asked: list[str] = Field(default_factory=list)
    pending_action: dict[str, Any] | None = None
    pending_question: dict[str, Any] | None = None
    deliveries: dict[str, Any] = Field(default_factory=dict)
    completed_nodes: list[str] = Field(default_factory=list)
    output_records: dict[str, Any] = Field(default_factory=dict)
    include_calm: bool = False
    response_text: str = ''
    current_binding: dict[str, Any] = Field(default_factory=dict)


class RefundStep(SOPStepBase):
    state_type = RefundState

    def __init__(self, payload):
        super().__init__('refund_dialogue', 'Route customer-reported refund facts and output the approved complete script.')
        self.payload = payload

    def apply(self, state):
        p = self.payload
        binding = p['binding']
        request = binding['request_id']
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
        current = {u['field']: u for u in analysis.get('updates', []) if u.get('source', 'current') == 'current'}
        for update in analysis.get('updates', []):
            field = update['field']
            if field not in FIELDS + OPTIONAL + SALES_FIELDS:
                continue
            destination = state.inherited_slots if field in FIELDS + OPTIONAL else state.sales_facts
            old = destination.get(field)
            if old and update.get('source', 'current') != 'current':
                continue
            entry = {**copy.deepcopy(update), 'source': update.get('source', 'current'),
                     'request_id': request, 'through_seq': binding.get('through_seq')}
            previous = {k: copy.deepcopy(v) for k, v in (old or {}).items() if k != 'history'}
            if old and previous == entry:
                continue
            history = copy.deepcopy((old or {}).get('history', []))
            if old:
                history.append(previous)
            destination[field] = {**entry, 'history': history}
        control = analysis.get('control', 'continue')
        if control == 'handoff':
            state.control = 'handoff'
        elif control == 'resume':
            state.control = 'continue'
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
        state.current_binding = copy.deepcopy(binding)
        state.pending_action = state.pending_question = None
        state.include_calm = current.get('refund_angry', {}).get('status') == 'answered'
        if state.control in CONTROL_TEXTS:
            state.stage = state.control
            state.response_text = CONTROL_TEXTS[state.control]
            return
        if state.sales_facts.get('refund_request', {}).get('status') == 'declined':
            state.stage = 'withdrawn'
            state.response_text = '好的，收到。'
            state.include_calm = False
            return
        normalized = refund_status(state.sales_facts)
        state.stage, target = _choose(state.sales_facts, normalized)
        if state.stage in SCRIPTS:
            text = SCRIPTS[state.stage]
        elif target:
            text = QUESTIONS[target]
        elif state.stage == 'need_customer_confirmation':
            text = '需要您确认药品的签收或服用情况，才能对应退款处理方式。'
        else:
            text = '已了解您目前说明的情况。'
        state.response_text = (SCRIPTS['calm'] + '\n\n' if state.include_calm else '') + text
        state.pending_action = dict(stage=state.stage, request_id=request)
        if target:
            state.pending_question = dict(target=target, request_id=request)

    async def reply_stream(self, inputs, state):
        self.apply(state)
        # A node can finish while this conversation remains open for new facts.
        state.phase = SOPPhase.AWAITING
        if False:
            yield None


def project(run):
    state = run.steps[0]
    return dict(phase=run.phase.value, outcome=state.stage, stage=state.stage,
                control=state.control, sales_facts=copy.deepcopy(state.sales_facts),
                slots=copy.deepcopy(state.inherited_slots), refund_status=refund_status(state.sales_facts),
                asked=state.asked, pending_action=state.pending_action, pending_question=state.pending_question,
                question_target=state.pending_question['target'] if state.pending_question else None,
                response_text=state.response_text, completed_nodes=state.completed_nodes,
                output_records=state.output_records, deliveries=state.deliveries,
                fact_basis='customer_messages', completion_basis='conversation_only')


def actual_question(run, target):
    state = run.steps[0]
    expected = state.pending_question['target'] if state.pending_question else None
    if target != expected:
        raise ValueError('Refund question target mismatch')
    pending = state.pending_action
    if not pending:
        return
    request = pending['request_id']
    if request in state.output_records:
        return
    if target and target not in state.asked:
        state.asked.append(target)
    state.output_records[request] = dict(stage=state.stage, request_id=request,
                                         through_seq=state.current_binding.get('through_seq'),
                                         completion_basis='conversation_only')
    if state.stage in SCRIPTS and state.stage not in state.completed_nodes:
        state.completed_nodes.append(state.stage)
    if state.include_calm and 'calm' not in state.completed_nodes:
        state.completed_nodes.append('calm')
    state.pending_action = {**pending, 'output_completed': True}


def settled(sop, run, payload):
    if run.steps[0].phase is SOPPhase.COMPLETED:
        sop.steps[0].apply(run.steps[0])
        run.steps[0].phase = SOPPhase.AWAITING


def validate_reply(text, projection):
    if text != projection['response_text']:
        raise ValueError('Refund reply must match configured text')


def body_requests_response(projection):
    stage = projection.get('stage')
    return (stage in ('scene_1_v1', 'scene_2_v1', 'scene_3_v1')
            or stage in {f'clarify_{field}' for field in QUESTIONS})


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [RefundStep(p)]), project,
             settled, actual_question, fields=FIELDS + OPTIONAL + SALES_FIELDS,
             optional_fields=(), analysis_prompt=SIGNALS, reply_prompt=REPLY_PROMPT,
             body_requests_response=body_requests_response))

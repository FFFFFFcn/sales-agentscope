"""First-time consultation while the customer is using another medication."""
import copy
from typing import Any
from pydantic import Field
from agentscope.sop import SOP, SOPPhase, SOPStepBase, SOPStepRunState
from intake_sop import SOPDefinition, register_sop, FIELDS, OPTIONAL, SALES_FIELDS
from repurchase_sop import package_from

SOP_ID = 'first_use_other_medication'
SIGNALS = '''提取未用过本品但正在使用其他药物的事实。used_before明确没用过本品为declined，不能把没用其他药当作没用过本品。
other_medication明确目前正在用其他药为answered，明确现在没用其他药为declined；过去用过、假设、顾问话术不是当前用药事实。
medication_name记录客户正在使用的具体药名，只有“其他药/止痛药/消炎药/骨科药”不算具体药名；不清楚为unknown，拒绝提供为declined。
medication_orthopedic按明确药名及可靠用途区分：骨科相关为answered，骨科无关为declined，无法判断或多种药物用途混合为unknown。value和evidence保留对应客户连续原话，不生成分类标签充当证据。不得从骨科症状推断现用药用途。
客户已提供具体药名时同时提取medication_name和可确定的medication_orthopedic；回答药品用途时更新medication_orthopedic。当前更正优先，不将旧药用途套用到新药。
request_link=客户本轮明确索取购买链接或下单入口；同时明确数量时提取package_choice。介绍后的购买请求不能只记录为product_ack。
每项value必须是evidence中的连续原话，evidence必须是source客户消息中的连续原话，不把意图标签作为value。例如“1个疗程，给我链接”：package_choice.value="1个疗程"，request_link.value="给我链接"，不要写“索要购买链接”。
'''
REPLY_PROMPT = '''你是接待顾问，提交{text,asked_target}。严格使用projection.response_text全文，不增删或改写。asked_target必须等于projection.question_target或null；有问题时保留对应目标。仅按当前节点回复，不跨步、不重复欢迎，不暴露内部流程字段。'''
ASK_TEXT = '您现在是在用什么药呢，我帮您看看跟咱们这个会不会冲突哈'
PRODUCT_TEXT = ('咱们的恒古骨伤愈合剂，是一款骨伤科口服处方中药，彝药经典组方，主打活血益气、补肝肾、接骨续筋、消肿止痛，促进骨折愈合。'
                '\n\n同时它还能通补结合：一方面活血化瘀、快速缓解肿痛；另一方面补肝肾、强筋骨，兼顾治标止痛和固本修复。')
ORTHOPEDIC_TEXT = '这个我知道，跟咱们这个是不一样的呢，' + PRODUCT_TEXT + '\n\n可以理解是不仅治标，也治本的，更好的调养好身体'
UNRELATED_TEXT = '您这个药不是调理咱们上面说的问题的，不冲突哈\n' + PRODUCT_TEXT


def yes(facts, name):
    return facts.get(name, {}).get('status') == 'answered'


def eligible(projection):
    facts = projection.get('sales_facts', {})
    return (projection.get('control') not in ('pause', 'stop', 'handoff')
            and facts.get('used_before', {}).get('status') == 'declined'
            and yes(facts, 'other_medication') and not yes(facts, 'safety_issue'))


class MedicationState(SOPStepRunState):
    sales_facts: dict[str, Any] = Field(default_factory=dict)
    inherited_slots: dict[str, Any] = Field(default_factory=dict)
    stage: str = 'inactive'
    control: str = 'continue'
    asked: list[str] = Field(default_factory=list)
    pending_action: dict[str, Any] | None = None
    pending_question: dict[str, Any] | None = None
    deliveries: dict[str, Any] = Field(default_factory=dict)
    introduced_key: str | None = None


def medication_facts_key(facts):
    return repr((facts.get('medication_name', {}).get('value'),
                 facts.get('medication_name', {}).get('status'),
                 facts.get('medication_orthopedic', {}).get('status')))


def medication_key(state):
    return medication_facts_key(state.sales_facts)


def purchase_requested(projection, analysis):
    current = {u['field']: u for u in (analysis or {}).get('updates', [])
               if u.get('source', 'current') == 'current'}
    return (eligible(projection) and projection.get('product_introduced') is True
            and not yes(projection.get('sales_facts', {}), 'defer_purchase')
            and yes(current, 'package_choice') and yes(current, 'request_link')
            and package_from(current['package_choice']['value']) is not None)


class MedicationStep(SOPStepBase):
    state_type = MedicationState

    def __init__(self, payload):
        super().__init__('other_medication_consultation', 'Ask current medication and deliver the corresponding product introduction.')
        self.payload = payload

    def apply(self, state):
        p = self.payload
        request = p['binding']['request_id']
        if p['action'] == 'delivered':
            if request in state.deliveries:
                return
            if request != p.get('saved', {}).get('binding', {}).get('request_id') or not p.get('delivery_receipt'):
                raise ValueError('Medication delivery requires a matching receipt')
            pending = state.pending_action
            if pending and pending['request_id'] != request:
                raise ValueError('Medication pending action request mismatch')
            state.deliveries[request] = copy.deepcopy(p['delivery_receipt'])
            if pending and pending['stage'] in ('introduce_orthopedic', 'introduce_unrelated'):
                state.introduced_key = pending['medication_key']
            if state.pending_question and state.pending_question['target'] not in state.asked:
                state.asked.append(state.pending_question['target'])
            state.pending_action = state.pending_question = None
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
            destination = state.inherited_slots if update['field'] in FIELDS + OPTIONAL else state.sales_facts
            if update['field'] not in destination or update.get('source', 'current') == 'current':
                destination[update['field']] = {**update, 'request_id': request, 'through_seq': p['binding'].get('through_seq')}
        control = (p.get('analysis') or {}).get('control', 'continue')
        if control == 'resume':
            state.control = 'continue'
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
        state.pending_action = state.pending_question = None
        target = None
        facts = state.sales_facts
        if state.control in ('pause', 'stop', 'handoff'):
            state.stage = state.control
        elif yes(facts, 'safety_issue'):
            state.stage = 'safety'
        elif not eligible(dict(sales_facts=facts, control=state.control)):
            state.stage = 'inactive'
        elif facts.get('medication_name', {}).get('status') == 'declined':
            state.stage = 'wait_medication'
        elif not yes(facts, 'medication_name'):
            state.stage, target = 'ask_medication', 'medication_name'
        elif facts.get('medication_orthopedic', {}).get('status') not in ('answered', 'declined'):
            state.stage, target = 'clarify_use', 'medication_orthopedic'
        elif state.introduced_key == medication_key(state):
            state.stage = 'wait_customer'
        else:
            state.stage = 'introduce_orthopedic' if yes(facts, 'medication_orthopedic') else 'introduce_unrelated'
        if state.stage not in ('pause', 'stop', 'handoff', 'inactive', 'safety', 'wait_customer', 'wait_medication'):
            state.pending_action = dict(stage=state.stage, request_id=request, medication_key=medication_key(state))
        if target:
            state.pending_question = dict(target=target, request_id=request)

    async def reply_stream(self, inputs, state):
        self.apply(state)
        state.phase = SOPPhase.AWAITING
        if False:
            yield None


def project(run):
    state = run.steps[0]
    texts = {'ask_medication': ASK_TEXT, 'clarify_use': '您现在用的这个药，主要是治疗什么问题的呢？',
             'introduce_orthopedic': ORTHOPEDIC_TEXT, 'introduce_unrelated': UNRELATED_TEXT,
             'wait_customer': '好的，您有想了解的可以接着说。', 'wait_medication': '好的，已了解。',
             'pause': '好的，先暂停。', 'stop': '好的，收到。', 'handoff': '收到，您希望由人工继续沟通。',
             'safety': '您提到用药后不舒服，建议先请医生或药师评估当前情况。', 'inactive': '好的，已了解您的情况。'}
    return dict(phase=run.phase.value, outcome=state.stage, stage=state.stage, control=state.control,
                sales_facts=state.sales_facts, slots=state.inherited_slots, asked=state.asked,
                pending_action=state.pending_action, pending_question=state.pending_question,
                question_target=state.pending_question['target'] if state.pending_question else None,
                response_text=texts[state.stage], product_introduced=state.introduced_key is not None and state.introduced_key == medication_key(state))


def actual_question(run, target):
    state = run.steps[0]
    expected = state.pending_question['target'] if state.pending_question else None
    if target is not None and target != expected:
        raise ValueError('Medication question target mismatch')
    if target is None:
        state.pending_question = None


def validate_reply(text, projection):
    if text != projection['response_text']:
        raise ValueError('Medication reply must match configured text')


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [MedicationStep(p)]), project,
             lambda *args: None, actual_question, fields=FIELDS + OPTIONAL + SALES_FIELDS,
             optional_fields=(), analysis_prompt=SIGNALS, reply_prompt=REPLY_PROMPT))

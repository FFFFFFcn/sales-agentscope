"""Account only for observed, formally delivered advisor words.

Customer facts and advisor delivery evidence have independent source namespaces.
Missing observations leave milestones unconfirmed and never reject reply text.
The additive ledger defaults migrate old SOP state on its next native restore.
"""
import copy
import hashlib
import json
from typing import Any

from pydantic import Field
from agentscope.sop import SOPStepRunState
from price_objection_policy import PRICE_OBJECTION_LEVELS

LEDGER_VERSION = 'actual-delivery-v1'
ACTIONS = ('topic_reply', 'question', 'offer_package', 'quote_package', 'send_entry', 'send_general_entry',
           'shipping_info', 'send_usage_guide', 'receipt_reminder', 'introduce_product', 'explain_product',
           'send_doctor_intro', 'archive_ack', 'send_consultation_entry', 'explain_courses',
           'professional_assessment', 'handoff', 'acknowledge_feedback', 'price_objection',
           'discuss_budget', 'close_price_objection', 'ask_treatment', 'send_booking', 'offer_referral', 'collect_archive', 'explain_suitability', 'refund_node')
DELIVERY_PROMPT = '''delivered_advisor_messages仅含宿主提供的正式顾问消息及发送回执，不包含建议、草稿或未发送内容。
在同一次分析中分别输出updates和delivery_observations。updates及control只能依据客户原话；顾问正文不能证明客户疾病、接受套餐、下单或支付。
delivery_observations只描述顾问实际说过什么，逐条输出{message_id,seq,action,evidence,question_target,package_id}，后两项不适用则null。evidence逐字引用对应顾问正文，message_id及seq引用同一正式来源；没有实际依据就不输出。action允许：''' + ','.join(ACTIONS) + '''。
topic_reply表示实际顾问正文只作普通答疑或话题回应，没有业务确认目标；不能把普通话题的“好”当作同意旧套餐。question仅在实际正文确实询问该目标时输出question_target。offer_package是实际推荐套餐，quote_package是实际报价，send_entry是实际发出完整购买入口；只能按正文辨别，不能按intake_state.pending_action或计划阶段推断。实际报价或套餐动作的package_id必须与正文数量、金额对应。
send_general_entry为未绑定套餐的完整购买入口，shipping_info为实际物流说明；send_usage_guide仅表示正文实际提供了指南；只有收货提醒但未提供指南时输出receipt_reminder。介绍、评估、建档说明和问诊入口分别按实际正文动作输出。refund_node仅描述实际发送的退款话术节点，不能证明业务退款完成。delivery_observations=[]表示没有可确认的新交付观察。'''
DELIVERY_PROMPT += '''\n价格异议三段按实际顾问正文识别：price_objection是共情并解释现有方案价值；discuss_budget是说明一个疗程或按瓶购买以降低投入；close_price_objection是尊重客户不买并结束促购。只观察已实际发送的本段，不因pending_action或客户第几次嫌贵而推断顾问说过哪段。三段均不是客户已接受套餐的证据。'''
DELIVERY_PROMPT += '''\n同一条正式正文既说明套餐数量和金额又发送完整购买入口时，分别记录quote_package和send_entry两项交付观察，引用同一条正式消息回执及各自正文证据；不能只登记报价而漏记已发入口。'''


class DeliveryTrackedState(SOPStepRunState):
    delivery_ledger_version: str = LEDGER_VERSION
    delivery_observations: dict[str, Any] = Field(default_factory=dict)
    delivered_texts: dict[str, str] = Field(default_factory=dict)


def _receipt_id(receipt):
    return str(receipt.get('message_id', '')) if isinstance(receipt, dict) else ''


def record_delivery(state, payload):
    """A receipt proves delivery only, never the planned action or question."""
    binding = payload['binding']
    request = binding['request_id']
    if request != (payload.get('saved') or {}).get('binding', {}).get('request_id'):
        raise ValueError('Delivery does not match saved request_id')
    receipt = payload.get('delivery_receipt')
    if not _receipt_id(receipt):
        raise ValueError('Delivery requires a formal message receipt')
    for key in ('scope', 'conversation_id'):
        if receipt.get(key) is not None and receipt[key] != binding.get(key):
            raise ValueError('Delivery receipt belongs to another ' + key)
    if isinstance(state.deliveries, list):
        if request not in state.deliveries:
            state.deliveries.append(request)
        state.delivery_receipts.setdefault(request, copy.deepcopy(receipt))
    else:
        state.deliveries.setdefault(request, copy.deepcopy(receipt))
    body = payload.get('delivery_text')
    if isinstance(body, str):
        state.delivered_texts.setdefault(request, body)
    if isinstance(getattr(state, 'purchase_state', None), dict):
        from first_use_sop import FirstUseState
        purchase = FirstUseState.model_validate(state.purchase_state)
        record_delivery(purchase, payload)
        state.purchase_state = purchase.model_dump(mode='json')
        state.stage = purchase.stage


def validate_observations(raw, context, binding):
    """Project advisor observations independently from customer-fact parsing."""
    errors, observations = [], []
    if raw is None:
        return observations, errors
    if not isinstance(raw, list):
        return [], [dict(stage='delivery_observations', code='invalid_observations', message='Expected observation list')]
    rows = {}
    for row in context.get('delivered_advisor_messages', []):
        if not isinstance(row, dict):
            continue
        receipt = row.get('delivery_receipt', row.get('receipt'))
        message_id = row.get('message_id')
        body = row.get('content', row.get('text', row.get('body')))
        if (not isinstance(message_id, str) or not message_id or not isinstance(body, str)
                or not isinstance(receipt, dict) or _receipt_id(receipt) != message_id):
            continue
        source_binding = row.get('binding') or {}
        if any((source_binding.get(key) is not None and source_binding[key] != binding.get(key))
               or (receipt.get(key) is not None and receipt[key] != binding.get(key))
               for key in ('scope', 'conversation_id')):
            continue
        if row.get('role') not in (None, 'assistant', 'advisor', 'ai', 'human'):
            continue
        if row.get('status') in ('suggested', 'ready', 'generating', 'draft'):
            continue
        rows[message_id] = {**copy.deepcopy(row), 'content': body, 'delivery_receipt': copy.deepcopy(receipt)}
    for index, item in enumerate(raw):
        error = None
        if not isinstance(item, dict):
            error = 'invalid_observation'
        else:
            row = rows.get(item.get('message_id'))
            evidence = item.get('evidence')
            if row is None:
                error = 'observation_requires_formal_message'
            elif (not isinstance(evidence, str) or not evidence.strip() or evidence not in row['content']):
                error = 'observation_evidence_not_in_advisor'
            elif item.get('seq') is not None and item['seq'] != row.get('seq'):
                error = 'observation_message_seq_mismatch'
            elif item.get('action') not in ACTIONS:
                error = 'unknown_delivery_action'
            elif item['action'] == 'question' and not isinstance(item.get('question_target'), str):
                error = 'observation_question_target_missing'
            elif item['action'] in ('offer_package', 'quote_package', 'send_entry') and not isinstance(item.get('package_id'), str):
                error = 'observation_package_id_missing'
            if error is None:
                projected = {key: copy.deepcopy(item.get(key)) for key in
                             ('message_id', 'seq', 'action', 'evidence', 'question_target', 'package_id')}
                projected['source'] = row
                observations.append(projected)
        if error:
            errors.append(dict(stage='delivery_observations', code=error,
                               message='Observation ' + str(index) + ' could not be projected'))
    return observations, errors


def _has_field(state, name):
    return name in type(state).model_fields


def _set(state, name, value):
    if _has_field(state, name):
        setattr(state, name, value)


def apply_observations(state, observations, run_id, optional_fields=()):
    """Apply each receipt/evidence observation once, before current customer facts."""
    if not isinstance(state, DeliveryTrackedState):
        return
    if _has_field(state, 'purchase_state') and isinstance(state.purchase_state, dict):
        from first_use_sop import FirstUseState
        purchase = FirstUseState.model_validate(state.purchase_state)
        apply_observations(purchase, observations, run_id, optional_fields)
        state.purchase_state = purchase.model_dump(mode='json')
        if any(item.get('action') in ('send_entry', 'send_general_entry', 'send_usage_guide', 'receipt_reminder')
               and item.get('source', {}).get('sop_run_id') == run_id for item in observations):
            state.stage = purchase.stage
    for item in observations:
        source = item['source']
        source_run = source.get('sop_run_id')
        request = source.get('request_id')
        receipt = source['delivery_receipt']
        # A previous SOP's formal text is available to the model but cannot
        # consume this run's milestone or question allowance.
        receipts = state.delivery_receipts if isinstance(state.deliveries, list) else state.deliveries
        known = any(_receipt_id(value) == item['message_id'] for value in receipts.values())
        if source_run is not None and source_run != run_id:
            continue
        if source_run is None and not known:
            continue
        if request is None:
            request = next((key for key, value in receipts.items() if _receipt_id(value) == item['message_id']), item['message_id'])
        key = hashlib.sha256(json.dumps({key: item.get(key) for key in
                              ('message_id', 'action', 'evidence', 'question_target', 'package_id')},
                              ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if key in state.delivery_observations:
            continue
        action, package = item['action'], item.get('package_id')
        if action == 'question':
            target = item['question_target']
            # Question targets remain a registered business state boundary.
            from intake_sop import REGISTRY
            # All registered targets are explicit state or analysis field names.
            fields = set(name for definition in REGISTRY.values() for name in definition.fields)
            fields.update(('package_choice', 'package_acceptance', 'quote_confirmation',
                           'usage_started', 'usage_start_time', 'consultation_intent',
                           'referral_intro_ack', 'archive_complete', 'treatment_intent'))
            if target not in fields:
                continue
            if target not in state.asked:
                state.asked.append(target)
                if target in optional_fields and _has_field(state, 'optional_asked_count'):
                    state.optional_asked_count += 1
        elif action == 'offer_package':
            _set(state, 'offered_package', package)
        elif action == 'quote_package':
            _set(state, 'quoted_package', package)
        elif action == 'send_entry':
            _set(state, 'link_package', package)
            if _has_field(state, 'link_package'):
                _set(state, 'stage', 'wait_order')
        elif action == 'send_general_entry':
            _set(state, 'general_entry_delivered', True)
            if _has_field(state, 'general_entry_delivered'):
                _set(state, 'stage', 'wait_general_entry')
        elif action == 'shipping_info':
            _set(state, 'shipping_answered', True)
        elif action in ('send_usage_guide', 'receipt_reminder'):
            _set(state, 'receipt_reminder_sent', True)
            if action == 'send_usage_guide':
                _set(state, 'guide_delivered', True)
            # An older delivered guide must not overwrite a newer question or
            # a temporary answer's held purchase stage.
            if getattr(state, 'stage', None) == 'send_usage_guide':
                _set(state, 'stage', 'wait_receipt_feedback')
        elif action == 'introduce_product':
            _set(state, 'product_introduced', True)
            _set(state, 'product_overview_delivered', True)
            if (_has_field(state, 'introduced_key')
                    and state.sales_facts.get('medication_name', {}).get('status') == 'answered'
                    and state.sales_facts.get('medication_orthopedic', {}).get('status') in ('answered', 'declined')):
                from other_medication_sop import medication_key
                _set(state, 'introduced_key', medication_key(state))
        elif action == 'explain_product':
            _set(state, 'product_explained', True)
        elif action == 'send_doctor_intro':
            _set(state, 'doctor_intro_delivered', True)
        elif action == 'archive_ack':
            _set(state, 'archive_ack_delivered', True)
        elif action == 'send_consultation_entry':
            _set(state, 'entry_delivered', True)
        elif action == 'explain_courses':
            _set(state, 'course_offer_delivered', True)
            _set(state, 'course_offer_request_id', request)
        elif action == 'professional_assessment':
            _set(state, 'assessment_delivered', True)
        elif action == 'handoff':
            _set(state, 'handoff_notice_delivered', True)
        elif action == 'acknowledge_feedback':
            _set(state, 'acknowledgement_delivered', True)
        elif action == 'price_objection':
            _set(state, 'gift_package', package)
        elif action == 'ask_treatment':
            _set(state, 'treatment_asked', True)
        elif action == 'send_booking':
            _set(state, 'stage', 'complete')
            _set(state, 'progress', 'complete')
            from agentscope.sop import SOPPhase
            state.phase = SOPPhase.COMPLETED
        elif action == 'refund_node':
            # Node selection is based on a quoted, actual script; a node being
            # planned or a draft being generated never creates completion.
            from refund_sop import SCRIPTS
            for node, script in SCRIPTS.items():
                if isinstance(script, str) and script and script in source['content']:
                    if node not in state.completed_nodes:
                        state.completed_nodes.append(node)
            if _has_field(state, 'output_records'):
                state.output_records.setdefault(request, dict(message_id=item['message_id'],
                    evidence=item['evidence'], completion_basis='formal_advisor_message'))
        if action in PRICE_OBJECTION_LEVELS and _has_field(state, 'price_objection_delivered_step'):
            state.price_objection_delivered_step = max(state.price_objection_delivered_step,
                                                       PRICE_OBJECTION_LEVELS[action])
        if _has_field(state, 'delivered_stages') and action not in ('question', 'topic_reply', 'refund_node') and action not in state.delivered_stages:
            state.delivered_stages.append(action)
        state.delivery_observations[key] = {key: copy.deepcopy(value) for key, value in item.items() if key != 'source'}
        state.delivery_observations[key]['delivery_receipt'] = copy.deepcopy(receipt)
        state.delivered_texts.setdefault(request, source['content'])
        for pending_name in ('pending_question', 'pending_action'):
            if _has_field(state, pending_name) and (getattr(state, pending_name) or {}).get('request_id') == request:
                setattr(state, pending_name, None)

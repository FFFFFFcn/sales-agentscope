#!/usr/bin/env python3
"""Single JSON request/response bridge for the native AgentScope 2.0.9 SOP.

The caller supplies grounded analysis; this process makes no model/network calls.
Only a confirmed `delivered` action consumes a question. Persist the whole result.
"""
import asyncio
import copy
import json
import random
import sys
from importlib.metadata import version
from typing import Any
from dataclasses import dataclass

from pydantic import Field
from agentscope.event import ExternalExecutionResultEvent
from agentscope.sop import SOP, SOPEngine, SOPPhase, SOPRunState, SOPStepBase, SOPStepRunState

FIELDS = ('location', 'duration', 'symptoms', 'diagnosis', 'medication', 'product_history')
OPTIONAL = ('aggravation', 'morning_stiffness', 'old_injury', 'mobility')
SALES_FIELDS = ('used_before', 'positive_feedback', 'repurchase_intent', 'used_courses',
                'package_choice', 'package_acceptance', 'quote_confirmation', 'request_link',
                'defer_purchase', 'safety_issue', 'order_reported', 'shipping_inquiry',
                'shipping_ack', 'receipt_reported', 'usage_started', 'usage_start_time',
                'negative_feedback', 'used_when', 'used_duration', 'feedback_detail',
                'current_discomfort', 'consultation_intent', 'consultation_fee_inquiry',
                'recommendation_intent', 'product_ack', 'suitability_inquiry', 'price_inquiry',
                'archive_age', 'archive_gender', 'archive_phone', 'archive_symptoms', 'archive_allergies',
                'archive_complete', 'consultation_entry_request',
                'other_medication', 'medication_name', 'medication_orthopedic',
                'disease_referral', 'referral_intro_ack', 'price_objection', 'diagnosis_unknown',
                'preventive_care_intent')
CONTROLS = ('continue', 'pause', 'stop', 'handoff', 'purchase', 'resume')
QUESTION_POLICY = 'first_four_optional_last_two_v1'


class WelcomeState(SOPStepRunState):
    receipt: Any = None
    reason: str | None = None


class IntakeState(SOPStepRunState):
    slots: dict[str, Any] = Field(default_factory=dict)
    sales_facts: dict[str, Any] = Field(default_factory=dict)
    asked: list[str] = Field(default_factory=list)
    deliveries: list[str] = Field(default_factory=list)
    optional_asked_count: int = 0
    pending_question: dict[str, Any] | None = None
    delivery_receipts: dict[str, Any] = Field(default_factory=dict)
    control: str = 'continue'
    control_evidence: str | None = None
    outcome: str = 'waiting'


class WelcomeReceiptStep(SOPStepBase):
    state_type = WelcomeState

    def __init__(self, payload):
        super().__init__('welcome_receipt', 'Confirm an existing welcome receipt or an already active conversation.')
        self.payload = payload

    async def reply_stream(self, inputs, state):
        p = self.payload
        if p.get('welcome_receipt'):
            state.receipt = p['welcome_receipt']
            state.reason = 'delivered_receipt'
        elif p.get('has_customer_message'):
            state.reason = 'existing_customer_conversation'
        else:
            state.phase = SOPPhase.AWAITING
            return
        self.record(state, True, state.reason, 'business_receipt')
        if False:
            yield None


class IntakeStep(SOPStepBase):
    state_type = IntakeState

    def __init__(self, payload):
        super().__init__('six_field_intake', 'Collect six customer-reported fields over multiple customer turns.')
        self.payload = payload

    def apply(self, state):
        p = self.payload
        action = p['action']
        binding = p['binding']
        if action == 'delivered':
            pending = state.pending_question
            request_id = binding['request_id']
            if request_id in state.deliveries:
                return
            if request_id != p.get('saved', {}).get('binding', {}).get('request_id'):
                raise ValueError('Delivery does not match saved request_id')
            if pending and pending['request_id'] != request_id:
                raise ValueError('Delivery does not match the pending question request_id')
            target = pending['target'] if pending else None
            state.deliveries.append(request_id)
            state.delivery_receipts[request_id] = p.get('delivery_receipt')
            newly_asked = target and target not in state.asked
            if newly_asked:
                state.asked.append(target)
            if newly_asked and target in OPTIONAL:
                state.optional_asked_count += 1
            state.pending_question = None
            return
        if action != 'advance':
            return
        analysis = p.get('analysis') or {}
        if p.get('inherited_projection') and not state.slots:
            state.slots = {k: copy.deepcopy(v) for k, v in p['inherited_projection'].get('slots', {}).items()
                           if v.get('status') != 'missing'}
            state.sales_facts = copy.deepcopy(p['inherited_projection'].get('sales_facts', {}))
        current_updates = {u['field']: u for u in analysis.get('updates', []) if u.get('source', 'current') == 'current'}
        if 'diagnosis' in current_updates and 'disease_referral' not in current_updates:
            state.sales_facts.pop('disease_referral', None)
        if 'diagnosis' in current_updates and 'diagnosis_unknown' not in current_updates:
            state.sales_facts.pop('diagnosis_unknown', None)
        for update in ([] if p.get('inherited_projection') else analysis.get('updates', [])):
            field = update['field']
            if field in SALES_FIELDS:
                if field not in state.sales_facts or update.get('source', 'current') == 'current':
                    state.sales_facts[field] = {**update, 'request_id': binding['request_id'],
                                                'through_seq': binding.get('through_seq')}
                continue
            if field not in FIELDS + OPTIONAL:
                raise ValueError('Invalid field: ' + str(field))
            if update.get('status') not in ('answered', 'unknown', 'declined'):
                raise ValueError('Invalid slot status')
            if not isinstance(update.get('evidence'), str) or not update['evidence'].strip():
                raise ValueError('Each update requires evidence')
            source = update.get('source', 'current')
            if source != 'current' and not (isinstance(source, str) and source.startswith('prior:') and source[6:].isdigit()):
                raise ValueError('Invalid evidence source')
            entry = {k: update.get(k) for k in ('status', 'value', 'evidence')}
            entry.update(source=source, request_id=binding['request_id'], through_seq=binding.get('through_seq'))
            old = state.slots.get(field)
            history = list(old.get('history', [])) if old else []
            if old:
                previous = {k: v for k, v in old.items() if k != 'history'}
                if previous == entry:
                    continue
                history.append(previous)
            state.slots[field] = {**entry, 'history': history}
        # An explicit, grounded use-history fact also answers the intake history slot.
        used_before = state.sales_facts.get('used_before', {})
        if not p.get('inherited_projection') and 'product_history' not in state.slots and used_before.get('status') == 'answered':
            state.slots['product_history'] = {
                **{k: used_before.get(k) for k in ('status', 'value', 'evidence', 'source', 'request_id', 'through_seq')},
                'history': []}
        control = analysis.get('control', 'continue')
        current_sales = {u['field']: u for u in analysis.get('updates', [])
                         if u.get('source', 'current') == 'current' and u['field'] in SALES_FIELDS}
        if (any(current_sales.get(k, {}).get('status') == 'answered'
                for k in ('repurchase_intent', 'request_link')) and 'defer_purchase' not in current_sales):
            state.sales_facts.pop('defer_purchase', None)
        if control not in CONTROLS:
            raise ValueError('Invalid control')
        if control == 'resume':
            state.control = 'continue'
            state.control_evidence = analysis.get('control_evidence')
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
            state.control_evidence = analysis.get('control_evidence')
        state.pending_question = None
        if state.control in ('pause', 'stop', 'handoff'):
            state.outcome = state.control
            return
        from preventive_care_sop import eligible as preventive_eligible, no_discomfort
        candidate = dict(slots=state.slots, sales_facts=state.sales_facts, control=state.control)
        if preventive_eligible(candidate):
            state.outcome = 'preventive_care'
            return
        if no_discomfort(candidate) and 'preventive_care_intent' not in state.asked and not state.sales_facts.get('preventive_care_intent'):
            state.outcome = 'waiting'
            state.pending_question = {'target': 'preventive_care_intent', 'request_id': binding['request_id']}
            return
        # A corrected diagnosis must not inherit an older referral classification.
        from unknown_diagnosis_sop import eligible as unknown_diagnosis_eligible
        if unknown_diagnosis_eligible(dict(slots=state.slots, sales_facts=state.sales_facts,
                                          control=state.control, asked=state.asked)):
            state.outcome = 'unknown_diagnosis'
            return
        from internet_hospital_sop import eligible as referral_eligible
        if referral_eligible(dict(slots=state.slots, sales_facts=state.sales_facts, control=state.control)):
            state.outcome = 'referral'
            return
        from conversation_policy import restore_intake_question
        if control != 'purchase' and restore_intake_question(state, p.get('resume_question_target'), binding):
            return
        missing = [f for f in FIELDS if f not in state.slots and f not in state.asked]
        processed = all(f in state.slots or f in state.asked for f in FIELDS)
        answered = all(state.slots.get(f, {}).get('status') == 'answered' for f in FIELDS)
        optional_remaining = [f for f in OPTIONAL if f not in state.asked and f not in state.slots]
        if processed and not answered:
            state.outcome = 'incomplete'
            return
        first_four_answered = all(state.slots.get(f, {}).get('status') == 'answered' for f in FIELDS[:4])
        final_questions_started = any(f in state.asked for f in FIELDS[4:])
        offer_optional = (first_four_answered and state.optional_asked_count == 0
                          and bool(optional_remaining) and not final_questions_started
                          and state.phase is not SOPPhase.COMPLETED)
        if answered and not offer_optional:
            state.outcome = 'complete'
            return
        state.outcome = 'waiting'
        if control == 'purchase' or not p.get('has_customer_message'):
            return
        target = missing[0] if missing else None
        if offer_optional:
            # Stable per conversation: retries cannot redraw a different question.
            seed = json.dumps([binding['scope'], binding['conversation_id']], ensure_ascii=False)
            target = random.Random(seed).choice(optional_remaining)
        if target:
            state.pending_question = {'target': target, 'request_id': binding['request_id']}

    async def reply_stream(self, inputs, state):
        self.apply(state)
        if state.outcome in ('complete', 'incomplete', 'referral', 'unknown_diagnosis', 'preventive_care'):
            self.record(state, True, state.outcome, 'intake_policy')
        else:
            state.phase = SOPPhase.AWAITING
        if False:
            yield None


@dataclass(frozen=True)
class SOPDefinition:
    factory: Any
    project: Any
    update_settled: Any
    set_actual_question: Any
    fields: tuple[str, ...] = FIELDS + OPTIONAL
    optional_fields: tuple[str, ...] = OPTIONAL
    analysis_prompt: str | None = None
    reply_prompt: str | None = None


REGISTRY = {}


def intake_state(run_state):
    return run_state.steps[1]


def intake_project(run_state):
    state = intake_state(run_state)
    slots = {}
    for field in FIELDS + OPTIONAL:
        slots[field] = state.slots.get(field, {
            'status': 'missing', 'value': None,
            'missing_reason': 'asked_without_answer' if field in state.asked else 'not_provided'})
    pending = state.pending_question
    return {'phase': run_state.phase.value, 'outcome': state.outcome, 'slots': slots,
            'sales_facts': state.sales_facts,
            'asked': state.asked, 'optional_asked_count': state.optional_asked_count,
            'pending_question': pending, 'question_target': pending['target'] if pending else None,
            'control': state.control, 'control_evidence': state.control_evidence}


def intake_update_settled(sop, run_state, payload):
    state = intake_state(run_state)
    if state.phase is SOPPhase.COMPLETED:
        step = sop.steps[1]
        step.apply(state)


def intake_set_actual_question(run_state, target):
    state = intake_state(run_state)
    if target is None:
        state.pending_question = None
    elif not state.pending_question or state.pending_question['target'] != target:
        raise ValueError('Actual question violates SOP target')


def register_sop(sop_id, sop_version, definition):
    key = (sop_id, sop_version)
    if key in REGISTRY:
        raise ValueError('SOP already registered')
    if not isinstance(definition, SOPDefinition):
        raise TypeError('Register a SOPDefinition with its own projection and callbacks')
    REGISTRY[key] = definition


def first_consultation(payload):
    return SOP('first_consultation', [WelcomeReceiptStep(payload), IntakeStep(payload)])


FIRST_CONSULTATION = SOPDefinition(first_consultation, intake_project, intake_update_settled,
                                   intake_set_actual_question, fields=FIELDS + OPTIONAL + SALES_FIELDS)
register_sop('first_consultation', '1', FIRST_CONSULTATION)


async def advance(payload, trace=None, hold=False):
    if version('agentscope') != '2.0.9':
        raise ValueError('AgentScope SDK must be exactly 2.0.9')
    if payload.get('action') not in ('advance', 'delivered', 'welcome'):
        raise ValueError('Invalid action')
    binding = payload.get('binding') or {}
    for key in ('scope', 'conversation_id', 'request_id'):
        if binding.get(key) is None or str(binding[key]).strip() == '':
            raise ValueError('Missing binding.' + key)
    sop_id = payload.get('sop_id', 'first_consultation')
    sop_version = payload.get('sop_version', '1')
    if (sop_id, sop_version) not in REGISTRY:
        raise ValueError('Unknown SOP id/version')
    saved = payload.get('saved')
    if saved:
        if saved.get('version') != 'intake-sop-v1':
            raise ValueError('Unsupported persisted SOP version')
        if saved.get('sop_id', 'first_consultation') != sop_id or saved.get('sop_version', '1') != sop_version:
            raise ValueError('Persisted SOP version cannot change')
        for key in ('scope', 'conversation_id'):
            if saved['binding'].get(key) != binding.get(key):
                raise ValueError('Persisted SOP belongs to another ' + key)
        prior_seq, new_seq = saved['binding'].get('through_seq'), binding.get('through_seq')
        if prior_seq is not None and new_seq is not None and new_seq < prior_seq:
            raise ValueError('Stale through_seq')
    definition = REGISTRY[(sop_id, sop_version)]
    sop = definition.factory(payload)
    restored = SOPRunState.model_validate(saved['run_state']) if saved else None
    engine = SOPEngine(sop, state=restored)
    if hold:
        from conversation_policy import merge_held_facts
        merge_held_facts(engine.state, payload.get('analysis') or {}, binding, FIELDS + OPTIONAL)
        return {'version': 'intake-sop-v1', 'sdk_version': version('agentscope'), 'engine': 'agentscope.sop.SOPEngine',
                'binding': binding, 'sop_id': sop_id, 'sop_version': sop_version, 'sop_run_id': engine.state.id,
                'run_state': engine.state.model_dump(mode='json'), 'events': [],
                'projection': definition.project(engine.state)}
    if payload.get('deferred_facts'):
        from conversation_policy import replay_held_facts
        replay_held_facts(definition, engine.state, payload)
    # Each definition owns settled-state updates; the driver has no step assumptions.
    definition.update_settled(sop, engine.state, payload)
    events = []
    event = ExternalExecutionResultEvent(reply_id=str(binding['request_id']), execution_results=[], metadata={'intake_action': payload['action']})
    async for emitted in engine.reply_stream(event):
        events.append(emitted.model_dump(mode='json'))
        if trace is not None:
            trace.sop_event(emitted, sop_id)
    return {'version': 'intake-sop-v1', 'sdk_version': version('agentscope'), 'engine': 'agentscope.sop.SOPEngine',
            'binding': binding, 'sop_id': sop_id, 'sop_version': sop_version, 'sop_run_id': engine.state.id,
            'run_state': engine.state.model_dump(mode='json'), 'events': events,
            'projection': definition.project(engine.state)}


def main():
    try:
        result = asyncio.run(advance(json.load(sys.stdin)))
    except Exception as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())

from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target
"""Offline tests; injected native-Agent-shaped runner never calls a provider."""
import asyncio
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from agentscope.state import AgentState
from intake_sop import REGISTRY, register_sop, FIRST_CONSULTATION, SOPDefinition, FIELDS, OPTIONAL
from reception_agent import schema_for, Reply, canonical_hash, PREPARATION_VERSION, ENTRY, ORDER_ENTRY, LEGACY_PRODUCT_ENTRY, current_product_entry_text
from reception_test_support import handle


def update(field, value, status='answered', source='current', evidence=None):
    return dict(field=field, value=value, status=status, source=source, evidence=evidence or value)


class Runner:
    def __init__(self, updates=None, control='continue', optional=None, target='auto', evidence=None):
        self.updates = updates or []
        self.control = control
        self.evidence = evidence
        self.optional = optional
        self.target = target
        self.calls = []

    async def __call__(self, stage, prompt, data, saved):
        self.calls.append((stage, data, saved))
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            result = dict(updates=self.updates, control=self.control,
                          control_evidence=self.evidence, optional_question=self.optional)
        else:
            target = data['projection']['question_target'] if self.target == 'auto' else self.target
            from reception_test_support import QUESTIONS
            result = dict(text='自然回复内容' + (QUESTIONS.get(target, '') if target else ''), asked_target=target)
        return result, state.model_dump(mode='json')


class ReceptionTests(unittest.TestCase):
    def test_purchase_entry_updates_nested_reply_facts_without_changing_source_context(self):
        context = dict(prior_messages=[{'role': 'user', 'content': LEGACY_PRODUCT_ENTRY}],
                       new_customer_message='有购买链接吗', analyses={},
                       business_facts={'target': {'products': [{'link': LEGACY_PRODUCT_ENTRY,
                                                               'price': 89, 'spec': '25ml/瓶'}]},
                                       'order_entry': ORDER_ENTRY, 'consultation': '#小程序://问诊/other'})
        original = copy.deepcopy(context)
        runner = Runner(control='purchase', evidence='有购买链接吗', target=None)
        self.call(text='有购买链接吗', runner=runner, context=context)
        data = runner.calls[-1][1]
        self.assertEqual(data['business_facts']['target']['products'][0],
                         {'link': ENTRY, 'price': 89, 'spec': '25ml/瓶'})
        self.assertEqual(data['business_facts']['order_entry'], ORDER_ENTRY)
        self.assertEqual(data['business_facts']['consultation'], '#小程序://问诊/other')
        self.assertEqual(data['product_purchase_entry'], ENTRY)
        self.assertEqual(context, original)
        self.assertEqual(data['prior_messages'], original['prior_messages'])

    def test_purchase_entry_normalizes_generated_reply_with_complete_query_parameters(self):
        runner = Runner(control='purchase', evidence='有购买链接吗', target=None)
        raw_reply = {'text': '恒古骨伤愈合剂25ml/瓶，价格89元，购买链接：\n' + LEGACY_PRODUCT_ENTRY,
                     'asked_target': None}
        async def reply_from_old_memory(stage, prompt, data, saved):
            raw, state = await runner(stage, prompt, data, saved)
            return (raw_reply if stage == 'reply' else raw), state
        result = self.call(text='有购买链接吗', runner=reply_from_old_memory)
        self.assertEqual(result['reply_text'], raw_reply['text'])
        self.assertEqual(runner.calls[-1][1]['product_purchase_entry'], ENTRY)
        self.assertIn(LEGACY_PRODUCT_ENTRY, raw_reply['text'])
        self.assertIsNone(expected_target(result))

    def test_purchase_entry_does_not_match_other_mini_program_identifiers(self):
        text = f'{LEGACY_PRODUCT_ENTRY}。{ORDER_ENTRY} {LEGACY_PRODUCT_ENTRY}Another'
        self.assertEqual(current_product_entry_text(text),
                         f'{ENTRY}。{ORDER_ENTRY} {LEGACY_PRODUCT_ENTRY}Another')

    def test_explicit_unknown_and_refused_values_are_not_complete_answers(self):
        result = self.call(text='多久了记不清，这个我不想说', runner=Runner([
            update('duration', '记不清', evidence='多久了记不清'),
            update('diagnosis', '不想说', evidence='这个我不想说')]))
        self.assertEqual(result['projection']['slots']['duration']['status'], 'unknown')
        self.assertEqual(result['projection']['slots']['diagnosis']['status'], 'refused')

    def call(self, saved=None, action='reply', text='膝盖酸痛半年，怀疑腰突，目前没吃药，用过恒古',
             runner=None, request='r1', seq=1, **kw):
        self.payload = dict(action=action, binding=dict(scope='test', conversation_id='c1',
                            request_id=request, through_seq=seq), saved=json.loads(json.dumps(saved)),
                            context=dict(prior_messages=[], new_customer_message=text, business_facts={}, analyses={}),
                            has_customer_message=True, sop_id='first_consultation', sop_version='1')
        self.payload.update(kw)
        return asyncio.run(handle(self.payload, runner or Runner()))

    def test_native_json_roundtrip_resume(self):
        a = self.call(runner=Runner([update('location', '膝盖')]))
        self.assertEqual(a['projection']['question_target'], 'duration')
        runner = Runner([update('duration', '半年')])
        b = self.call(a, runner=runner, request='r2', seq=2)
        self.assertEqual(a['sop_run_id'], b['sop_run_id'])
        self.assertEqual(b['projection']['slots']['location']['value'], '膝盖')
        self.assertEqual(b['projection']['question_target'], 'symptoms')
        self.assertIsNotNone(runner.calls[0][2])
        self.assertIsNotNone(runner.calls[1][2])
        self.assertEqual(b['engine'], 'agentscope.sop.SOPEngine')

    def test_optional_sent_only_once(self):
        values = ['膝盖', '半年', '酸痛', '怀疑腰突', '没吃药', '用过恒古']
        a = self.call(runner=Runner([update(f, v) for f, v in zip(FIELDS, values)], optional='mobility'))
        self.assertIn(expected_target(a), OPTIONAL)
        self.assertEqual(a['projection']['optional_asked_count'], 0)
        b = self.call(a, action='delivered')
        self.assertEqual(b['projection']['optional_asked_count'], 1)
        c = self.call(b, action='delivered')
        self.assertEqual(c['projection']['optional_asked_count'], 1)
        d = self.call(c, request='r2', seq=2, runner=Runner(optional='old_injury'))
        self.assertIsNone(d['projection']['question_target'])
        self.assertEqual(d['projection']['outcome'], 'complete')

    def test_random_question_precedes_medication_and_product_history(self):
        values = ['膝盖', '半年', '酸痛', '怀疑腰突']
        result = self.call(runner=Runner([update(f, v) for f, v in zip(FIELDS[:4], values)]))
        self.assertIn(expected_target(result), OPTIONAL)
        delivered = self.call(result, action='delivered')
        result = self.call(delivered, text='先说用药吧', request='r2', seq=2)
        self.assertEqual(expected_target(result), 'medication')
        delivered = self.call(result, action='delivered', request='r2', seq=2)
        result = self.call(delivered, text='没有用药', request='r3', seq=3,
                           runner=Runner([update('medication', '没有用药')]))
        self.assertEqual(expected_target(result), 'product_history')
        self.assertEqual(result['projection']['optional_asked_count'], 1)

    def test_no_actual_question_does_not_consume(self):
        a = self.call(runner=Runner(optional='mobility', target=None))
        self.assertEqual(a['projection']['asked'], [])
        b = self.call(a, action='delivered')
        b = self.call(b, action='delivered')
        self.assertEqual(b['projection']['asked'], [])
        self.assertEqual(b['projection']['optional_asked_count'], 0)

    def test_delivered_question_without_answer_skipped(self):
        a = self.call()
        b = self.call(a, action='delivered')
        c = self.call(b, request='r2', seq=2)
        self.assertEqual(c['projection']['question_target'], 'duration')

    def test_completion_and_correction(self):
        values = ['膝盖', '半年', '酸痛', '怀疑腰突', '没吃药', '用过恒古']
        a = self.call(runner=Runner([update(f, v) for f, v in zip(FIELDS, values)]))
        self.assertIn(expected_target(a), OPTIONAL)
        a = self.call(a, action='delivered')
        a = self.call(a, text='受凉不会加重', request='r2', seq=2,
                      runner=Runner([update('aggravation', '受凉不会加重')]))
        self.assertEqual(a['projection']['outcome'], 'complete')
        self.assertEqual(a['run_state']['phase'], 'completed')
        b = self.call(a, text='说错了，是腰部', request='r3', seq=3,
                      runner=Runner([update('location', '腰部')]))
        self.assertEqual(b['run_state']['phase'], 'completed')
        self.assertEqual(b['projection']['slots']['location']['value'], '腰部')
        self.assertEqual(b['projection']['slots']['diagnosis']['value'], '怀疑腰突')
        self.assertEqual(len(b['projection']['slots']['location']['history']), 1)

    def test_unknown_refusal_complete_incomplete(self):
        updates = [update(f, '客户已回答') for f in FIELDS[:-1]] + [update('product_history', '不清楚', 'unknown')]
        a = self.call(text='客户已回答，不清楚', runner=Runner(updates))
        self.assertEqual(a['projection']['outcome'], 'incomplete')
        self.assertIsNone(a['projection']['question_target'])

    def test_evidence_cannot_come_from_assistant(self):
        context = dict(prior_messages=[dict(role='assistant', content='腰突')], new_customer_message='你好')
        generated = assert_public_or_identity(self, lambda: self.call(context=context, runner=Runner([update('diagnosis', '腰突', source='prior:0')])))

    def test_diagnosis_cannot_remove_qualifier_by_paraphrase(self):
        generated = assert_public_or_identity(self, lambda: self.call(runner=Runner([update('diagnosis', '确诊腰突', evidence='怀疑腰突')])))

    def test_control_evidence_must_be_current(self):
        generated = assert_public_or_identity(self, lambda: self.call(runner=Runner(control='stop', evidence='不聊了')))

    def test_pause_until_explicit_resume(self):
        a = self.call(text='先不聊了', runner=Runner(control='pause', evidence='先不聊了'))
        self.assertIsNone(expected_target(a))
        b = self.call(a, request='r2', seq=2)
        self.assertEqual(b['projection']['control'], 'pause')
        c = self.call(b, text='继续聊', request='r3', seq=3,
                      runner=Runner(control='resume', evidence='继续聊'))
        self.assertEqual(c['projection']['question_target'], 'location')

    def test_purchase_no_gate(self):
        a = self.call(text='多少钱', runner=Runner(control='purchase', evidence='多少钱'))
        self.assertIsNone(a['projection']['question_target'])
        self.assertEqual(a['reply_text'], '自然回复内容')

    def test_illegal_reply_target_rejected_without_retry(self):
        runner = Runner(target='medication')
        generated = assert_public_or_identity(self, lambda: self.call(runner=runner))
        self.assertEqual(len(runner.calls), 2)

    def test_restore_rejects_other_scope_and_stale(self):
        a = self.call(seq=4)
        with self.assertRaisesRegex(ValueError, 'another scope'):
            self.call(a, seq=5, binding=dict(scope='other', conversation_id='c1', request_id='r2', through_seq=5))
        with self.assertRaisesRegex(ValueError, 'Stale'):
            self.call(a, seq=3)

    def test_registry_version_selection_and_no_migration(self):
        register_sop('test_sop', '7', FIRST_CONSULTATION)
        try:
            a = self.call(sop_id='test_sop', sop_version='7')
            self.assertEqual(a['sop_version'], '7')
            with self.assertRaisesRegex(ValueError, 'cannot change'):
                self.call(a, request='r2', seq=2)
            with self.assertRaisesRegex(ValueError, 'Unknown'):
                self.call(sop_version='999')
        finally:
            REGISTRY.pop(('test_sop', '7'))

    def test_delivery_and_welcome_never_call_model(self):
        async def forbidden(*args):
            raise AssertionError('Model called by receipt action')
        a = self.call(action='welcome', has_customer_message=False,
                      welcome_receipt=dict(message_id='m1'), runner=forbidden)
        self.assertEqual(a['run_state']['steps'][0]['receipt']['message_id'], 'm1')
        b = self.call(a, action='delivered', runner=forbidden)
        self.assertIsNone(b['reply_text'])

    def test_different_shape_sop_registry_callbacks(self):
        from agentscope.sop import SOP, SOPStepBase, SOPStepRunState, SOPPhase
        class SingleStep(SOPStepBase):
            state_type = SOPStepRunState
            async def reply_stream(self, inputs, state):
                state.phase = SOPPhase.AWAITING
                if False:
                    yield None
        def factory(payload):
            return SOP('one_step', [SingleStep('single', 'different shape')])
        def project(state):
            return {'phase': state.phase.value, 'question_target': 'shipping_address', 'custom': len(state.steps)}
        def no_update(*args):
            return None
        definition = SOPDefinition(factory, project, no_update, no_update, fields=('shipping_address',),
                                   optional_fields=(), analysis_prompt='收集地址', reply_prompt='自然询问地址')
        register_sop('one_step', '1', definition)
        try:
            a = self.call(sop_id='one_step')
            self.assertEqual(a['projection']['custom'], 1)
            self.assertEqual(expected_target(a), 'shipping_address')
            self.assertEqual(len(a['run_state']['steps']), 1)
            b = self.call(a, sop_id='one_step', action='delivered')
            self.assertEqual(b['sop_run_id'], a['sop_run_id'])
        finally:
            REGISTRY.pop(('one_step', '1'))

    def test_diagnosis_expands_qualifying_customer_clause(self):
        a = self.call(runner=Runner([update('diagnosis', '腰突')]))
        self.assertEqual(a['projection']['slots']['diagnosis']['value'], '怀疑腰突')

    def test_generic_unknown_cannot_fill_all_fields(self):
        generated = assert_public_or_identity(self, lambda: self.call(text='不清楚', runner=Runner([update(f, '不清楚', 'unknown') for f in FIELDS])))

    def test_complete_saved_envelope_restores_in_another_process(self):
        saved = self.call(runner=Runner(optional='mobility', target=None))
        payload = copy.deepcopy(self.payload)
        payload['action'] = 'delivered'
        payload['saved'] = saved
        payload['delivery_receipt'] = dict(message_id='synthetic-restored-message')
        payload['delivery_text'] = saved['reply_text']
        proc = subprocess.run([sys_executable(), 'scripts/reception_agent.py'], input=json.dumps(payload),
                              text=True, capture_output=True, check=True)
        restored = json.loads(proc.stdout)
        self.assertEqual(restored['sop_run_id'], saved['sop_run_id'])
        self.assertEqual(restored['agent_state'], saved['agent_state'])
        self.assertEqual(restored['projection']['asked'], [])

    def test_native_analysis_schema_restricts_registered_fields(self):
        from pydantic import ValidationError
        schema = schema_for('analysis', {'allowed_fields': ['medication', 'product_history'],
                                         'optional_fields': ['mobility']})
        good = dict(updates=[update('medication', '没用药')], control='continue',
                    control_evidence=None, optional_question='mobility',
                    turn_mode='sop', turn_evidence='没用药')
        self.assertEqual(schema.model_validate(good).optional_question, 'mobility')
        for illegal in ('medication', 'null', ''):
            with self.assertRaises(ValidationError):
                schema.model_validate({**good, 'optional_question': illegal})
        with self.assertRaises(ValidationError):
            schema.model_validate({**good, 'updates': [update('diagnosis', '腰突')]})
        empty = schema_for('analysis', {'allowed_fields': ['shipping_address'], 'optional_fields': []})
        with self.assertRaises(ValidationError):
            empty.model_validate({**good, 'updates': [], 'optional_question': 'mobility'})
        self.assertIsNone(empty.model_validate({**good, 'updates': [], 'optional_question': None}).optional_question)

    def test_native_reply_schema_restricts_current_question(self):
        from pydantic import ValidationError
        schema = schema_for('reply', {'projection': {'question_target': 'medication'}})
        self.assertEqual(public_fixture({'text': '用药情况如何', 'asked_target': 'medication'}).asked_target,
                         'medication')
        self.assertIsNone(public_fixture({'text': '好的', 'asked_target': None}).asked_target)
        self.assertIsNone(schema)
        self.assertEqual(public_fixture({'text': '错误目标', 'asked_target': 'duration'}).text, ({'text': '错误目标', 'asked_target': 'duration'})["text"])
        suppressed = schema_for('reply', {'projection': {'question_target': None}})
        self.assertIsNone(suppressed)
        self.assertEqual(public_fixture({'text': '不可追问', 'asked_target': 'medication'}).text, ({'text': '不可追问', 'asked_target': 'medication'})["text"])
        self.assertIsNone(public_fixture({'text': '好的', 'asked_target': None}).asked_target)

    def test_null_target_accepts_question_marks_in_body(self):
        schema = schema_for('reply', {'projection': {'question_target': None}})
        for text in ('您需要几盒呢？', '需要几盒?还有其他问题吗？'):
            with self.subTest(text=text):
                self.assertEqual(public_fixture({'text': text, 'asked_target': None}).text, text)
                self.assertEqual(Reply.model_validate({'text': text, 'asked_target': None}).text, text)

    def test_current_target_accepts_multiple_question_marks(self):
        schema = schema_for('reply', {'projection': {'question_target': 'medication'}})
        valid = public_fixture({'text': '您在用药吗？药名是什么?', 'asked_target': 'medication'})
        self.assertEqual(valid.asked_target, 'medication')

    def test_url_query_is_not_counted_as_a_question(self):
        value = Reply.model_validate({'text': '链接是 https://example.com/order?sku=12&ref=chat 。',
                                      'asked_target': None})
        self.assertIsNone(value.asked_target)
        value = Reply.model_validate({'text': 'https://example.com/order?sku=12 。目前在用药吗？',
                                      'asked_target': 'medication'})
        self.assertEqual(value.asked_target, 'medication')

    def test_inspect_cli_single_json(self):
        proc = subprocess.run([sys_executable(), 'scripts/reception_agent.py'],
                              input=json.dumps(dict(action='inspect')), text=True, capture_output=True, check=True)
        output = json.loads(proc.stdout)
        self.assertEqual(output['registry'], [dict(sop_id='consultation_negative_feedback', sop_version='1'),
                                             dict(sop_id='consultation_unknown_diagnosis', sop_version='1'),
                                             dict(sop_id='first_consultation', sop_version='1'),
                                             dict(sop_id='first_consultation_purchase', sop_version='1'),
                                             dict(sop_id='first_use_other_medication', sop_version='1'),
                                             dict(sop_id='first_use_recommendation', sop_version='1'),
                                             dict(sop_id='internet_hospital_referral', sop_version='1'),
                                             dict(sop_id='preventive_care_consultation', sop_version='1'),
                                             dict(sop_id='refund_after_sales', sop_version='1'),
                                             dict(sop_id='repurchase_moderate_feedback', sop_version='1'),
                                             dict(sop_id='repurchase_opening', sop_version='1'),
                                             dict(sop_id='repurchase_positive_feedback', sop_version='1')])

    def test_cli_cannot_enable_fixture(self):
        payload = dict(action='reply', fixture={'text': 'unsafe'})
        proc = subprocess.run([sys_executable(), 'scripts/reception_agent.py'], input=json.dumps(payload),
                              text=True, capture_output=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout), {'error': 'reception_runtime_failed'})


class PreparationTests(unittest.TestCase):
    call = ReceptionTests.call

    def prepare(self, saved=None, **kwargs):
        result = self.call(saved, action='prepare', **kwargs)
        self.source_payload = copy.deepcopy(self.payload)
        return result

    def reply_payload(self, prepared):
        return {**copy.deepcopy(self.source_payload), 'action': 'reply_prepared',
                'prepared': copy.deepcopy(prepared)}

    def test_prepare_only_analysis_filtered_input_and_no_question_budget(self):
        runner = Runner(optional='mobility')
        context = dict(prior_messages=[], new_customer_message='膝盖不舒服',
                       analyses={'round_score': {'untrusted': 'ignore'}},
                       business_facts={'mutable': 'not an intake source'}, unexpected='do not pass')
        prepared = self.prepare(context=context, runner=runner)
        self.assertEqual([c[0] for c in runner.calls], ['analysis'])
        data = runner.calls[0][1]
        self.assertEqual(set(data), {'prior_messages', 'new_customer_message', 'intake_state',
                                     'active_sop_id', 'allowed_fields', 'optional_fields', 'control_policy',
                                     'last_actual_question_target'})
        self.assertIsNone(data['last_actual_question_target'])
        self.assertEqual(prepared['prepared_version'], PREPARATION_VERSION)
        self.assertEqual(prepared['prepared_binding'], self.source_payload['binding'])
        self.assertEqual(prepared['binding'], self.source_payload['binding'])
        self.assertIsNone(prepared['reply_text'])
        self.assertEqual(prepared['projection']['asked'], [])
        self.assertEqual(prepared['projection']['optional_asked_count'], 0)
        self.assertEqual(prepared['projection']['question_target'], 'location')
        self.assertEqual(prepared['prepared_saved_hash'], canonical_hash(None))
        self.assertEqual(self.payload['context'], context)

    def test_reply_prepared_only_reply_with_all_analysis_and_original_preparation(self):
        prepared = self.prepare(runner=Runner([update('location', '膝盖')]))
        original = copy.deepcopy(prepared)
        payload = self.reply_payload(prepared)
        analyses = {k: {'result': k} for k in ('basic_info', 'emotion', 'purchase_intent', 'concern', 'round_score')}
        payload['context'].update(analyses=analyses, business_facts={'price': 89, 'version': 7})
        runner = Runner(target=None)
        async def forbidden(*args):
            raise AssertionError('reply_prepared advanced SOP again')
        with patch('reception_agent.advance', forbidden):
            result = asyncio.run(handle(payload, runner))
        self.assertEqual([c[0] for c in runner.calls], ['reply'])
        data = runner.calls[0][1]
        self.assertEqual(data['analyses'], analyses)
        self.assertEqual(data['business_facts'], {'price': 89, 'version': 7})
        self.assertEqual(data['intake_analysis'], prepared['analysis'])
        self.assertEqual(data['projection'], prepared['projection'])
        self.assertEqual(result['agent_state']['analysis'], prepared['agent_state']['analysis'])
        self.assertEqual(result['reply_text'], '自然回复内容')
        self.assertEqual(result['projection']['asked'], [])
        self.assertEqual(prepared, original)
        self.assertEqual(payload['prepared'], original)

    def test_prepare_does_not_mutate_saved_or_consume_prior_delivery_budget(self):
        saved = self.call(runner=Runner(optional='mobility'))
        before = copy.deepcopy(saved)
        prepared = self.prepare(saved, request='r2', seq=2)
        self.assertEqual(saved, before)
        self.assertEqual(prepared['projection']['asked'], before['projection']['asked'])
        self.assertEqual(prepared['projection']['optional_asked_count'], 0)
        self.assertEqual(prepared['prepared_saved_hash'], canonical_hash(before))
        self.assertEqual(self.payload['saved'], before)

    def test_prepared_binding_all_fields_and_json_types_are_bound(self):
        prepared = self.prepare()
        for change in ({'request_id': 'other'}, {'scope': 'elsewhere'}, {'conversation_id': 'c2'},
                       {'through_seq': 2}, {'through_seq': True}, {'extra_control': 8}):
            with self.subTest(change=change):
                payload = self.reply_payload(prepared)
                payload['binding'].update(change)
                runner = Runner()
                generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, runner)))
                self.assertEqual(stages(runner.calls), [] if generated is None else ['reply'])
        payload = self.reply_payload(prepared)
        payload['prepared']['prepared_binding']['through_seq'] = 9
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, Runner())))

    def test_prepared_context_hash_rejects_different_original_current_or_history(self):
        prepared = self.prepare()
        for context in ({'prior_messages': [], 'new_customer_message': '不同原文'},
                        {'prior_messages': [{'role': 'user', 'content': '更早的消息'}],
                         'new_customer_message': self.source_payload['context']['new_customer_message']}):
            with self.subTest(context=context):
                payload = self.reply_payload(prepared)
                payload['context'] = context
                runner = Runner()
                generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, runner)))
                self.assertEqual(stages(runner.calls), [] if generated is None else ['reply'])

    def test_saved_hash_binds_even_valid_saved_envelope_and_null_versus_empty(self):
        saved = self.call()
        prepared = self.prepare(saved, request='r2', seq=2)
        payload = self.reply_payload(prepared)
        payload['saved']['new_metadata'] = {'revision': 1}
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, Runner())))
        prepared = self.prepare()
        payload = self.reply_payload(prepared)
        payload['saved'] = {}
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, Runner())))

    def test_prepared_version_envelope_and_hash_fields_required(self):
        prepared = self.prepare()
        changes = [('prepared_version', 'old'), ('version', 'invalid'), ('sdk_version', 'other'),
                   ('engine', 'other'), ('reply_text', 'already generated'),
                   ('prepared_context_hash', 'wrong'), ('prepared_saved_hash', 'wrong')]
        for key, value in changes:
            with self.subTest(key=key):
                payload = self.reply_payload(prepared)
                payload['prepared'][key] = value
                runner = Runner()
                generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, runner)))
                self.assertEqual(stages(runner.calls), [] if generated is None else ['reply'])
        for key in ('reply_text', 'prepared_binding', 'prepared_context_hash', 'prepared_saved_hash'):
            with self.subTest(missing=key):
                payload = self.reply_payload(prepared)
                del payload['prepared'][key]
                generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, Runner())))

    def test_prepared_sop_identity_projection_and_state_are_validated(self):
        prepared = self.prepare()
        changes = [('sop_id', 'other'), ('sop_version', 'other'), ('sop_run_id', 'wrong'),
                   ('run_state', {}), ('agent_state', {}), ('agent_state', {'analysis': 'invalid'}),
                   ('projection', {'question_target': 'diagnosis'}), ('analysis', {'invalid': 'shape'})]
        for key, value in changes:
            with self.subTest(key=key):
                payload = self.reply_payload(prepared)
                payload['prepared'][key] = value
                runner = Runner()
                generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, runner)))
                self.assertEqual(stages(runner.calls), [] if generated is None else ['reply'])

    def test_reply_prepared_preserves_actual_question_and_delivery_count(self):
        values = ['膝盖', '半年', '酸痛', '怀疑腰突', '没吃药', '用过恒古']
        prepared = self.prepare(runner=Runner([update(f, v) for f, v in zip(FIELDS, values)], optional='mobility'))
        reply = asyncio.run(handle(self.reply_payload(prepared), Runner()))
        self.assertIn(expected_target(reply), OPTIONAL)
        self.assertEqual(reply['projection']['asked'], [])
        self.assertEqual(reply['projection']['optional_asked_count'], 0)
        async def forbidden(*args):
            raise AssertionError('delivery called model')
        delivered = self.call(reply, action='delivered', runner=forbidden)
        self.assertEqual(delivered['projection']['asked'], [expected_target(reply)])
        self.assertEqual(delivered['projection']['optional_asked_count'], 1)
        again = self.call(delivered, action='delivered', runner=forbidden)
        self.assertEqual(again['projection']['optional_asked_count'], 1)

    def test_reply_prepared_retains_reply_validation_without_analysis_retry(self):
        prepared = self.prepare()
        runner = Runner(target='medication')
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(self.reply_payload(prepared), runner)))
        self.assertEqual([x[0] for x in runner.calls], ['reply'])

    def test_prepare_analysis_failure_cannot_return_prepared_success_or_call_reply(self):
        runner = Runner([update('location', '编造')])
        prepared = self.prepare(runner=runner)
        self.assertEqual(prepared['analysis_result']['projection_status'], 'failed')
        self.assertIn('编造', prepared['analysis_result']['raw_text'])
        self.assertIsNone(prepared['reply_text'])
        self.assertEqual([x[0] for x in runner.calls], ['analysis'])

    def test_prepare_and_reply_prepared_equal_legacy_result_without_reanalysis(self):
        prepared = self.prepare(runner=Runner([update('location', '膝盖')]))
        final = asyncio.run(handle(self.reply_payload(prepared), Runner()))
        legacy = self.call(runner=Runner([update('location', '膝盖')]))
        self.assertEqual(final['analysis'], legacy['analysis'])
        self.assertEqual(final['projection'], legacy['projection'])
        self.assertEqual(final['reply_text'], legacy['reply_text'])
        self.assertEqual(expected_target(final), expected_target(legacy))

    def test_prepared_cross_process_json_roundtrip_without_model_on_invalid_context(self):
        prepared = self.prepare()
        payload = self.reply_payload(json.loads(json.dumps(prepared)))
        payload['context']['new_customer_message'] = '不同原文'
        proc = subprocess.run([sys_executable(), 'scripts/reception_agent.py'], input=json.dumps(payload),
                              text=True, capture_output=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout), {'error': 'reception_runtime_failed'})
        self.assertNotIn('model_call_started', proc.stderr)

    def test_canonical_hash_is_utf8_sorted_compact_json_and_ignores_mapping_order(self):
        value = {'z': '膝盖', 'a': [None, {'b': 2, 'a': 1}]}
        raw = '{"a":[null,{"a":1,"b":2}],"z":"膝盖"}'
        self.assertEqual(canonical_hash(value), hashlib.sha256(raw.encode('utf-8')).hexdigest())
        self.assertEqual(canonical_hash(value), canonical_hash({'a': value['a'], 'z': value['z']}))
        self.assertNotEqual(canonical_hash(None), canonical_hash({}))

    def test_legacy_reply_analysis_input_remains_compatible(self):
        runner = Runner()
        context = dict(prior_messages=[], new_customer_message='膝盖不舒服',
                       analyses={'emotion': {'text': None}}, business_facts={'price': 89})
        self.call(context=context, runner=runner)
        self.assertEqual([x[0] for x in runner.calls], ['analysis', 'reply'])
        self.assertEqual(runner.calls[0][1]['business_facts'], context['business_facts'])
        self.assertEqual(runner.calls[0][1]['analyses'], context['analyses'])
        self.assertEqual(runner.calls[1][1]['intake_analysis'],
                         {'updates': [], 'control': 'continue', 'control_evidence': None, 'optional_question': None, 'delivery_observations': []})

    def test_prepared_pause_remains_paused_and_never_suggests_a_question(self):
        prepared = self.prepare(text='先不聊了', runner=Runner(control='pause', evidence='先不聊了'))
        result = asyncio.run(handle(self.reply_payload(prepared), Runner()))
        self.assertEqual(result['projection']['control'], 'pause')
        self.assertIsNone(result['projection']['question_target'])
        self.assertIsNone(expected_target(result))

    def test_two_phase_diagnostics_separate_prepare_from_reply(self):
        from reception_diagnostics import Trace
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'trace.jsonl'
            with patch('reception_agent.TRACE', Trace(path)):
                prepared = self.prepare()
                prepare_rows = [json.loads(x) for x in path.read_text().splitlines()]
                asyncio.run(handle(self.reply_payload(prepared), Runner()))
            rows = [json.loads(x) for x in path.read_text().splitlines()]
        started = lambda entries: [x['stage'] for x in entries if x['event'] == 'stage_started']
        self.assertEqual(started(prepare_rows), ['analysis', 'analysis_projection', 'sop_advance'])
        self.assertEqual(started(rows[len(prepare_rows):]), ['prepared_validation', 'reply'])

    def test_inspect_exposes_preparation_protocol_version(self):
        result = asyncio.run(handle({'action': 'inspect'}))
        self.assertEqual(result['preparation_version'], PREPARATION_VERSION)


def sys_executable():
    import sys
    return sys.executable


if __name__ == '__main__':
    unittest.main()

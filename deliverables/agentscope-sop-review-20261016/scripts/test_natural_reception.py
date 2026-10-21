"""Natural detours through the native SOP engine with injected model boundaries.

All customers, messages and delivery receipts are synthetic. No provider or business
API is called by this suite.
"""
import asyncio
import copy
import json
import unittest
from unittest.mock import patch

from agentscope.state import AgentState

import test_consultation_purchase_sop as purchase_fixtures
import test_negative_transition as negative_fixtures
import test_repurchase_sop as repurchase_fixtures
from intake_sop import FIELDS
from test_reception_agent import update
from reception_agent import handle


class RoutingRunner:
    def __init__(self, updates=(), control='continue', mode='sop', text=None,
                 turn_evidence=None):
        self.updates = list(updates)
        self.control = control
        self.mode = mode
        self.text = text
        self.turn_evidence = turn_evidence
        self.calls = []

    async def __call__(self, stage, prompt, data, saved):
        self.calls.append((stage, prompt, copy.deepcopy(data), copy.deepcopy(saved)))
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            result = dict(updates=self.updates, control=self.control,
                          control_evidence=(data['new_customer_message']
                                            if self.control != 'continue' else None),
                          optional_question=None)
            if self.mode is not None:
                result.update(turn_mode=self.mode,
                              turn_evidence=(self.turn_evidence if self.turn_evidence is not None
                                             else data['new_customer_message']))
        else:
            natural = data.get('conversation_mode') == 'natural'
            projection = data['projection']
            result = dict(text=self.text or ('最近确实忙得顾不上自己了。' if natural
                                             else projection.get('response_text', '收到。')),
                          asked_target=None if natural else projection['question_target'])
        return result, state.model_dump(mode='json')


class NaturalReceptionTests(unittest.TestCase):
    def command(self, saved=None, updates=(), text=None, action='reply', **extra):
        self.seq = getattr(self, 'seq', 0) + (action != 'delivered')
        current = text if text is not None else '，'.join(u['value'] for u in updates) or '收到'
        binding = (copy.deepcopy(saved['binding']) if action == 'delivered' else
                   dict(scope='natural-synthetic', conversation_id='natural-c1',
                        request_id=f'n{self.seq}', through_seq=self.seq))
        payload = dict(action=action, binding=binding, saved=copy.deepcopy(saved),
                       sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                       has_customer_message=True,
                       context=dict(prior_messages=[], new_customer_message=current,
                                    business_facts={}, analyses={}))
        if action == 'delivered':
            payload['delivery_receipt'] = dict(message_id=f'synthetic-{binding["request_id"]}',
                                               seq=self.seq + 100)
        payload.update(extra)
        return payload

    def call(self, saved=None, updates=(), text=None, action='reply', control='continue',
             mode='sop', reply_text=None, runner=None, **extra):
        payload = self.command(saved, updates, text, action, **extra)
        self.payload = copy.deepcopy(payload)
        self.runner = runner or RoutingRunner(updates, control, mode, reply_text)
        return asyncio.run(handle(payload, self.runner))

    def delivered(self, saved):
        async def forbidden(*args):
            raise AssertionError('A delivery action must not call a model')
        return self.call(saved, action='delivered', runner=forbidden)

    def waiting_duration(self):
        result = self.call(updates=[update('location', '膝盖')])
        self.assertEqual(result['projection']['question_target'], 'duration')
        return self.delivered(result)

    def detour(self, saved, text='最近工作很忙', **extra):
        return self.call(saved, text=text, mode='natural', **extra)

    def test_three_delivered_detours_hold_duration_until_explicit_resume_and_answer(self):
        initial = self.waiting_duration()
        asked = copy.deepcopy(initial['projection']['asked'])
        optional_count = initial['projection']['optional_asked_count']
        current = initial
        for index, text in enumerate(('最近工作很忙', '这周还要加班', '周末想去散步'), 1):
            current = self.detour(json.loads(json.dumps(current)), text)
            self.assertEqual(current['conversation_state'], dict(mode='natural', held_question='duration'))
            self.assertEqual(current['sop_run_id'], initial['sop_run_id'])
            self.assertEqual(current['run_state']['phase'], initial['run_state']['phase'])
            self.assertIsNone(current['projection']['pending_question'])
            self.assertIsNone(current['asked_target'])
            self.assertEqual(current['projection']['asked'], asked)
            self.assertEqual(current['projection']['optional_asked_count'], optional_count)
            self.assertEqual(current['projection']['slots']['duration']['status'], 'missing')
            before_delivery = copy.deepcopy(current['run_state'])
            current = self.delivered(current)
            self.assertEqual(current['run_state'], before_delivery)
            self.assertEqual(len(current['natural_deliveries']), index)
            duplicate = self.delivered(current)
            self.assertEqual(duplicate['run_state'], current['run_state'])
            self.assertEqual(duplicate['natural_deliveries'], current['natural_deliveries'])
        resumed = self.call(current, text='继续刚才的问题', control='resume')
        self.assertEqual(resumed['conversation_state']['mode'], 'sop')
        self.assertEqual(resumed['asked_target'], 'duration')
        self.assertEqual(resumed['projection']['asked'], asked)
        resumed = self.delivered(resumed)
        self.assertEqual(resumed['projection']['asked'], asked)
        answered = self.call(resumed, updates=[update('duration', '半年')])
        self.assertEqual(answered['projection']['slots']['duration']['value'], '半年')
        self.assertEqual(answered['asked_target'], 'symptoms')
        self.assertEqual(answered['sop_run_id'], initial['sop_run_id'])

    def test_answer_to_held_duration_resumes_without_extra_resume_message(self):
        current = self.delivered(self.detour(self.waiting_duration()))
        answered = self.call(current, text='你刚问多久，差不多半年了',
                             updates=[update('duration', '半年')])
        self.assertEqual(answered['conversation_state']['mode'], 'sop')
        self.assertEqual(answered['projection']['slots']['duration']['value'], '半年')
        self.assertEqual(answered['asked_target'], 'symptoms')

    def test_negative_feedback_resumes_delivered_used_when_without_skipping_it(self):
        fixtures = negative_fixtures.NegativeTransitionTests()
        original = self.call(updates=fixtures.completed_updates() + fixtures.negative_updates())
        self.assertEqual(original['sop_id'], 'consultation_negative_feedback')
        self.assertEqual(original['projection']['stage'], 'collect_used_when')
        original = self.delivered(original)
        self.assertEqual(original['projection']['asked'], ['used_when'])
        held = self.delivered(self.detour(original, '今天工作有点忙'))
        self.assertEqual(held['conversation_state']['held_question'], 'used_when')
        resumed = self.call(held, text='继续刚才那个问题', control='resume')
        self.assertEqual(resumed['sop_run_id'], original['sop_run_id'])
        self.assertEqual(resumed['projection']['stage'], 'collect_used_when')
        self.assertEqual(resumed['projection']['question_target'], 'used_when')
        self.assertEqual(resumed['projection']['pending_question']['request_id'],
                         resumed['binding']['request_id'])
        delivered = self.delivered(resumed)
        self.assertEqual(delivered['projection']['asked'], ['used_when'])
        answered = self.call(delivered, updates=[update('used_when', '去年')])
        self.assertEqual(answered['projection']['sales_facts']['used_when']['value'], '去年')
        self.assertEqual(answered['projection']['question_target'], 'used_duration')

    def test_price_only_message_after_detour_does_not_restore_intake_question(self):
        original = self.waiting_duration()
        held = self.delivered(self.detour(original))
        price = self.call(held, text='先问下多少钱', control='purchase',
                          updates=[update('price_inquiry', '多少钱')])
        self.assertEqual(price['sop_run_id'], original['sop_run_id'])
        self.assertEqual(price['conversation_state']['mode'], 'sop')
        self.assertEqual(price['projection']['control'], 'purchase')
        self.assertIsNone(price['projection']['pending_question'])
        self.assertIsNone(price['projection']['question_target'])
        self.assertIsNone(price['asked_target'])
        self.assertEqual(price['projection']['slots']['duration']['status'], 'missing')
        self.assertEqual(price['projection']['asked'], original['projection']['asked'])

    def test_resumed_optional_question_does_not_consume_second_random_question(self):
        values = ['膝盖', '半年', '酸痛', '没有确诊']
        result = self.call(updates=[update(field, value) for field, value in zip(FIELDS[:4], values)])
        target = result['asked_target']
        initial = self.delivered(result)
        self.assertEqual(initial['projection']['optional_asked_count'], 1)
        held = self.delivered(self.detour(initial))
        resumed = self.call(held, text='继续问刚才那个问题', control='resume')
        self.assertEqual(resumed['asked_target'], target)
        delivered = self.delivered(resumed)
        self.assertEqual(delivered['projection']['optional_asked_count'], 1)
        self.assertEqual(delivered['projection']['asked'].count(target), 1)

    def test_prepare_and_reply_prepared_match_direct_reply_without_advancing_again(self):
        saved = self.waiting_duration()
        prepared = self.detour(saved, action='prepare')
        source = copy.deepcopy(self.payload)
        original_prepared = copy.deepcopy(prepared)
        self.assertIsNone(prepared['reply_text'])
        self.assertEqual([c[0] for c in self.runner.calls], ['analysis'])
        command = dict(copy.deepcopy(source), action='reply_prepared', prepared=copy.deepcopy(prepared))
        reply_runner = RoutingRunner(mode='natural')
        with patch('reception_agent.advance', side_effect=AssertionError('reply_prepared advanced SOP')):
            joined = asyncio.run(handle(command, reply_runner))
        direct = asyncio.run(handle(dict(copy.deepcopy(source), action='reply'), RoutingRunner(mode='natural')))
        for key in ('sop_run_id', 'run_state', 'projection', 'analysis', 'conversation_state',
                    'reply_text', 'asked_target'):
            self.assertEqual(joined[key], direct[key], key)
        self.assertEqual([c[0] for c in reply_runner.calls], ['reply'])
        self.assertEqual(prepared, original_prepared)
        model_input = reply_runner.calls[0][2]
        self.assertEqual(model_input['conversation_mode'], 'natural')
        self.assertIsNone(model_input['projection']['question_target'])
        for key in ('stage', 'response_text', 'pending_action', 'pending_question'):
            self.assertNotIn(key, model_input['projection'])

    def test_prepared_rejects_changed_context_saved_state_mode_and_held_target(self):
        saved = self.waiting_duration()
        prepared = self.detour(saved, action='prepare')
        original = dict(copy.deepcopy(self.payload), action='reply_prepared', prepared=prepared)
        for changed in ('context', 'saved', 'mode', 'held_question'):
            with self.subTest(changed=changed):
                command = copy.deepcopy(original)
                if changed == 'context':
                    command['context']['new_customer_message'] = '这不是准备时的消息'
                elif changed == 'saved':
                    command['saved']['projection']['control'] = 'pause'
                elif changed == 'mode':
                    command['prepared']['conversation_state']['mode'] = 'sop'
                else:
                    command['prepared']['conversation_state']['held_question'] = 'diagnosis'
                runner = RoutingRunner(mode='natural')
                with self.assertRaises(ValueError):
                    asyncio.run(handle(command, runner))
                self.assertEqual(runner.calls, [])

    def test_natural_reply_does_not_confirm_pending_quote_or_product_introduction(self):
        for signal, stage, milestone in (('price_inquiry', 'quote_package', 'quoted_package'),
                                         ('recommendation_intent', 'introduce_product', 'product_introduced')):
            with self.subTest(stage=stage):
                original = purchase_fixtures.ConsultationPurchaseTests.enter(self, signal=signal)
                self.assertEqual(original['projection']['stage'], stage)
                milestone_before = original['projection'][milestone]
                self.assertFalse(milestone_before)
                natural = self.detour(original)
                self.assertEqual(natural['sop_run_id'], original['sop_run_id'])
                self.assertEqual(natural['projection']['stage'], stage)
                self.assertIsNone(natural['projection']['pending_action'])
                self.assertIsNone(natural['projection']['pending_question'])
                self.assertEqual(natural['projection'][milestone], milestone_before)
                delivered = self.delivered(natural)
                self.assertEqual(delivered['projection'][milestone], milestone_before)
                self.assertEqual(delivered['projection']['stage'], stage)
                self.assertEqual(delivered['run_state'], natural['run_state'])

    def test_prepared_natural_facts_keep_original_binding_and_reject_tampered_queue(self):
        saved = self.waiting_duration()
        prepared = self.detour(saved, '现在没吃药，最近工作挺忙', action='prepare',
                               updates=[update('medication', '现在没吃药')])
        command = dict(copy.deepcopy(self.payload), action='reply_prepared', prepared=copy.deepcopy(prepared))
        result = asyncio.run(handle(command, RoutingRunner(mode='natural')))
        self.assertEqual(result['deferred_facts'][0]['binding'], prepared['binding'])
        self.assertEqual(result['deferred_facts'][0]['analysis'], prepared['analysis'])
        command['prepared']['deferred_facts'][0]['binding']['request_id'] = 'wrong-request'
        with self.assertRaisesRegex(ValueError, 'deferred facts mismatch'):
            asyncio.run(handle(command, RoutingRunner(mode='natural')))

    def test_natural_fact_updates_are_saved_without_sop_progress(self):
        saved = self.waiting_duration()
        text = '我现在没吃药，最近公司赶项目挺忙的'
        natural = self.detour(saved, text, updates=[update('medication', '现在没吃药')])
        slot = natural['projection']['slots']['medication']
        self.assertEqual(slot['value'], '现在没吃药')
        self.assertEqual(slot['source'], 'current')
        self.assertEqual(slot['request_id'], natural['binding']['request_id'])
        self.assertEqual(natural['conversation_state']['held_question'], 'duration')
        self.assertEqual(natural['projection']['asked'], saved['projection']['asked'])
        self.assertIsNone(natural['projection']['question_target'])
        self.assertEqual(self.delivered(natural)['projection']['slots']['medication'], slot)

    def test_natural_sales_fact_is_saved_without_confirming_quote(self):
        quote = purchase_fixtures.ConsultationPurchaseTests.enter(self)
        natural = self.detour(quote, '我今年45岁，这周末准备过生日',
                              updates=[update('archive_age', '45岁')])
        self.assertEqual(natural['projection']['sales_facts']['archive_age']['value'], '45岁')
        self.assertEqual(natural['projection']['stage'], 'quote_package')
        self.assertIsNone(natural['projection']['quoted_package'])
        self.assertIsNone(self.delivered(natural)['projection']['quoted_package'])

    def test_natural_package_correction_is_applied_on_resume_without_new_fact(self):
        quote = purchase_fixtures.ConsultationPurchaseTests.enter(self)
        self.assertEqual(quote['projection']['package']['bottles'], 12)
        natural = self.detour(quote, '我想改成1个疗程，不过今天忙先不聊这个了',
                              updates=[update('package_choice', '1个疗程')])
        self.assertEqual(natural['projection']['sales_facts']['package_choice']['value'], '1个疗程')
        self.assertEqual(natural['projection']['package']['bottles'], 12)
        self.assertIsNone(natural['projection']['pending_action'])
        original_binding = copy.deepcopy(natural['binding'])
        resumed = self.call(self.delivered(natural), text='现在有时间，继续刚才的', control='resume')
        self.assertEqual(resumed['sop_run_id'], quote['sop_run_id'])
        self.assertEqual(resumed['projection']['package']['courses'], 1)
        self.assertEqual(resumed['projection']['package']['bottles'], 6)
        self.assertEqual(resumed['projection']['package']['total'], 456)
        self.assertIn('456元', resumed['reply_text'])
        self.assertNotIn('852元', resumed['reply_text'])
        fact = resumed['projection']['sales_facts']['package_choice']
        self.assertEqual(fact['request_id'], original_binding['request_id'])
        self.assertEqual(fact['through_seq'], original_binding['through_seq'])

    def test_natural_receipt_fact_updates_business_flags_on_resume_without_new_fact(self):
        repeat = repurchase_fixtures.RepurchaseTests.enter(self)
        shipping = self.delivered(self.call(repeat, updates=[update('order_reported', '买好了')]))
        self.assertFalse(shipping['projection']['receipt_reported'])
        natural = self.detour(shipping, '货已经收到了，今天工作忙',
                              updates=[update('receipt_reported', '货已经收到了')])
        self.assertFalse(natural['projection']['receipt_reported'])
        self.assertEqual(natural['projection']['stage'], shipping['projection']['stage'])
        original_binding = copy.deepcopy(natural['binding'])
        resumed = self.call(self.delivered(natural), text='现在可以继续了', control='resume')
        self.assertEqual(resumed['sop_run_id'], repeat['sop_run_id'])
        self.assertTrue(resumed['projection']['receipt_reported'])
        self.assertEqual(resumed['projection']['stage'], 'confirm_usage_start')
        self.assertEqual(resumed['projection']['question_target'], 'usage_started')
        fact = resumed['projection']['sales_facts']['receipt_reported']
        self.assertEqual(fact['request_id'], original_binding['request_id'])
        self.assertEqual(fact['through_seq'], original_binding['through_seq'])

    def test_current_control_overrides_natural_and_persisted_control_stays_active(self):
        for control, text in (('pause', '先暂停聊这个'), ('stop', '以后别联系我'), ('handoff', '我要人工来处理')):
            with self.subTest(control=control):
                controlled = self.detour(self.waiting_duration(), text, control=control)
                self.assertEqual(controlled['conversation_state']['mode'], 'sop')
                self.assertEqual(controlled['projection']['control'], control)
                self.assertIsNone(controlled['asked_target'])
                next_turn = self.detour(self.delivered(controlled), '最近工作真忙')
                self.assertEqual(next_turn['conversation_state']['mode'], 'sop')
                self.assertEqual(next_turn['projection']['control'], control)
                self.assertIsNone(next_turn['asked_target'])

    def test_safety_signal_overrides_natural_in_active_purchase_sop(self):
        quote = purchase_fixtures.ConsultationPurchaseTests.enter(self)
        controlled = self.detour(quote, '吃了以后有点头晕，今天公司也挺忙',
                                 updates=[update('safety_issue', '吃了以后有点头晕')])
        self.assertEqual(controlled['conversation_state']['mode'], 'sop')
        self.assertEqual(controlled['projection']['stage'], 'safety')
        self.assertIsNone(controlled['asked_target'])
        self.assertIsNone(controlled['projection']['quoted_package'])

    def test_first_natural_message_creates_native_run_without_starting_intake(self):
        natural = self.detour(None, '今天下班路上碰到一只小猫')
        self.assertEqual(natural['engine'], 'agentscope.sop.SOPEngine')
        self.assertTrue(natural['sop_run_id'])
        self.assertEqual(natural['conversation_state'], dict(mode='natural', held_question=None))
        self.assertEqual(natural['projection']['asked'], [])
        self.assertEqual(natural['projection']['optional_asked_count'], 0)
        self.assertIsNone(natural['projection']['question_target'])
        delivered = self.delivered(natural)
        self.assertEqual(delivered['run_state'], natural['run_state'])
        continued = self.detour(delivered, '它还一路跟着我走')
        self.assertEqual(continued['sop_run_id'], natural['sop_run_id'])
        self.assertIsNone(continued['projection']['question_target'])

    def test_natural_delivery_requires_original_request_binding_and_receipt(self):
        natural = self.detour(self.waiting_duration())
        for changed in ('request', 'receipt'):
            with self.subTest(changed=changed):
                command = self.command(natural, action='delivered')
                if changed == 'request':
                    command['binding']['request_id'] = 'another-request'
                else:
                    command['delivery_receipt'] = None
                runner = RoutingRunner()
                with self.assertRaisesRegex(ValueError, 'request_id|receipt'):
                    asyncio.run(handle(command, runner))
                self.assertEqual(runner.calls, [])

    def test_one_current_topic_clarification_is_allowed_without_sop_target(self):
        saved = self.waiting_duration()
        natural = self.detour(saved, reply_text='这周每天都要加班吗？')
        self.assertIsNone(natural['asked_target'])
        self.assertEqual(natural['reply_text'], '这周每天都要加班吗？')
        with self.assertRaisesRegex(ValueError, 'at most one clarification'):
            self.detour(saved, reply_text='这周每天都加班吗？周末也上班吗？')

    def test_turn_evidence_requires_current_customer_quote_before_reply(self):
        runner = RoutingRunner(mode='natural', turn_evidence='客户本轮没有说过这句话')
        with self.assertRaisesRegex(ValueError, 'turn_evidence'):
            self.call(self.waiting_duration(), text='最近工作很忙', runner=runner)
        self.assertEqual([c[0] for c in runner.calls], ['analysis'])

    def test_legacy_analysis_without_routing_fields_keeps_existing_sop_behavior(self):
        legacy = self.call(updates=[update('location', '膝盖')], mode=None)
        self.assertEqual(legacy['conversation_state']['mode'], 'sop')
        self.assertEqual(legacy['asked_target'], 'duration')

    def test_bare_acknowledgement_after_natural_reply_cannot_accept_old_package(self):
        quote = purchase_fixtures.ConsultationPurchaseTests.enter(self)
        saved = self.delivered(self.detour(quote))
        for text in ('好', '好的。', '可以', '知道了', '不知道'):
            with self.subTest(text=text):
                result = self.call(saved, text=text, mode='sop',
                                   updates=[update('quote_confirmation', text)])
                self.assertEqual(result['analysis']['updates'], [])
                self.assertEqual(result['conversation_state']['mode'], 'natural')
                self.assertEqual(result['projection']['stage'], saved['projection']['stage'])
                self.assertIsNone(result['asked_target'])

    def test_native_schema_rejects_old_sop_consent_after_natural_acknowledgement(self):
        from pydantic import ValidationError
        from reception_agent import schema_for
        saved = self.delivered(self.detour(self.waiting_duration()))
        data = dict(new_customer_message='好', conversation_state=saved['conversation_state'],
                    allowed_fields=['quote_confirmation'], optional_fields=[])
        schema = schema_for('analysis', data)
        with self.assertRaises(ValidationError):
            schema.model_validate(dict(updates=[update('quote_confirmation', '好')], control='continue',
                                       control_evidence=None, optional_question=None,
                                       turn_mode='sop', turn_evidence='好'))


if __name__ == '__main__':
    unittest.main()

from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
"""Native SOP contracts; injected inference and synthetic delivery receipts."""
import asyncio
import copy
import unittest

from agentscope.sop import SOPRunState
from intake_sop import FIELDS, OPTIONAL, REGISTRY
from reception_agent import validate_analysis, schema_for
from reception_test_support import handle, legacy_quote
from moderate_feedback_sop import (SOP_ID, ACKNOWLEDGEMENT_TEXT,
                                   moderate_feedback_confirmed, negative_feedback_confirmed)
from repurchase_sop import ENTRY, CATALOG, CATALOG_FACTS
from human_response_templates import render_human_response
import test_repurchase_sop as fixtures
from test_repurchase_sop import Runner, u


class ModerateFeedbackTests(unittest.TestCase):
    call = fixtures.RepurchaseTests.call

    def completed_updates(self):
        values = ['腰部', '半年', '腰痛', '没有确诊', '没用药', '以前用过恒古，效果一般']
        return ([u(field, value) for field, value in zip(FIELDS, values)]
                + [u(field, field + '没有') for field in OPTIONAL])

    def enter(self, action='reply', condition=False, **kwargs):
        updates = self.completed_updates() + [u('used_before', '以前用过恒古'), u('moderate_feedback', '效果一般')]
        if condition:
            updates.append(u('current_discomfort', '我现在还是腰痛不舒服'))
        return self.call(updates=updates, action=action, **kwargs)

    def offer(self):
        first = self.call(self.enter(), action='delivered')
        return self.call(first, updates=[u('current_discomfort', '我现在还是腰痛不舒服')])

    def quote(self):
        offer = self.call(self.offer(), action='delivered')
        return legacy_quote(self.call(offer, updates=[u('package_acceptance', '那继续吃看看')]))

    def test_entry_preserves_independent_source_and_original_evidence(self):
        first = self.enter()
        self.assertEqual(first['sop_id'], SOP_ID)
        self.assertEqual(first['projection']['stage'], 'acknowledge_feedback')
        self.assertEqual(first['projection']['question_target'], 'current_discomfort')
        self.assertEqual(first['reply_text'], ACKNOWLEDGEMENT_TEXT)
        self.assertEqual(first['transition']['reason'], 'moderate_feedback_confirmed')
        self.assertNotEqual(first['sop_run_id'], first['previous_sop_run']['sop_run_id'])
        self.assertEqual(first['projection']['slots'], first['previous_sop_run']['projection']['slots'])
        self.assertNotIn('used_courses', first['projection']['sales_facts'])
        self.assertNotIn('used_duration', first['projection']['sales_facts'])

    def test_waits_for_intake_completion_and_reuses_early_feedback(self):
        first = self.call(updates=[u('used_before', '以前用过恒古'), u('moderate_feedback', '效果一般')])
        self.assertEqual(first['sop_id'], 'first_consultation')
        result = self.call(first, updates=self.completed_updates())
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['sales_facts']['moderate_feedback']['request_id'], first['binding']['request_id'])

    def test_owner_example_selection_includes_entry_and_receipt_idempotency(self):
        first = self.call(self.enter(), action='delivered')
        self.assertTrue(first['projection']['acknowledgement_delivered'])
        offer = self.call(first, updates=[u('current_discomfort', '我现在还是腰痛不舒服')])
        self.assertEqual(offer['projection']['stage'], 'offer_package')
        compact = ''.join(offer['reply_text'].split())
        for fact in ('24天2疗程', '12瓶', '852元', '216元'):
            self.assertIn(fact, compact)
        self.assertIn(render_human_response('two_course_recommendation',
                                           package=offer['projection']['package'], catalog=CATALOG_FACTS),
                      offer['reply_text'])
        self.assertIsNone(offer['projection']['quoted_package'])
        self.assertIsNone(offer['projection']['accepted_package'])
        self.assertNotIn('negative_feedback', offer['projection']['sales_facts'])
        self.assertNotIn('safety_issue', offer['projection']['sales_facts'])
        offer = self.call(offer, action='delivered')
        quote = self.call(offer, updates=[u('package_acceptance', '那继续吃看看')])
        self.assertEqual(quote['projection']['stage'], 'send_entry')
        compact = ''.join(quote['reply_text'].split())
        for text in ('2个疗程', '24天', '12瓶', '852元', '216元', '1盒价值48元的田七镇痛膏'):
            self.assertIn(text, compact)
        self.assertIn(render_human_response('two_course_price',
                                           package=quote['projection']['package'], catalog=CATALOG_FACTS),
                      quote['reply_text'])
        self.assertNotIn('12盒', quote['reply_text'])
        self.assertIn(ENTRY, quote['reply_text'])
        self.assertIsNone(quote['projection']['quoted_package'])
        self.assertIsNone(quote['projection']['link_package'])
        link = quote
        self.assertEqual(link['projection']['stage'], 'send_entry')
        for text in (ENTRY, '预约开方', '2个疗程', '提交订单'):
            self.assertIn(text, link['reply_text'])
        self.assertIn(render_human_response('purchase_entry',
                                           package=link['projection']['package'], catalog=CATALOG_FACTS, entry=ENTRY),
                      link['reply_text'])
        delivered = self.call(link, action='delivered')
        self.assertEqual(delivered['run_state'], self.call(delivered, action='delivered')['run_state'])
        self.assertEqual(delivered['projection']['stage'], 'wait_order')
        self.assertEqual(delivered['projection']['order_status'], 'unverified')
        self.assertEqual(delivered['projection']['payment_status'], 'unverified')

    def test_fresh_current_condition_is_not_asked_again(self):
        result = self.enter(condition=True)
        self.assertEqual(result['projection']['stage'], 'offer_package')
        self.assertEqual(result['projection']['question_target'], 'package_acceptance')

    def test_undelivered_offer_or_quote_cannot_be_accepted(self):
        premature = self.call(self.offer(), updates=[u('package_acceptance', '那继续吃看看')])
        self.assertEqual(premature['projection']['stage'], 'offer_package')
        # Keep the historical quote unobserved and the recommendation unsent.
        # An actually delivered offer can now be selected by a contextual '好'.
        quote = legacy_quote(self.call(self.offer(), updates=[u('package_choice', '我选2个疗程')]))
        premature = self.call(quote, updates=[u('quote_confirmation', '好')])
        self.assertEqual(premature['projection']['stage'], 'quote_package')
        self.assertNotIn(ENTRY, premature['reply_text'])

    def test_one_reply_selects_offer_without_marking_quote_or_entry_delivered(self):
        offer = self.call(self.offer(), action='delivered')
        result = self.call(offer, updates=[u('package_acceptance', '那继续吃看看'),
                                          u('quote_confirmation', '那继续吃看看')])
        self.assertEqual(result['projection']['stage'], 'send_entry')
        self.assertIn(ENTRY, result['reply_text'])
        self.assertIsNone(result['projection']['quoted_package'])
        self.assertIsNone(result['projection']['link_package'])

    def test_negative_feedback_keeps_existing_route(self):
        result = self.call(updates=self.completed_updates() + [u('used_before', '以前用过恒古'),
                                                               u('negative_feedback', '没有改善')])
        self.assertEqual(result['sop_id'], 'consultation_negative_feedback')
        current = self.call(self.enter(), action='delivered')
        negative = self.call(current, updates=[u('negative_feedback', '其实没有效果')])
        self.assertEqual(negative['sop_id'], 'consultation_negative_feedback')
        self.assertEqual(negative['transition']['reason'], 'negative_feedback_confirmed')
        self.assertEqual(negative['previous_sop_run']['sop_id'], SOP_ID)

    def test_feedback_recency_preserves_explicit_correction(self):
        facts = dict(moderate_feedback=dict(u('moderate_feedback', '效果一般'), through_seq=3),
                     negative_feedback=dict(u('negative_feedback', '没有改善'), through_seq=2))
        self.assertTrue(moderate_feedback_confirmed(facts))
        self.assertFalse(negative_feedback_confirmed(facts))
        facts['negative_feedback']['through_seq'] = 3
        self.assertFalse(moderate_feedback_confirmed(facts))
        self.assertTrue(negative_feedback_confirmed(facts))
        facts['negative_feedback'].pop('through_seq')
        self.assertFalse(moderate_feedback_confirmed(facts))

    def test_pause_stop_human_and_safety_block_entry_or_purchase(self):
        for control in ('pause', 'stop', 'handoff'):
            with self.subTest(control=control):
                self.assertEqual(self.enter(control=control)['sop_id'], 'first_consultation')
                stopped = self.call(self.offer(), text='先暂停，找人工', control=control)
                self.assertEqual(stopped['projection']['stage'], control)
                self.assertNotIn(ENTRY, stopped['reply_text'])
        safety = self.call(self.offer(), updates=[u('safety_issue', '用后比以前更痛')])
        self.assertEqual(safety['projection']['stage'], 'safety')
        self.assertEqual(self.call(safety, updates=[u('request_link', '发链接')])['projection']['stage'], 'safety')

    def test_deferral_persists_and_explicit_repurchase_resumes(self):
        deferred = self.call(self.offer(), updates=[u('defer_purchase', '暂时不买')])
        self.assertEqual(deferred['projection']['stage'], 'deferred')
        self.assertEqual(self.call(deferred, text='谢谢')['projection']['stage'], 'deferred')
        resumed = self.call(deferred, updates=[u('repurchase_intent', '现在想继续买')])
        self.assertEqual(resumed['projection']['stage'], 'offer_package')

    def test_refund_archives_original_moderate_run(self):
        first = self.call(self.enter(), action='delivered')
        refund = self.call(first, updates=[u('refund_request', '我要退款')])
        self.assertEqual(refund['sop_id'], 'refund_after_sales')
        self.assertEqual(refund['previous_sop_run']['sop_run_id'], first['sop_run_id'])
        self.assertNotIn(ENTRY, refund['reply_text'])

    def test_changed_or_invalid_package_does_not_reuse_old_quote(self):
        quote = self.call(self.quote(), action='delivered')
        changed = self.call(quote, updates=[u('package_choice', '改成1个疗程'), u('quote_confirmation', '好')])
        self.assertEqual(changed['projection']['stage'], 'send_entry')
        self.assertIn('456', changed['reply_text'])
        self.assertIsNone(changed['projection']['quoted_package'])
        invalid = self.call(changed, updates=[u('package_choice', '改成5瓶'), u('request_link', '发链接')])
        self.assertEqual(invalid['projection']['stage'], 'clarify_package')
        self.assertIsNone(invalid['projection']['package'])
        self.assertEqual(self.call(invalid, updates=[u('request_link', '发链接')])['projection']['stage'], 'clarify_package')

    def test_duration_question_does_not_select_package_or_consume_quote(self):
        quote = self.call(self.quote(), action='delivered')
        answer = self.call(quote, updates=[u('package_duration_inquiry', '3个疗程可以吃多久')])
        self.assertEqual(answer['projection']['stage'], 'answer_package_duration')
        self.assertIn('36天', answer['reply_text'])
        self.assertEqual(answer['projection']['purchase_package'], CATALOG[4])
        self.assertNotIn('package_choice', answer['projection']['sales_facts'])
        answer = self.call(answer, action='delivered')
        ack = self.call(answer, updates=[u('quote_confirmation', '好')])
        self.assertEqual(ack['conversation_state']['mode'], 'natural')
        self.assertNotIn(ENTRY, ack['reply_text'])

    def test_prepare_reuses_analysis_and_rejects_forged_milestones(self):
        prepared = self.enter(action='prepare')
        command = dict(copy.deepcopy(self.payload), action='reply_prepared', prepared=prepared)
        runner = Runner()
        result = asyncio.run(handle(command, runner))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(result['reply_text'], ACKNOWLEDGEMENT_TEXT)
        forged = copy.deepcopy(command)
        run = SOPRunState.model_validate(forged['prepared']['run_state'])
        run.steps[0].quoted_package = 'bottles_12'
        forged['prepared']['run_state'] = run.model_dump(mode='json')
        forged['prepared']['projection'] = REGISTRY[(SOP_ID, '1')].project(run)
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(forged, Runner())))
        forged = copy.deepcopy(command)
        forged['prepared']['transition']['reason'] = 'forged'
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(forged, Runner())))

    def test_direct_entry_and_conditional_or_other_person_evidence_are_rejected(self):
        command = dict(action='reply', sop_id=SOP_ID, sop_version='1',
                       binding=dict(scope='synthetic', conversation_id='direct', request_id='direct'),
                       context=dict(prior_messages=[], new_customer_message='效果一般'))
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(command, Runner())))
        for text in ('如果效果一般怎么办？', '我朋友用过效果一般', '不是效果一般，是没效果',
                     '效果一般吗？', '我没有觉得效果一般'):
            raw = dict(updates=[u('moderate_feedback', '效果一般')], control='continue',
                       control_evidence=None, optional_question=None)
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate_analysis(raw, dict(prior_messages=[], new_customer_message=text), None,
                                  REGISTRY[('first_consultation', '1')])

    def test_stated_average_effect_can_be_followed_by_a_question(self):
        raw = dict(updates=[u('moderate_feedback', '效果一般')], control='continue',
                   control_evidence=None, optional_question=None)
        result = validate_analysis(raw, dict(prior_messages=[], new_customer_message='我以前用过恒古，效果一般，还能继续吃吗？'),
                                   None, REGISTRY[('first_consultation', '1')])
        self.assertEqual(result['updates'], raw['updates'])

    def test_negated_no_effect_does_not_override_average_effect(self):
        raw = dict(updates=[u('moderate_feedback', '效果一般')], control='continue',
                   control_evidence=None, optional_question=None)
        result = validate_analysis(raw, dict(prior_messages=[], new_customer_message='不是没有效果，就是效果一般'),
                                   None, REGISTRY[('first_consultation', '1')])
        self.assertEqual(result['updates'], raw['updates'])

    def test_native_schema_validates_average_effect_against_its_history_source(self):
        current = '我现在还是腰痛不舒服'
        data = dict(new_customer_message=current, prior_messages=[dict(role='user', content='我用过恒古，效果一般')],
                    allowed_fields=list(REGISTRY[('first_consultation', '1')].fields), optional_fields=list(OPTIONAL))
        raw = dict(updates=[u('moderate_feedback', '效果一般', source='prior:0')],
                   control='continue', control_evidence=None, optional_question=None, turn_mode='sop', turn_evidence=current)
        validated = schema_for('analysis', data).model_validate(raw)
        self.assertEqual(validated.updates[0].source, 'prior:0')

    def test_delivered_guide_status_is_inherited_from_repurchase(self):
        source = fixtures.RepurchaseTests.enter(self, choice='我买2个疗程')
        guide = self.call(source, updates=[u('order_reported', '我买好了')])
        guide = self.call(guide, action='delivered')
        self.assertEqual(guide['projection']['usage_guide_status'], 'sent')
        result = self.call(guide, updates=[u('moderate_feedback', '其实效果一般')])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['usage_guide_status'], 'sent')
        self.assertTrue(result['run_state']['steps'][0]['guide_delivered'])

    def test_existing_repurchase_quote_and_run_history_are_preserved(self):
        source = legacy_quote(fixtures.RepurchaseTests.enter(self, choice='我买2个疗程'))
        source = self.call(source, action='delivered')
        result = self.call(source, updates=[u('moderate_feedback', '其实效果一般')])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['quoted_package'], 'bottles_12')
        self.assertEqual(result['projection']['stage'], 'wait_quote_confirmation')
        self.assertEqual(result['previous_sop_run']['sop_run_id'], source['sop_run_id'])


if __name__ == '__main__':
    unittest.main()

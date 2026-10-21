from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target
"""1016 transcript regressions: native SOP engine, synthetic model/receipts only."""
import asyncio
import copy
import unittest

import test_repurchase_sop as support
from intake_sop import FIELDS, OPTIONAL, REGISTRY
from reception_agent import schema_for
from reception_test_support import handle
from negative_feedback_sop import SOP_ID as NEGATIVE_ID, COURSE_TEXT, HANDOFF_TEXT
from repurchase_sop import SOP_ID as REPURCHASE_ID, ENTRY

u = support.u


class DialogueAcceptance1016Tests(unittest.TestCase):
    call = support.RepurchaseTests.call

    def enter_negative(self, extra=()):
        values = ['腰', '一个月', '钝痛', '腰椎间盘突出', '正在用恒古', '只喝过一瓶']
        updates = [u(f, v) for f, v in zip(FIELDS, values)]
        updates += [u(f, f'{f}没有') for f in OPTIONAL]
        updates += [u('used_before', '用过恒古'), u('used_courses', '只喝过一瓶'),
                    u('negative_feedback', '没效果'), u('feedback_detail', '没有改善'),
                    u('current_discomfort', '腰还是跟以前一样痛')]
        replaced = {item['field'] for item in extra}
        updates = [item for item in updates if item['field'] not in replaced] + list(extra)
        result = self.call(updates=updates)
        self.assertEqual(result['sop_id'], NEGATIVE_ID)
        return result

    def no_discomfort_offer(self):
        result = self.call(self.enter_negative(), action='delivered')
        return self.call(result, updates=[u('safety_issue', '没有', 'declined')])

    def test_424_no_effect_does_not_become_post_use_discomfort(self):
        result = self.enter_negative()
        self.assertEqual(result['projection']['stage'], 'check_post_use_discomfort')
        self.assertEqual(expected_target(result), 'safety_issue')
        self.assertNotIn('您提到用后不适', result['reply_text'])
        self.assertNotIn('safety_issue', result['projection']['sales_facts'])

    def test_explicit_no_discomfort_explains_courses_before_offer(self):
        result = self.no_discomfort_offer()
        self.assertEqual(result['projection']['stage'], 'explain_courses')
        self.assertEqual(result['reply_text'], COURSE_TEXT)
        self.assertLess(result['reply_text'].index('身体修复'), result['reply_text'].index('推荐'))
        self.assertIn('2个疗程', result['reply_text'])
        self.assertNotIn('元', result['reply_text'])
        self.assertEqual(expected_target(result), 'package_acceptance')
        self.assertIsNone(result['projection']['route_source'])
        self.assertNotIn('positive_feedback', result['projection']['sales_facts'])

    def test_new_adverse_report_invalidates_old_current_symptom_denial(self):
        old = self.enter_negative([u('current_discomfort', '现在已经不痛了', 'declined')])
        result = self.call(old, updates=[u('safety_issue', '刚喝完又出现胃痛')])
        self.assertEqual(result['projection']['stage'], 'check_current_discomfort')
        self.assertEqual(expected_target(result), 'current_discomfort')
        self.assertNotIn('current_discomfort', result['projection']['sales_facts'])

    def test_prepared_continuation_cannot_forge_delivered_quote(self):
        from agentscope.sop import SOPRunState
        from repurchase_sop import project
        offer = self.call(self.no_discomfort_offer(), action='delivered')
        prepared = self.call(offer, updates=[u('package_acceptance', '可以')], action='prepare')
        payload = copy.deepcopy(self.payload)
        forged = copy.deepcopy(prepared)
        step = forged['run_state']['steps'][0]
        step['stage'] = 'send_entry'
        step['quoted_package'] = 'bottles_12'
        step['pending_action']['stage'] = 'send_entry'
        step['pending_question'] = None
        forged['projection'] = project(SOPRunState.model_validate(forged['run_state']))
        payload.update(action='reply_prepared', prepared=forged)
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, support.Runner())))

    def test_unsent_recommendation_does_not_authorize_purchase(self):
        result = self.no_discomfort_offer()
        early = self.call(result, updates=[u('package_acceptance', '可以')])
        self.assertEqual(early['sop_id'], NEGATIVE_ID)
        self.assertIsNone(early['projection']['route_source'])
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.call(result, action='delivered', delivery_receipt=None)

    def test_accepted_delivered_offer_preserves_negative_evidence_and_sends_entry(self):
        offer = self.call(self.no_discomfort_offer(), action='delivered')
        quote = self.call(offer, updates=[u('package_acceptance', '可以')])
        self.assertEqual(quote['sop_id'], REPURCHASE_ID)
        self.assertEqual(quote['transition']['reason'], 'negative_feedback_no_discomfort_continuation')
        self.assertNotEqual(quote['sop_run_id'], offer['sop_run_id'])
        self.assertEqual(quote['previous_sop_run']['sop_run_id'], offer['sop_run_id'])
        self.assertEqual(quote['projection']['stage'], 'send_entry')
        self.assertEqual(quote['projection']['package']['bottles'], 12)
        self.assertEqual(quote['projection']['package']['total'], 852)
        self.assertEqual(quote['projection']['sales_facts']['negative_feedback']['value'], '没效果')
        self.assertNotIn('positive_feedback', quote['projection']['sales_facts'])
        self.assertIn(ENTRY, quote['reply_text'])
        self.assertIsNone(quote['projection']['link_package'])
        quoted = self.call(quote, action='delivered')
        self.assertEqual(quoted['projection']['stage'], 'wait_order')
        self.assertEqual(quoted['projection']['link_package'], 'bottles_12')

    def test_safe_continuation_prepare_reuses_analysis_and_rejects_forgery(self):
        offer = self.call(self.no_discomfort_offer(), action='delivered')
        prepared = self.call(offer, updates=[u('package_acceptance', '可以')], action='prepare')
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        runner = support.Runner()
        result = asyncio.run(handle(payload, runner))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(result['previous_sop_run'], prepared['previous_sop_run'])
        bad = copy.deepcopy(payload)
        bad['prepared']['transition']['reason'] = 'negative_feedback_confirmed'
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(bad, support.Runner())))

    def test_current_new_adverse_report_blocks_continuation(self):
        offer = self.call(self.no_discomfort_offer(), action='delivered')
        result = self.call(offer, updates=[u('safety_issue', '刚喝完又出现胃痛'),
                                          u('package_acceptance', '可以')])
        self.assertEqual(result['sop_id'], NEGATIVE_ID)
        self.assertEqual(result['projection']['stage'], 'check_current_discomfort')
        self.assertIsNone(result['projection']['route_source'])
        self.assertNotIn('推荐', result['reply_text'])

    def test_new_adverse_detail_overrides_old_tolerance_even_without_safety_update(self):
        offer = self.call(self.no_discomfort_offer(), action='delivered')
        result = self.call(offer, updates=[u('feedback_detail', '刚喝完又出现胃痛'),
                                          u('current_discomfort', '现在还胃痛'),
                                          u('package_acceptance', '可以')])
        self.assertEqual(result['sop_id'], NEGATIVE_ID)
        self.assertEqual(result['projection']['stage'], 'professional_assessment')
        self.assertIsNone(result['projection']['route_source'])
        self.assertNotIn('元', result['reply_text'])

    def test_ack_after_effect_answer_cannot_confirm_an_older_quote(self):
        fixture = support.RepurchaseTests()
        quoted = fixture.call(fixture.enter(choice='买2个疗程'), action='delivered')
        answer = fixture.call(quoted, updates=[u('efficacy_inquiry', '一个疗程有效吗')])
        answer = fixture.call(answer, action='delivered')
        # Even a mistaken injected control signal cannot turn this courtesy
        # acknowledgement into acceptance of the earlier quote.
        result = fixture.call(answer, updates=[u('quote_confirmation', '好')], text='好')
        self.assertEqual(result['analysis']['updates'], [])
        self.assertEqual(result['conversation_state']['mode'], 'natural')
        self.assertNotIn(ENTRY, result['reply_text'])
        self.assertIsNone(expected_target(result))

    def test_corrected_unknown_tolerance_cannot_use_old_safe_continuation(self):
        offer = self.call(self.no_discomfort_offer(), action='delivered')
        quoted = self.call(offer, updates=[u('package_acceptance', '可以')])
        result = self.call(quoted, updates=[u('safety_issue', '用后有没有不适记不清了', 'unknown'),
                                           u('request_link', '给我链接')])
        self.assertEqual(result['sop_id'], NEGATIVE_ID)
        self.assertEqual(result['projection']['stage'], 'invite_consultation')
        self.assertNotIn(ENTRY, result['reply_text'])

    def test_explicit_same_quantity_choice_is_saved_during_effect_answer(self):
        fixture = support.RepurchaseTests()
        offered = fixture.call(fixture.enter(), action='delivered')
        result = fixture.call(offered, updates=[u('package_choice', '我就买2个疗程'),
                                                u('efficacy_inquiry', '能治好吗')])
        self.assertEqual(result['projection']['stage'], 'efficacy_answer')
        self.assertEqual(result['projection']['accepted_package'], 'bottles_12')
        self.assertEqual(result['projection']['resume_stage'], 'send_entry')

    def test_unanswered_tolerance_question_is_not_repeated_or_assumed_no(self):
        asked = self.call(self.enter_negative(), action='delivered')
        result = self.call(asked, text='好的')
        self.assertEqual(result['projection']['stage'], 'wait_post_use_discomfort')
        self.assertIsNone(expected_target(result))
        self.assertNotIn('safety_issue', result['projection']['sales_facts'])
        self.assertNotIn('推荐', result['reply_text'])

    def test_effect_question_does_not_deliver_held_course_offer(self):
        result = self.no_discomfort_offer()
        answer = self.call(result, updates=[u('efficacy_inquiry', '吃完一个疗程能治好吗')])
        self.assertEqual(answer['projection']['stage'], 'efficacy_answer')
        self.assertIsNone(expected_target(answer))
        self.assertNotIn('还是', answer['reply_text'])
        answered = self.call(answer, action='delivered')
        self.assertFalse(answered['run_state']['steps'][0]['course_offer_delivered'])

    def test_refund_request_enters_current_message_refund_sop_not_sales(self):
        old = self.enter_negative()
        result = self.call(old, updates=[u('refund_request', '我要退款')], text='别再问了，我要退款')
        self.assertEqual(result['sop_id'], 'refund_after_sales')
        self.assertEqual(result['analysis']['control'], 'continue')
        self.assertIsNone(result['analysis']['control_evidence'])
        self.assertEqual(result['projection']['control'], 'continue')
        self.assertEqual(result['projection']['fact_basis'], 'customer_messages')
        self.assertNotIn('已转', result['reply_text'])
        self.assertEqual(result['reply_text'], result['projection']['response_text'])
        self.assertNotIn('（转人工）', result['reply_text'])
        self.assertNotIn('已退款', result['reply_text'])
        self.assertNotIn(ENTRY, result['reply_text'])
        prior = [dict(role='user', content='我要退款')]
        generated = assert_public_or_identity(self, lambda: self.call(old, updates=[u('refund_request', '我要退款', source='prior:0')], context=dict(new_customer_message='你好', prior_messages=prior)))

    def test_delivered_refund_notice_acknowledges_added_complaint_without_repeating(self):
        refund = self.call(self.enter_negative(), updates=[u('refund_request', '我要退款')])
        self.assertEqual(refund['sop_id'], 'refund_after_sales')
        self.assertEqual(refund['projection']['control'], 'continue')
        saved = self.call(refund, action='delivered')
        self.assertIn(saved['binding']['request_id'], saved['projection']['deliveries'])
        import json
        saved = json.loads(json.dumps(saved, ensure_ascii=False))
        complaint = self.call(saved, updates=[u('complaint_request', '我要去315热线投诉你们')])
        self.assertEqual(complaint['projection']['control'], 'handoff')
        self.assertNotEqual(complaint['reply_text'], refund['reply_text'])
        self.assertEqual(complaint['reply_text'], HANDOFF_TEXT)
        self.assertEqual(complaint['projection']['sales_facts']['complaint_request']['evidence'], '我要去315热线投诉你们')
        self.assertIsNone(expected_target(complaint))
        self.assertNotIn(ENTRY, complaint['reply_text'])

    def test_unsent_refund_notice_does_not_count_as_customer_already_informed(self):
        refund = self.call(self.enter_negative(), updates=[u('refund_request', '我要退款')])
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.call(refund, action='delivered', delivery_receipt=None)
        complaint = self.call(refund, updates=[u('complaint_request', '我要去315热线投诉你们')])
        self.assertEqual(complaint['projection']['control'], 'handoff')
        self.assertEqual(complaint['reply_text'], HANDOFF_TEXT)
        self.assertNotIn('已转', complaint['reply_text'])

    def test_request_to_stop_questions_and_handle_after_sales_keeps_handoff_without_invented_refund(self):
        text = '我都说了，吃完你这个药就痛了，不要问我，我需要看你们怎么处理'
        result = self.call(self.enter_negative(), text=text, control='handoff')
        self.assertEqual(result['projection']['stage'], 'handoff')
        self.assertIsNone(expected_target(result))
        self.assertEqual(result['reply_text'], HANDOFF_TEXT)
        self.assertNotIn('refund_request', result['projection']['sales_facts'])
        self.assertNotIn('complaint_request', result['projection']['sales_facts'])

    def test_resolution_request_is_not_a_complaint_or_handoff_in_native_schema(self):
        text = '我吃完3个小时就开始痛了，而且走路就更加痛，你看怎么解决吧'
        data = dict(allowed_fields=list(REGISTRY[('first_consultation', '1')].fields),
                    optional_fields=[], new_customer_message=text)
        raw = dict(updates=[], control='handoff', control_evidence='你看怎么解决吧',
                   optional_question=None, turn_mode='sop', turn_evidence=text)
        with self.assertRaisesRegex(ValueError, 'resolution_is_not_handoff'):
            schema_for('analysis', data).model_validate(raw)
        raw.update(updates=[u('complaint_request', '你看怎么解决吧')],
                   control='continue', control_evidence=None)
        with self.assertRaisesRegex(ValueError, 'resolution_is_not_complaint'):
            schema_for('analysis', data).model_validate(raw)

    def test_native_acceptance_value_must_preserve_short_customer_answer(self):
        data = dict(allowed_fields=list(REGISTRY[(NEGATIVE_ID, '1')].fields),
                    optional_fields=[], new_customer_message='可以')
        schema = schema_for('analysis', data)
        acceptance = u('package_acceptance', '可以')
        raw = dict(updates=[acceptance], control='continue', control_evidence=None,
                   optional_question=None, turn_mode='sop', turn_evidence='可以')
        self.assertEqual(schema.model_validate(raw).updates[0].value, '可以')
        bad = copy.deepcopy(raw)
        bad['updates'][0]['value'] = '2个疗程'
        with self.assertRaisesRegex(ValueError, 'value_not_in_evidence'):
            schema.model_validate(bad)
        bad['updates'][0]['evidence'] = '2个疗程'
        with self.assertRaisesRegex(ValueError, 'evidence_not_in_source'):
            schema.model_validate(bad)

    def test_explicit_after_sales_or_refund_request_is_not_blocked_by_resolution_guard(self):
        for text in ('这事怎么解决，给我转售后', '这事怎么处理，给我退费'):
            with self.subTest(text=text):
                data = dict(allowed_fields=list(REGISTRY[(NEGATIVE_ID, '1')].fields),
                            optional_fields=[], new_customer_message=text)
                raw = dict(updates=[], control='handoff', control_evidence=text,
                           optional_question=None, turn_mode='sop', turn_evidence=text)
                self.assertEqual(schema_for('analysis', data).model_validate(raw).control, 'handoff')
                result = self.call(self.enter_negative(), text=text, control='handoff')
                self.assertEqual(result['projection']['control'], 'handoff')

    def test_native_quote_cannot_send_a_purchase_link_before_customer_confirmation(self):
        fixture = support.RepurchaseTests()
        quote = fixture.enter(choice='买2个疗程', action='prepare')
        data = dict(sop_id=REPURCHASE_ID, projection=quote['projection'])
        schema = schema_for('reply', data)
        expected = quote['projection']['response_text']
        self.assertEqual(public_fixture(dict(text=expected, asked_target='quote_confirmation')).text, expected)
        self.assertIsNone(schema)
        self.assertEqual(public_fixture(dict(text=expected + '\n' + ENTRY, asked_target='quote_confirmation')).text, (dict(text=expected + '\n' + ENTRY, asked_target='quote_confirmation'))["text"])

    def test_native_schema_rejects_no_effect_as_adverse_evidence(self):
        data = dict(allowed_fields=list(REGISTRY[('first_consultation', '1')].fields), optional_fields=[],
                    new_customer_message='只买了一瓶，喝完没效果')
        schema = schema_for('analysis', data)
        raw = dict(updates=[u('safety_issue', '喝完没效果')], control='continue', control_evidence=None,
                   optional_question=None, turn_mode='sop', turn_evidence='喝完没效果')
        with self.assertRaisesRegex(ValueError, 'ineffective_is_not_adverse'):
            schema.model_validate(raw)

    def test_explicit_tolerance_denial_variants_allow_course_explanation(self):
        for text in ('没有用后不适', '没有新的不舒服', '没有任何用药后不适', '没有其他不舒服'):
            with self.subTest(text=text):
                result = self.enter_negative([u('feedback_detail', '没有改善，'+text)])
                self.assertEqual(result['projection']['stage'], 'explain_courses')

    def test_native_schema_rejects_onset_latency_as_usage_date(self):
        text = '我吃完3个小时就开始痛了'
        data = dict(allowed_fields=list(REGISTRY[('first_consultation', '1')].fields), optional_fields=[],
                    new_customer_message=text)
        raw = dict(updates=[u('used_when', '吃完3个小时')], control='continue', control_evidence=None,
                   optional_question=None, turn_mode='sop', turn_evidence=text)
        with self.assertRaisesRegex(ValueError, 'symptom_onset_is_not_usage_date'):
            schema_for('analysis', data).model_validate(raw)


if __name__ == '__main__':
    unittest.main()

from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture
from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target
"""First-purchase gift answers through native SOP state and injected inference.

All messages and delivery receipts are synthetic. These tests call no model
provider, customer API, order API or production database.
"""
import asyncio
import copy
from contextlib import nullcontext
import json
import unittest
from unittest.mock import patch

import intake_sop
import reception_agent
import repurchase_sop
import test_consultation_purchase_sop as consultation_helpers
import test_other_medication_sop as medication_helpers
import test_preventive_care_sop as preventive_helpers
import test_purchase_questions as purchase_helpers
import test_repurchase_gift as gift_helpers
import test_repurchase_sop as helpers
from human_response_templates import render_human_response


u = helpers.u
CATALOG_FIRST_INTRODUCTION = (
    '田七镇痛膏是咱们2个疗程套餐里送的一盒赠品，价值48元。'
    '它的作用是活血化瘀、祛风除湿、温经通络，哪酸哪疼'
    '（比如腰腿、肩臂、跌打损伤、风湿关节痛）不舒服时贴一贴舒缓，'
    '日常养护也方便。外贴患处，24~48小时换一次，用的是四面弹新工艺，'
    '皮肤敏感也能放心。\n\n'
    '这个赠送是咱们的优惠套餐专享福利哈，骨伤愈合剂是内服，'
    '调理筋骨损伤；田七镇痛膏外用贴敷，缓解局部肿痛。\n'
    '内服调养、外用舒缓，内外搭配，双管齐下，比单用一种效果更理想，'
    '现在套餐组合更划算。'
)
EXPECTED_INTRODUCTION = render_human_response('gift_intro', catalog=repurchase_sop.CATALOG_FACTS)
GIFT_QUESTION = '田七镇痛膏是什么，多少钱？'
PATHS = ('first_consultation', 'first_use_recommendation',
         'first_consultation_purchase', 'medication_before_purchase',
         'medication_with_purchase', 'preventive_care_consultation')
PROGRESS_FIELDS = (
    'slots', 'inherited_slots', 'asked', 'optional_asked_count',
    'package', 'offered_package', 'quoted_package', 'accepted_package', 'link_package',
    'gift_package', 'after_sales_started', 'shipping_answered',
    'receipt_reminder_sent', 'guide_delivered', 'receipt_reported',
    'usage_start_time', 'general_entry_delivered', 'followup_complete',
    'product_introduced', 'product_explained', 'treatment_asked',
    'introduced_key', 'product_overview_delivered', 'delivered_stages',
)


class FirstPurchaseGiftTests(unittest.TestCase):
    def source(self, path, *, delivered=False):
        if path == 'first_consultation':
            harness = helpers.RepurchaseTests()
            result = harness.call(text='我想了解一下')
        elif path == 'first_use_recommendation':
            harness = purchase_helpers.PurchaseQuestionTests()
            seed = dict(sales_facts={
                'used_before': u('used_before', '没用过恒古', 'declined'),
                'recommendation_intent': u('recommendation_intent', '请推荐一下'),
            }, slots={}, product_introduced=False, control='continue',
                phase='completed', outcome='complete')
            result = harness.native(sop_id=path, inherited_projection=seed)
        elif path == 'first_consultation_purchase':
            harness = consultation_helpers.ConsultationPurchaseTests()
            result = harness.enter('recommendation_intent')
        elif path == 'medication_before_purchase':
            harness = medication_helpers.OtherMedicationTests()
            result = harness.enter()
        elif path == 'medication_with_purchase':
            harness = purchase_helpers.PurchaseQuestionTests()
            result = harness.selected('first_use_other_medication')
        elif path == 'preventive_care_consultation':
            harness = preventive_helpers.PreventiveCareTests()
            result = harness.enter()
        else:
            raise AssertionError(path)
        if delivered:
            result = self.call(harness, result, action='delivered')
        return harness, result

    def call(self, harness, saved, updates=(), text=None, action='reply', control='continue'):
        legacy = saved and saved['sop_id'] == 'first_use_recommendation'
        route = (patch('reception_agent.consultation_purchase_eligible', return_value=False)
                 if legacy else nullcontext())
        with route:
            if isinstance(harness, purchase_helpers.PurchaseQuestionTests):
                message = text or '，'.join(x['value'] for x in updates) or '收到'
                return harness.reception(saved, message, updates, action=action,
                                         runner=helpers.Runner(updates, control))
            return harness.call(saved, updates=updates, text=text, action=action, control=control)

    def ask(self, harness, saved, *, action='reply', text=GIFT_QUESTION, extra=()):
        return self.call(harness, saved, updates=[u('gift_inquiry', text), *extra], action=action)

    def state(self, result):
        return next(step for step in result['run_state']['steps'] if 'sales_facts' in step)

    def progress(self, result):
        state = self.state(result)
        stable = {key: copy.deepcopy(state[key]) for key in PROGRESS_FIELDS if key in state}
        # A matching synthetic receipt may record the gift itself as delivered;
        # it must not deliver the introduction, quote or question it interrupted.
        if 'delivered_stages' in stable:
            stable['delivered_stages'] = [stage for stage in stable['delivered_stages']
                                          if stage != 'answer_gift_introduction']
        if state.get('purchase_state') is not None:
            purchase = state['purchase_state']
            stable['purchase_state'] = {
                key: copy.deepcopy(purchase[key]) for key in PROGRESS_FIELDS if key in purchase}
        return stable

    def assert_gift_answer(self, result):
        projection = result['projection']
        expected = gift_helpers.expected_gift_introduction(result)
        self.assertEqual(projection['stage'], 'answer_gift_introduction')
        self.assertEqual(projection['response_text'], CATALOG_FIRST_INTRODUCTION)
        self.assertEqual(result['human_response']['body'], expected)
        self.assertTrue(result['reply_text'] == expected
                        or result['reply_text'].startswith(expected + '\n\n'))
        self.assertIsNone(projection['question_target'])
        self.assertIsNone(expected_target(result))
        self.assertNotIn(repurchase_sop.ENTRY, result['reply_text'])
        self.assertNotIn(repurchase_sop.ORDER_ENTRY, result['reply_text'])

    def test_catalog_uses_full_first_purchase_text_and_keeps_repurchase_text(self):
        self.assertEqual(repurchase_sop.FIRST_PURCHASE_GIFT_INTRODUCTION, CATALOG_FIRST_INTRODUCTION)
        self.assertEqual(repurchase_sop.GIFT_INTRODUCTION, gift_helpers.EXPECTED_INTRODUCTION)
        self.assertEqual(
            CATALOG_FIRST_INTRODUCTION.replace('这个赠送是咱们的优惠套餐专享福利哈',
                                          '这个赠送是咱们会老客户复购的专享福利哈'),
            repurchase_sop.GIFT_INTRODUCTION)
        gift = repurchase_sop.CATALOG_FACTS['first_purchase_gift']
        self.assertEqual(gift['name'], '田七镇痛膏')
        self.assertEqual(gift['value_yuan'], 48)
        self.assertEqual(gift['introduction'], CATALOG_FIRST_INTRODUCTION)
        self.assertIsInstance(gift['source'], str)
        self.assertTrue(gift['source'].strip())

    def test_initial_intake_answers_without_inventing_use_history_or_completing_intake(self):
        harness = helpers.RepurchaseTests()
        answer = self.ask(harness, None)
        self.assertEqual(answer['sop_id'], 'first_consultation')
        self.assert_gift_answer(answer)
        self.assertNotIn('used_before', answer['projection']['sales_facts'])
        self.assertNotIn('package_choice', answer['projection']['sales_facts'])
        self.assertEqual(answer['projection']['asked'], [])
        self.assertNotEqual(answer['projection']['phase'], 'completed')
        self.assertFalse(answer.get('transition'))

    def test_reply_uses_specified_source_text_on_every_first_purchase_path(self):
        for path in PATHS:
            with self.subTest(path=path):
                harness, source = self.source(path)
                before = self.progress(source)
                answer = self.ask(harness, source)
                self.assert_gift_answer(answer)
                self.assertEqual(answer['sop_id'], source['sop_id'])
                self.assertEqual(answer['sop_run_id'], source['sop_run_id'])
                self.assertEqual(self.progress(answer), before)
                self.assertEqual(harness.runner.calls[-1][1]['catalog']['first_purchase_gift']['introduction'],
                                 CATALOG_FIRST_INTRODUCTION)

    def test_prepare_and_reply_prepared_reuse_analysis_and_full_fixed_text(self):
        for path in PATHS:
            with self.subTest(path=path):
                harness, source = self.source(path)
                prepared = self.ask(harness, source, action='prepare')
                self.assertEqual([stage for stage, _ in harness.runner.calls], ['analysis'])
                self.assertEqual(prepared['projection']['response_text'], CATALOG_FIRST_INTRODUCTION)
                self.assertEqual(self.progress(prepared), self.progress(source))
                payload = dict(copy.deepcopy(harness.payload), action='reply_prepared', prepared=prepared)
                runner = helpers.Runner()
                answer = asyncio.run(reception_agent.handle(payload, runner))
                self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
                self.assert_gift_answer(answer)
                self.assertEqual(answer['run_state'], prepared['run_state'])
                self.assertEqual(answer['sop_run_id'], source['sop_run_id'])

    def test_gift_receipt_does_not_deliver_interrupted_question_introduction_or_quote(self):
        for path in PATHS:
            with self.subTest(path=path):
                harness, source = self.source(path)
                before = self.progress(source)
                answer = self.ask(harness, source)
                delivered = self.call(harness, answer, action='delivered')
                self.assertEqual(self.progress(delivered), before)
                self.assertEqual(delivered['projection']['stage'], 'answer_gift_introduction')
                restored = json.loads(json.dumps(delivered, ensure_ascii=False))
                again = self.call(harness, restored, action='delivered')
                self.assertEqual(again['run_state'], delivered['run_state'])
                self.assertEqual(again['projection'], delivered['projection'])

    def test_gift_quantity_and_value_question_never_selects_two_courses(self):
        question = '田七镇痛膏价值48元吗，2个疗程送几盒？'
        for path in PATHS:
            with self.subTest(path=path):
                harness, source = self.source(path)
                before = self.progress(source)
                answer = self.ask(harness, source, text=question,
                                  extra=[u('price_inquiry', question)])
                self.assert_gift_answer(answer)
                self.assertEqual(self.progress(answer), before)
                self.assertEqual(answer['projection']['sales_facts'].get('package_choice'),
                                 source['projection']['sales_facts'].get('package_choice'))

    def test_gift_acknowledgement_does_not_confirm_quote_or_resume_prior_question(self):
        for path in PATHS:
            with self.subTest(path=path):
                harness, source = self.source(path, delivered=True)
                answer = self.call(harness, self.ask(harness, source), action='delivered')
                before = self.progress(answer)
                ack = self.call(harness, answer, updates=[u('quote_confirmation', '好')])
                self.assertEqual(ack['conversation_state']['mode'], 'natural')
                self.assertEqual(self.progress(ack), before)
                self.assertNotIn(repurchase_sop.ENTRY, ack['reply_text'])
                resumed = self.call(harness, ack, text='继续刚才的问题', control='resume')
                self.assertNotEqual(resumed['projection'].get('stage'), 'answer_gift_introduction')
                self.assertEqual(resumed['sop_run_id'], source['sop_run_id'])
                self.assertNotIn(repurchase_sop.ENTRY, resumed['reply_text'])

    def test_same_turn_real_package_change_is_saved_but_only_gift_is_answered(self):
        for path in ('first_use_recommendation', 'first_consultation_purchase',
                     'medication_with_purchase', 'preventive_care_consultation'):
            with self.subTest(path=path):
                harness, source = self.source(path)
                answer = self.ask(harness, source, extra=[u('package_choice', '改成4个疗程')])
                self.assert_gift_answer(answer)
                self.assertEqual(answer['projection']['sales_facts']['package_choice']['value'], '改成4个疗程')
                state = self.state(answer)
                purchase = state.get('purchase_state') or state
                self.assertEqual(purchase['package']['bottles'], 24)
                if 'accepted_package' in purchase:
                    self.assertEqual(purchase['accepted_package'], 'bottles_24')
                    self.assertIsNone(purchase['quoted_package'])
                    self.assertIsNone(purchase['link_package'])
                delivered = self.call(harness, answer, action='delivered')
                self.assertEqual(self.progress(delivered), self.progress(answer))

    def test_same_turn_real_order_report_sends_complete_guide_and_gift_answer(self):
        for path in ('first_use_recommendation', 'first_consultation_purchase', 'medication_with_purchase'):
            with self.subTest(path=path):
                harness, source = self.source(path)
                answer = self.ask(harness, source, extra=[u('order_reported', '已经买好了')])
                self.assertEqual(answer['projection']['stage'], 'send_usage_guide')
                self.assertIn(repurchase_sop.USAGE_GUIDE_TEXT, answer['reply_text'])
                expected_gift = gift_helpers.expected_gift_introduction(answer)
                self.assertIn(expected_gift, answer['reply_text'])
                self.assertEqual(answer['human_response']['body'], answer['reply_text'])
                self.assertEqual(answer['reply_text'].count('它的作用是活血化瘀、祛风除湿'), 1)
                self.assertEqual(answer['reply_text'].count(repurchase_sop.USAGE_GUIDE_TEXT), 1)
                self.assertIsNone(answer['projection']['question_target'])
                self.assertIsNone(expected_target(answer))
                self.assertNotIn(repurchase_sop.ENTRY, answer['reply_text'])
                self.assertNotIn(repurchase_sop.ORDER_ENTRY, answer['reply_text'])
                self.assertNotIn('？', answer['reply_text'])
                self.assertEqual(answer['sop_run_id'], source['sop_run_id'])
                state = self.state(answer)
                purchase = state.get('purchase_state') or state
                self.assertTrue(purchase['after_sales_started'])
                self.assertFalse(purchase['shipping_answered'])
                self.assertFalse(purchase['guide_delivered'])
                self.assertEqual(answer['projection']['sales_facts']['order_reported']['value'], '已经买好了')
                expected = self.progress(answer)
                for progress in (expected, expected.get('purchase_state', {})):
                    for key in ('receipt_reminder_sent', 'guide_delivered'):
                        if key in progress:
                            progress[key] = True
                delivered = self.call(harness, answer, action='delivered')
                self.assertEqual(self.progress(delivered), expected)
                self.assertEqual(delivered['projection']['stage'], 'wait_receipt_feedback')

    def test_same_turn_entry_request_waits_until_explicit_resume_with_and_without_selection(self):
        for path in ('first_use_recommendation', 'first_consultation_purchase', 'medication_with_purchase'):
            for selected in (False, True):
                with self.subTest(path=path, selected=selected):
                    harness, source = self.source(path)
                    if selected:
                        source = self.call(harness, source, updates=[u('package_choice', '我选4个疗程')])
                    elif path == 'medication_with_purchase':
                        # Start this medication-owned purchase state without a
                        # customer package choice, preserving its native owner.
                        source = harness.start('first_use_other_medication')
                    answer = self.ask(harness, source, extra=[u('request_link', '请给我购买入口')])
                    self.assert_gift_answer(answer)
                    self.assertEqual(answer['projection']['resume_stage'],
                                     'send_entry' if selected else 'send_general_entry')
                    delivered = self.call(harness, answer, action='delivered')
                    self.assertEqual(self.progress(delivered), self.progress(answer))
                    state = self.state(delivered)
                    purchase = state.get('purchase_state') or state
                    self.assertIsNone(purchase['link_package'])
                    self.assertFalse(purchase.get('general_entry_delivered', False))
                    resumed = self.call(harness, delivered, text='继续刚才的购买入口', control='resume')
                    self.assertEqual(resumed['projection']['stage'],
                                     'send_entry' if selected else 'send_general_entry')
                    self.assertIn(repurchase_sop.ENTRY, resumed['reply_text'])
                    completed = self.call(harness, resumed, action='delivered')
                    state = self.state(completed)
                    purchase = state.get('purchase_state') or state
                    if selected:
                        self.assertEqual(purchase['link_package'], 'bottles_24')
                    else:
                        self.assertTrue(purchase['general_entry_delivered'])
                        self.assertIsNone(purchase['accepted_package'])

    def test_current_gift_source_required_on_all_first_purchase_paths(self):
        sop_ids = ('first_consultation', 'first_use_recommendation', 'first_consultation_purchase',
                   'first_use_other_medication', 'preventive_care_consultation')
        for sop_id in sop_ids:
            with self.subTest(sop_id=sop_id):
                definition = intake_sop.REGISTRY[(sop_id, '1')]
                context = dict(prior_messages=[dict(role='user', content=GIFT_QUESTION)],
                               new_customer_message='我回来了')
                raw = dict(updates=[u('gift_inquiry', GIFT_QUESTION, source='prior:0')],
                           control='continue', control_evidence=None, optional_question=None,
                           turn_mode='sop', turn_evidence='我回来了')
                with self.assertRaises(ValueError):
                    reception_agent.validate_analysis(raw, context, None, definition)
                data = dict(context, allowed_fields=list(definition.fields),
                            optional_fields=list(definition.optional_fields))
                with self.assertRaises(ValueError):
                    reception_agent.schema_for('analysis', data).model_validate(raw)

    def test_native_reply_schema_rejects_repurchase_copy_truncation_and_questions(self):
        for path in PATHS:
            with self.subTest(path=path):
                harness, source = self.source(path)
                self.ask(harness, source)
                data = harness.runner.calls[-1][1]
                schema = reception_agent.schema_for('reply', data)
                validated = public_fixture(dict(text=EXPECTED_INTRODUCTION, asked_target=None))
                self.assertEqual(validated.text, EXPECTED_INTRODUCTION)
                for changed in (repurchase_sop.GIFT_INTRODUCTION,
                                EXPECTED_INTRODUCTION.replace('48元', '49元'),
                                EXPECTED_INTRODUCTION.split('\n\n')[0],
                                EXPECTED_INTRODUCTION + '您想买几个疗程？'):
                    with self.subTest(changed=changed[-30:]):
                        self.assertIsNone(schema)
                        self.assertEqual(public_fixture(dict(text=changed, asked_target=None)).text, (dict(text=changed, asked_target=None))["text"])
                self.assertIsNone(schema)
                self.assertEqual(public_fixture(dict(text=EXPECTED_INTRODUCTION, asked_target='quote_confirmation')).text, (dict(text=EXPECTED_INTRODUCTION, asked_target='quote_confirmation'))["text"])

    def test_48_yuan_value_is_not_added_to_other_first_purchase_price_stages(self):
        for path in ('first_use_recommendation', 'first_consultation_purchase', 'medication_with_purchase'):
            with self.subTest(path=path):
                harness, source = self.source(path)
                changed = self.call(harness, source, updates=[u('package_choice', '我买2个疗程')])
                self.assertEqual(changed['projection']['stage'], 'send_entry')
                payload = copy.deepcopy(harness.payload)
                altered = changed['reply_text'] + '田七镇痛膏价值48元。'
                generated = assert_public_or_identity(self, lambda: asyncio.run(reception_agent.handle(payload, helpers.Runner([u('package_choice', '我买2个疗程')], text=altered))))

    def test_final_reply_validation_rejects_repurchase_copy_and_shortened_gift_text(self):
        for path in PATHS:
            with self.subTest(path=path):
                harness, source = self.source(path)
                prepared = self.ask(harness, source, action='prepare')
                payload = dict(copy.deepcopy(harness.payload), action='reply_prepared', prepared=prepared)
                for changed in (repurchase_sop.GIFT_INTRODUCTION, '田七镇痛膏价值48元。'):
                    with self.subTest(changed=changed[-20:]):
                        generated = assert_public_or_identity(self, lambda: asyncio.run(reception_agent.handle(payload, helpers.Runner(text=changed))))

    def test_repurchase_and_first_purchase_use_the_same_specified_source_text(self):
        harness = helpers.RepurchaseTests()
        source = harness.enter(choice='买2个疗程')
        answer = harness.call(source, updates=[u('gift_inquiry', GIFT_QUESTION)])
        self.assertEqual(answer['sop_id'], repurchase_sop.SOP_ID)
        self.assertEqual(answer['human_response']['body'], gift_helpers.EXPECTED_INTRODUCTION)
        self.assertTrue(answer['reply_text'].startswith(EXPECTED_INTRODUCTION))


if __name__ == '__main__':
    unittest.main()

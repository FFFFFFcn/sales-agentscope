from reception_test_support import expected_target, legacy_quote
"""Acceptance dialogue regressions with injected analysis and synthetic receipts."""
import copy
import unittest

import test_repurchase_sop as helpers
from repurchase_sop import (CATALOG, ENTRY, PRODUCT_INTRODUCTION, RepurchaseState,
                            RepurchaseStep, SAFE_NEGATIVE_ROUTE, response)

u = helpers.u


class RepurchaseDialogueTests(unittest.TestCase):
    def setUp(self):
        self.harness = helpers.RepurchaseTests()

    def delivered(self, result):
        return self.harness.call(result, action='delivered')

    def state(self, result):
        return result['run_state']['steps'][0]

    def assert_answer(self, result, stage):
        self.assertEqual(result['projection']['stage'], stage)
        self.assertIsNone(result['projection']['question_target'])
        if stage == 'product_intro':
            self.assertEqual(expected_target(result), 'product_ack')
        else:
            self.assertIsNone(expected_target(result))
        self.assertNotIn(ENTRY, result['reply_text'])
        body = helpers.assert_owner_response(self, result)
        self.assertTrue(result['reply_text'].startswith(body))
        suffix = result['reply_text'][len(body):]
        self.assertLessEqual(suffix.count('？') + suffix.count('?'), 1)
        self.assertNotIn('先拿 1 个疗程', result['reply_text'])

    def quote(self, delivered=False):
        result = legacy_quote(self.harness.enter(choice='买2个疗程'))
        return self.delivered(result) if delivered else result

    def test_recommendation_explains_direction_before_complete_quote(self):
        offer = self.harness.enter()
        helpers.assert_owner_response(self, offer, 'positive_feedback')
        helpers.assert_owner_response(self, offer, 'two_course_recommendation')
        for value in ('2疗程', '12瓶', '24天', '852元', '1068元', '216元'):
            self.assertIn(value, ''.join(offer['reply_text'].split()))
        self.assertIsNone(offer['projection']['accepted_package'])
        self.assertIsNone(offer['projection']['offered_package'])
        self.assertIsNone(offer['projection']['quoted_package'])
        offer = self.delivered(offer)
        self.assertEqual(offer['projection']['offered_package'], 'bottles_12')
        quote = self.harness.call(offer, updates=[u('package_acceptance', '这个套餐可以')])
        self.assertEqual(quote['projection']['stage'], 'send_entry')
        self.assertIn(ENTRY, quote['reply_text'])
        helpers.assert_owner_response(self, quote, 'two_course_price')
        for value in ('852元', '1068元', '216元', '1盒价值48元的田七镇痛膏'):
            self.assertIn(value, ''.join(quote['reply_text'].split()))

    def test_price_objection_keeps_original_package_and_selection(self):
        quote = self.quote(delivered=True)
        before = self.state(quote)
        answer = self.harness.call(quote, updates=[u('price_objection', '这么贵啊')])
        self.assert_answer(answer, 'price_objection')
        self.assertIn('一次性买会觉得贵', answer['reply_text'])
        helpers.assert_owner_response(self, answer, 'price_objection')
        self.assertEqual(answer['projection']['package']['unit_price'], 71)
        self.assertEqual(answer['projection']['resume_stage'], 'quote_package')
        self.assertEqual(answer['projection']['package'], CATALOG[4])
        sent = self.delivered(answer)
        for key in ('offered_package', 'quoted_package', 'accepted_package', 'link_package'):
            self.assertEqual(self.state(sent)[key], before[key])
        acknowledged = self.harness.call(sent, text='知道了')
        self.assertEqual(acknowledged['conversation_state']['mode'], 'natural')
        resumed = self.harness.call(acknowledged, text='继续刚才的套餐说明', control='resume')
        self.assertEqual(resumed['projection']['stage'], 'quote_package')
        self.assertEqual(resumed['projection']['package']['bottles'], 12)

    def test_asking_about_one_course_effect_is_not_a_package_choice(self):
        quote = self.quote(delivered=True)
        answer = self.harness.call(quote, updates=[u('efficacy_inquiry', '1个疗程有效吗')])
        self.assert_answer(answer, 'efficacy_answer')
        self.assertEqual(answer['projection']['package']['bottles'], 12)
        self.assertEqual(answer['projection']['sales_facts']['package_choice']['value'], '买2个疗程')
        helpers.assert_owner_response(self, answer, 'efficacy_answer')
        repeated = self.harness.call(self.delivered(answer),
                                     updates=[u('efficacy_inquiry', '吃完1个疗程后能治好吗')])
        self.assert_answer(repeated, 'efficacy_answer')
        self.assertEqual(repeated['projection']['resume_stage'], 'quote_package')

    def test_product_answer_does_not_deliver_the_interrupted_offer(self):
        offer = self.harness.enter()
        answer = self.harness.call(offer, updates=[u('product_intro_request', '先介绍一下产品')])
        self.assert_answer(answer, 'product_intro')
        helpers.assert_owner_response(self, answer, 'product_intro')
        self.assertEqual(answer['projection']['resume_stage'], 'offer_package')
        answer = self.delivered(answer)
        self.assertIsNone(answer['projection']['offered_package'])
        self.assertIsNone(answer['projection']['quoted_package'])
        acknowledged = self.harness.call(answer, updates=[u('package_acceptance', '好')])
        self.assertEqual(acknowledged['conversation_state']['mode'], 'sop')
        self.assertIn(u('product_ack', '好'), acknowledged['analysis']['updates'])
        self.assertNotIn('package_acceptance', [item['field'] for item in acknowledged['analysis']['updates']])
        self.assertNotIn('package_acceptance', acknowledged['projection']['sales_facts'])
        for field in ('accepted_package', 'quoted_package', 'link_package'):
            self.assertEqual(acknowledged['projection'].get(field), answer['projection'].get(field), field)
        self.assertNotIn(ENTRY, acknowledged['reply_text'])
        resumed = self.harness.call(acknowledged, text='继续刚才的套餐说明', control='resume')
        self.assertEqual(resumed['projection']['stage'], 'offer_package')
        self.assertIsNone(resumed['projection']['accepted_package'])

    def test_efficacy_answer_does_not_deliver_the_interrupted_quote(self):
        answer = self.harness.call(self.quote(), updates=[u('efficacy_inquiry', '能治好吗')])
        self.assert_answer(answer, 'efficacy_answer')
        answer = self.delivered(answer)
        self.assertIsNone(answer['projection']['quoted_package'])
        acknowledged = self.harness.call(answer, updates=[u('quote_confirmation', '好')])
        self.assertEqual(acknowledged['conversation_state']['mode'], 'natural')
        self.assertNotIn(ENTRY, acknowledged['reply_text'])
        premature = self.harness.call(acknowledged, text='继续刚才的报价', control='resume')
        self.assertEqual(premature['projection']['stage'], 'quote_package')
        self.assertNotIn(ENTRY, premature['reply_text'])

    def test_direct_price_question_preserves_unfinished_followup(self):
        followup = self.harness.enter(courses=False)
        answer = self.harness.call(followup, updates=[u('price_inquiry', '多少钱')])
        self.assert_answer(answer, 'price_answer')
        self.assertIn('852 元', answer['reply_text'])
        self.assertEqual(answer['projection']['resume_stage'], 'collect_courses')
        self.assertIsNone(self.state(answer)['package'])
        sent = self.delivered(answer)
        self.assertNotIn('used_courses', self.state(sent)['asked'])
        self.assertIsNone(sent['projection']['quoted_package'])
        acknowledged = self.harness.call(sent, text='知道了')
        self.assertEqual(acknowledged['conversation_state']['mode'], 'natural')
        resumed = self.harness.call(acknowledged, text='继续刚才的使用回访', control='resume')
        self.assertEqual(resumed['projection']['stage'], 'collect_courses')

    def test_price_question_about_one_course_does_not_select_it(self):
        quote = self.quote(delivered=True)
        answer = self.harness.call(quote, updates=[u('price_inquiry', '1个疗程多少钱')])
        self.assert_answer(answer, 'price_answer')
        self.assertIn('6 瓶', answer['reply_text'])
        self.assertIn('456 元', answer['reply_text'])
        self.assertEqual(self.state(answer)['package']['bottles'], 12)
        self.assertEqual(self.state(answer)['accepted_package'], 'bottles_12')
        acknowledged = self.harness.call(self.delivered(answer), text='知道了')
        self.assertEqual(acknowledged['conversation_state']['mode'], 'natural')
        resumed = self.harness.call(acknowledged, text='继续刚才的报价', control='resume')
        self.assertEqual(resumed['projection']['package']['bottles'], 12)
        single = self.harness.call(quote, updates=[u('price_inquiry', '单瓶多少钱')])
        self.assertIn('76 元', single['reply_text'])
        self.assertEqual(self.state(single)['package']['bottles'], 12)

    def test_product_answer_reuses_completed_followup(self):
        offer = self.delivered(self.harness.enter())
        answer = self.harness.call(offer, updates=[u('product_intro_request', '有什么作用')])
        sent = self.delivered(answer)
        self.assertEqual(sent['projection']['offered_package'], 'bottles_12')
        resumed = self.harness.call(sent, text='介绍清楚了')
        self.assertEqual(resumed['projection']['stage'], 'offer_package')
        self.assertEqual(resumed['projection']['sales_facts']['used_courses'],
                         offer['projection']['sales_facts']['used_courses'])

    def test_real_explicit_quantity_change_resets_quote_even_during_question(self):
        quote = self.quote(delivered=True)
        answer = self.harness.call(quote, updates=[u('package_choice', '改成1个疗程'),
                                                  u('efficacy_inquiry', '能治好吗')])
        self.assert_answer(answer, 'efficacy_answer')
        self.assertEqual(answer['projection']['package']['bottles'], 6)
        self.assertIsNone(answer['projection']['quoted_package'])
        acknowledged = self.harness.call(self.delivered(answer), text='知道了')
        self.assertEqual(acknowledged['conversation_state']['mode'], 'natural')
        resumed = self.harness.call(acknowledged, text='继续刚才的报价', control='resume')
        self.assertEqual(resumed['projection']['stage'], 'quote_package')
        self.assertIn('456 元', resumed['reply_text'])

    def test_stop_handoff_and_safety_precede_product_question(self):
        for control in ('pause', 'stop', 'handoff'):
            with self.subTest(control=control):
                result = self.harness.call(self.quote(),
                    updates=[u('product_intro_request', '先介绍产品')],
                    text='先介绍产品，我要暂停并转人工', control=control)
                self.assertEqual(result['projection']['stage'], control)
                self.assertNotIn(PRODUCT_INTRODUCTION, result['reply_text'])
        result = self.harness.call(self.quote(), updates=[u('safety_issue', '用了症状加重'),
                                                         u('efficacy_inquiry', '能治好吗')])
        self.assertEqual(result['projection']['stage'], 'safety')

    def test_product_question_does_not_confirm_shipping_delivery(self):
        quote = self.quote()
        shipping = self.harness.call(quote, updates=[u('shipping_inquiry', '什么时候发货')])
        answer = self.harness.call(shipping, updates=[u('product_intro_request', '介绍一下产品')])
        self.assert_answer(answer, 'product_intro')
        sent = self.delivered(answer)
        self.assertFalse(sent['projection']['shipping_answered'])
        resumed = self.harness.call(sent, updates=[u('shipping_inquiry', '什么时候发货')])
        self.assertEqual(resumed['projection']['stage'], 'shipping_info')


class SafeNegativeInheritanceTests(unittest.TestCase):
    def seed(self, updates=(), inherited_sop_id='consultation_negative_feedback', **overrides):
        facts = {'used_before': u('used_before', '用过'),
                 'negative_feedback': u('negative_feedback', '没有改善'),
                 'safety_issue': u('safety_issue', '没有用后不适', 'declined')}
        seed = dict(sales_facts=facts, slots={}, route_source=SAFE_NEGATIVE_ROUTE,
                    followup_complete=True, package=copy.deepcopy(CATALOG[4]),
                    offered_package='bottles_12', quoted_package=None,
                    accepted_package=None, link_package=None)
        seed.update(overrides)
        payload = dict(action='advance', binding=dict(request_id='synthetic-safe-1', through_seq=1),
                       inherited_sop_id=inherited_sop_id, inherited_projection=seed,
                       analysis=dict(updates=list(updates), control='continue'))
        state = RepurchaseState()
        RepurchaseStep(payload).apply(state)
        return state

    def test_safe_negative_keeps_actual_feedback_and_delivered_offer(self):
        state = self.seed([u('package_acceptance', '这个套餐可以')])
        self.assertEqual(state.route_source, SAFE_NEGATIVE_ROUTE)
        self.assertEqual(state.stage, 'send_entry')
        self.assertEqual(state.accepted_package, 'bottles_12')
        self.assertEqual(state.sales_facts['negative_feedback']['value'], '没有改善')
        self.assertNotIn('positive_feedback', state.sales_facts)
        self.assertIn('852 元', response(state))

    def test_route_marker_alone_does_not_bypass_negative_feedback(self):
        state = self.seed([u('package_acceptance', '好')], inherited_sop_id='first_consultation')
        self.assertEqual(state.route_source, 'normal')
        self.assertEqual(state.stage, 'negative_feedback')

    def test_new_negative_feedback_or_safety_blocks_safe_continuation(self):
        for update, expected in ((u('negative_feedback', '现在还是没有改善'), 'negative_feedback'),
                                 (u('safety_issue', '用后更痛了'), 'safety')):
            with self.subTest(field=update['field']):
                state = self.seed([update, u('request_link', '发链接')])
                self.assertEqual(state.stage, expected)
                self.assertNotIn(ENTRY, response(state))

    def test_inherited_catalog_or_progress_mismatch_is_rejected(self):
        bad = copy.deepcopy(CATALOG[4])
        bad['total'] = 1
        with self.assertRaisesRegex(ValueError, 'catalog'):
            self.seed(package=bad)
        with self.assertRaisesRegex(ValueError, 'progress'):
            self.seed(quoted_package='bottles_6')


if __name__ == '__main__':
    unittest.main()

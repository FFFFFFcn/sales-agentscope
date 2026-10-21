"""Full usage instructions with synthetic model output and delivery observations."""
import asyncio
import copy
import unittest
from unittest.mock import patch

from reception_agent import schema_for
from reception_test_support import handle
from repurchase_sop import GUIDE, USAGE_GUIDE_TEXT, ORDER_ENTRY
from test_repurchase_sop import u
import test_repurchase_sop as repurchase_fixtures
import test_first_use_sop as first_use_fixtures
import test_consultation_purchase_sop as consultation_fixtures
import test_other_medication_purchase_flow as medication_fixtures
from test_reply_guidance import GuidanceRunner


FULL_GUIDE = GUIDE['intro'] + '\n\n' + USAGE_GUIDE_TEXT


class UsageGuideInquiryTests(unittest.TestCase):
    call = repurchase_fixtures.RepurchaseTests.call

    def seed(self, kind='consultation', shipping=True):
        if kind == 'consultation':
            fixture = consultation_fixtures.ConsultationPurchaseTests()
            result = fixture.call(updates=fixture.unused_updates())
        elif kind == 'first_use':
            fixture = first_use_fixtures.FirstUseTests()
            result = fixture.enter()
        elif kind == 'medication':
            fixture = medication_fixtures.OtherMedicationPurchaseFlowTests()
            result = fixture.quoted()
        else:
            fixture = repurchase_fixtures.RepurchaseTests()
            result = fixture.enter()
        self.seq = max(getattr(self, 'seq', 0), result['binding']['through_seq'])
        result = self.call(result, action='delivered')
        if shipping:
            result = self.call(result, updates=[u('shipping_inquiry', '物流在哪里看')])
            result = self.call(result, action='delivered')
        return result

    def purchase_state(self, result):
        state = result['run_state']['steps'][-1]
        return state.get('purchase_state') or state

    def test_all_three_triggers_send_the_entire_fixed_guide(self):
        for kind in ('consultation', 'first_use', 'repurchase', 'medication'):
            for field, text in (('order_reported', '我已经下单了'),
                                ('receipt_reported', '收到货了'),
                                ('usage_guide_inquiry', '收到货怎么吃')):
                for action in ('reply', 'prepare'):
                    with self.subTest(kind=kind, field=field, action=action):
                        saved = self.seed(kind)
                        before = copy.deepcopy(saved)
                        result = self.call(saved, updates=[u(field, text)], action=action)
                        if action == 'prepare':
                            self.assertIsNone(result['reply_text'])
                            command = dict(self.payload, action='reply_prepared', prepared=result)
                            result = asyncio.run(handle(command, GuidanceRunner()))
                        self.assertEqual(result['reply_text'], FULL_GUIDE)
                        self.assertEqual(result['projection']['stage'],
                                         'answer_usage_guide' if field == 'usage_guide_inquiry' else 'send_usage_guide')
                        self.assertEqual(result['sop_id'], saved['sop_id'])
                        self.assertEqual(result['sop_run_id'], saved['sop_run_id'])
                        self.assertIsNone(result['projection']['question_target'])
                        self.assertEqual(result['projection']['usage_guide_text'], USAGE_GUIDE_TEXT)
                        self.assertFalse(self.purchase_state(result)['guide_delivered'])
                        for milestone in ('accepted_package', 'quoted_package', 'link_package'):
                            self.assertEqual(result['projection'][milestone], saved['projection'][milestone])
                        self.assertEqual(saved, before)
                        if field == 'usage_guide_inquiry':
                            self.assertFalse(result['projection']['receipt_reported'])
                            self.assertIsNone(result['projection']['usage_start_time'])

    def test_usage_question_also_interrupts_unfinished_intake(self):
        for update in (u('usage_guide_inquiry', '怎么喝，需要忌口吗'),
                       u('order_reported', '我下单了'), u('receipt_reported', '已经收到了')):
            with self.subTest(field=update['field']):
                saved = self.call(updates=[u('location', '腰部')])
                question = saved['projection']['question_target']
                result = self.call(saved, updates=[update])
                self.assertEqual(result['sop_id'], 'first_consultation')
                self.assertEqual(result['reply_text'], FULL_GUIDE)
                self.assertIsNone(result['projection']['question_target'])
                self.assertEqual(result['conversation_state']['held_question'], question)

    def test_legacy_route_label_still_answers_how_to_take_it(self):
        result = self.call(self.seed(), updates=[u('dosage_form_inquiry', '收到货怎么吃')])
        self.assertEqual(result['projection']['stage'], 'answer_usage_guide')
        self.assertEqual(result['reply_text'], FULL_GUIDE)
        self.assertFalse(result['projection']['receipt_reported'])

    def test_guide_delivery_observation_is_required_and_idempotent(self):
        saved = self.seed('medication')
        result = self.call(saved, updates=[u('usage_guide_inquiry', '怎么吃')])
        # The production receipt action alone records the formal delivery;
        # it does not infer the body's SOP action.
        command = dict(action='delivered', saved=copy.deepcopy(result), binding=result['binding'],
                       sop_id=result['sop_id'], sop_version='1',
                       delivery_receipt=dict(message_id='formal-guide', seq=101))
        receipt_only = asyncio.run(__import__('reception_agent').handle(command))
        self.assertFalse(self.purchase_state(receipt_only)['guide_delivered'])
        delivered = self.call(result, action='delivered')
        self.assertTrue(self.purchase_state(delivered)['guide_delivered'])
        self.assertTrue(self.purchase_state(delivered)['receipt_reminder_sent'])
        self.assertFalse(delivered['projection']['receipt_reported'])
        self.assertIsNone(delivered['projection']['usage_start_time'])
        self.assertEqual(delivered['run_state'], self.call(delivered, action='delivered')['run_state'])
        again = self.call(delivered, updates=[u('usage_guide_inquiry', '再发一下服用指南')])
        self.assertEqual(again['reply_text'], FULL_GUIDE)

    def test_prepared_body_is_frozen_and_ack_does_not_accept_a_quote(self):
        saved = self.seed(shipping=False)
        saved = self.call(saved, updates=[u('price_inquiry', '两个疗程多少钱')])
        saved = self.call(saved, action='delivered')
        prepared = self.call(saved, updates=[u('usage_guide_inquiry', '怎么吃')], action='prepare')
        command = dict(self.payload, action='reply_prepared', prepared=prepared)
        with patch('repurchase_sop.USAGE_GUIDE_TEXT', '后续配置'):
            result = asyncio.run(handle(command, GuidanceRunner()))
        self.assertEqual(result['reply_text'], FULL_GUIDE)
        delivered = self.call(result, action='delivered')
        bad = GuidanceRunner([u('quote_confirmation', '好')], validate_schema=False)
        self.call(delivered, text='好')
        ack = asyncio.run(handle(self.payload, bad))
        self.assertEqual(ack['analysis']['updates'], [])
        self.assertIsNone(ack['projection']['accepted_package'])
        self.assertIsNone(ack['projection']['link_package'])
        resumed = self.call(ack, updates=[u('price_inquiry', '一个疗程多少钱')])
        self.assertEqual(resumed['projection']['stage'], 'price_answer')
        self.assertIsNone(resumed['projection']['accepted_package'])

    def test_receipt_and_usage_time_are_saved_but_not_inferred_from_question(self):
        result = self.call(self.seed(), updates=[u('receipt_reported', '收到货了'),
            u('usage_guide_inquiry', '怎么吃'), u('usage_started', '已经开始喝了'),
            u('usage_start_time', '今天早上开始的')])
        self.assertEqual(result['reply_text'], FULL_GUIDE)
        self.assertTrue(result['projection']['receipt_reported'])
        self.assertEqual(result['projection']['usage_start_time']['value'], '今天早上开始的')
        result = self.call(result, action='delivered')
        result = self.call(result, text='我记住了')
        self.assertEqual(result['projection']['usage_start_time']['value'], '今天早上开始的')

    def test_order_plus_logistics_sends_both_answers(self):
        result = self.call(self.seed('repurchase'), updates=[u('order_reported', '买好了'),
                                                u('shipping_inquiry', '什么时候发货')])
        self.assertIn('下午6点前', result['reply_text'])
        self.assertIn(ORDER_ENTRY, result['reply_text'])
        self.assertIn(FULL_GUIDE, result['reply_text'])
        delivered = self.call(result, action='delivered')
        self.assertTrue(delivered['projection']['shipping_answered'])
        self.assertEqual(delivered['projection']['usage_guide_status'], 'sent')

    def test_safety_handoff_and_refund_remain_priorities(self):
        saved = self.seed()
        safety = self.call(saved, updates=[u('usage_guide_inquiry', '怎么吃'),
                                          u('safety_issue', '喝后全身过敏')])
        self.assertEqual(safety['projection']['stage'], 'safety')
        handoff = self.call(saved, updates=[u('usage_guide_inquiry', '怎么吃')],
                            text='怎么吃，我要人工', control='handoff')
        self.assertEqual(handoff['projection']['stage'], 'handoff')
        refund = self.call(saved, updates=[u('usage_guide_inquiry', '怎么吃'),
                                          u('refund_request', '我要退款')])
        self.assertEqual(refund['sop_id'], 'refund_after_sales')

    def test_historical_usage_request_is_not_a_current_trigger(self):
        saved = self.seed()
        self.call(saved, updates=[u('usage_guide_inquiry', '怎么吃')])
        command = copy.deepcopy(self.payload)
        command['context'].update(prior_messages=[dict(role='user', content='怎么吃')],
                                  new_customer_message='我再了解一下')
        update = u('usage_guide_inquiry', '怎么吃', source='prior:0')
        data = dict(command['context'], allowed_fields=['usage_guide_inquiry'], optional_fields=[])
        with self.assertRaisesRegex(ValueError, 'request_requires_current_evidence'):
            schema_for('analysis', data).model_validate(dict(updates=[update], control='continue',
                control_evidence=None, optional_question=None, turn_mode='sop', turn_evidence='我再了解一下'))


if __name__ == '__main__':
    unittest.main()

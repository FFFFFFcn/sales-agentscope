from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target
"""Repeat-purchase shipping and receipt dialogue, using the native SOP engine."""
import copy
import unittest
from unittest.mock import patch
import test_repurchase_sop as fixtures
from test_repurchase_sop import u
from repurchase_sop import ORDER_ENTRY, ENTRY, USAGE_GUIDE_TEXT


class AfterSalesTests(unittest.TestCase):
    def setUp(self):
        self.harness = fixtures.RepurchaseTests()
        self.start = self.harness.enter(choice='买2个疗程')

    def shipping(self):
        return self.harness.call(self.start, updates=[u('shipping_inquiry', '什么时候发货')])

    def reminder(self):
        result = self.harness.call(self.shipping(), action='delivered')
        return self.harness.call(result, updates=[u('shipping_ack', 'ok')])

    def test_order_report_sends_guide_and_shipping_questions_answer_without_order_gate(self):
        ordered = self.harness.call(self.start, updates=[u('order_reported', '买好了')])
        self.assertEqual(ordered['projection']['stage'], 'send_usage_guide')
        self.assertIn(USAGE_GUIDE_TEXT, ordered['reply_text'])
        self.assertNotIn(ENTRY, ordered['reply_text'])
        self.assertEqual(ordered['sop_run_id'], self.start['sop_run_id'])
        self.assertFalse(ordered['run_state']['steps'][0]['guide_delivered'])
        for update in (u('shipping_inquiry', '什么时候发货'),
                       u('shipping_inquiry', '物流在哪里看')):
            result = self.harness.call(self.start, updates=[update])
            self.assertEqual(result['projection']['stage'], 'shipping_info')
            self.assertIn(ORDER_ENTRY, result['reply_text'])
            self.assertNotIn(ENTRY, result['reply_text'])
            self.assertIn('下午6点前', result['reply_text'])
            self.assertEqual(result['sop_run_id'], self.start['sop_run_id'])

    def test_ack_sends_configured_guide_then_waits_for_feedback(self):
        result = self.reminder()
        self.assertEqual(result['projection']['stage'], 'send_usage_guide')
        self.assertEqual(result['projection']['usage_guide_status'], 'ready')
        self.assertIn('收到货跟我说', result['reply_text'])
        self.assertIn('完整服用指南', result['reply_text'])
        self.assertIn('饭后半小时', result['reply_text'])
        result = self.harness.call(result, action='delivered')
        self.assertEqual(result['projection']['stage'], 'wait_receipt_feedback')
        result = self.harness.call(result, text='谢谢')
        self.assertEqual(result['projection']['stage'], 'wait_receipt_feedback')
        self.assertNotIn(ORDER_ENTRY, result['reply_text'])

    def test_shipping_delivery_and_repeat_receipt_are_idempotent(self):
        shipping = self.shipping()
        premature = self.harness.call(shipping, updates=[u('shipping_ack', 'ok')])
        self.assertEqual(premature['projection']['stage'], 'shipping_info')
        delivered = self.harness.call(shipping, action='delivered')
        twice = self.harness.call(delivered, action='delivered')
        self.assertEqual(delivered['run_state'], twice['run_state'])
        self.assertTrue(delivered['projection']['shipping_answered'])

    def test_receipt_then_explicit_usage_time_is_saved_in_same_run(self):
        waiting = self.harness.call(self.reminder(), action='delivered')
        receipt = self.harness.call(waiting, updates=[u('receipt_reported', '收到了')])
        self.assertEqual(receipt['projection']['stage'], 'send_usage_guide')
        self.assertIn(USAGE_GUIDE_TEXT, receipt['reply_text'])
        self.assertIsNone(expected_target(receipt))
        self.assertIsNone(receipt['projection']['usage_start_time'])
        receipt = self.harness.call(receipt, action='delivered')
        usage = self.harness.call(receipt, updates=[u('usage_started', '已经开始吃了')])
        self.assertEqual(usage['projection']['stage'], 'ask_usage_time')
        usage = self.harness.call(usage, action='delivered')
        recorded = self.harness.call(usage, updates=[u('usage_start_time', '今天早上开始吃的')])
        self.assertEqual(recorded['projection']['stage'], 'usage_time_recorded')
        fact = recorded['projection']['usage_start_time']
        self.assertEqual(fact['value'], '今天早上开始吃的')
        self.assertEqual(fact['request_id'], recorded['binding']['request_id'])
        restored = self.harness.call(copy.deepcopy(recorded), text='知道了')
        self.assertEqual(restored['projection']['usage_start_time'], fact)
        self.assertEqual(restored['sop_run_id'], waiting['sop_run_id'])

    def test_not_started_waits_and_shipping_can_be_asked_again(self):
        waiting = self.harness.call(self.reminder(), action='delivered')
        receipt = self.harness.call(waiting, updates=[u('receipt_reported', '收到了')])
        result = self.harness.call(receipt, updates=[u('usage_started', '还没开始', 'declined')])
        self.assertEqual(result['projection']['stage'], 'wait_receipt_feedback')
        self.assertIsNone(expected_target(result))
        fresh = self.harness.call(self.shipping(), action='delivered')
        result = self.harness.call(fresh, updates=[u('shipping_inquiry', '物流在哪里')])
        self.assertEqual(result['projection']['stage'], 'shipping_info')

    def test_guide_can_be_filled_without_changing_nodes(self):
        with patch('repurchase_sop.USAGE_GUIDE_TEXT', '已确认的使用指南正文'):
            result = self.reminder()
            self.assertIn('已确认的使用指南正文', result['reply_text'])
            delivered = self.harness.call(result, action='delivered')
            self.assertEqual(delivered['projection']['usage_guide_status'], 'sent')
            self.assertEqual(delivered['projection']['stage'], 'wait_receipt_feedback')

    def test_pending_guide_keeps_receipt_dialogue_running(self):
        with patch('repurchase_sop.USAGE_GUIDE_TEXT', None):
            result = self.reminder()
            self.assertNotIn('指南', result['reply_text'])
            self.assertEqual(result['projection']['usage_guide_status'], 'pending_material')
            result = self.harness.call(result, action='delivered')
            self.assertEqual(result['projection']['stage'], 'wait_receipt_feedback')

    def test_direct_receipt_and_multi_fact_turn_skip_completed_nodes(self):
        for updates in ([u('receipt_reported', '收到了')],
                        [u('order_reported', '买好了'), u('receipt_reported', '收到了'),
                         u('usage_started', '开始用了'), u('usage_start_time', '今天开始用')]):
            result = self.harness.call(self.start, updates=updates)
            self.assertEqual(result['projection']['stage'], 'send_usage_guide')
            self.assertIn(USAGE_GUIDE_TEXT, result['reply_text'])
            self.assertTrue(result['projection']['receipt_reported'])
            if len(updates) > 1:
                self.assertEqual(result['projection']['usage_start_time']['value'], '今天开始用')
            self.assertNotIn(ORDER_ENTRY, result['reply_text'])

    def test_receipt_and_usage_corrections_clear_superseded_time(self):
        received = self.harness.call(self.start, updates=[u('receipt_reported', '收到了'),
                                                         u('usage_start_time', '今天开始用')])
        for update in (u('receipt_reported', '其实还没收到', 'declined'),
                       u('usage_started', '其实还没开始用', 'declined')):
            corrected = self.harness.call(received, updates=[update])
            self.assertEqual(corrected['projection']['stage'], 'wait_receipt_feedback')
            self.assertIsNone(corrected['projection']['usage_start_time'])
            self.assertNotIn('已记录', corrected['reply_text'])

    def test_missing_guide_body_is_rejected_and_delivery_uses_frozen_material(self):
        import asyncio
        from reception_agent import handle
        shipping = self.harness.call(self.shipping(), action='delivered')
        prepared = self.harness.call(shipping, updates=[u('shipping_ack', 'ok')], action='prepare')
        payload = copy.deepcopy(self.harness.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, fixtures.Runner(text='收到货后跟我说。'))))
        result = asyncio.run(handle(payload, fixtures.Runner()))
        with patch('repurchase_sop.USAGE_GUIDE_TEXT', None):
            delivered = self.harness.call(result, action='delivered')
            self.assertEqual(delivered['projection']['usage_guide_status'], 'sent')

    def test_pause_is_preserved_in_after_sales(self):
        result = self.harness.call(self.shipping(), text='先暂停', control='pause')
        self.assertEqual(result['projection']['stage'], 'pause')
        self.assertNotIn(ORDER_ENTRY, result['reply_text'])


if __name__ == '__main__':
    unittest.main()

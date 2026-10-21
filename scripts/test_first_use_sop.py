"""First-use transitions through the real SOPEngine with injected model output."""
import asyncio
import copy
import unittest
import test_repurchase_sop as support
from test_repurchase_sop import Runner, u, assert_owner_response
from intake_sop import FIELDS, OPTIONAL
from reception_test_support import handle
from consultation_purchase_sop import SOP_ID, ENTRY


class FirstUseTests(unittest.TestCase):
    call = support.RepurchaseTests.call

    def enter(self, intent=True, used=False, action='reply'):
        values = ['膝盖', '半年', '酸痛', '没有确诊', '没用药', '用过恒古' if used else '没有用过恒古']
        updates = [u(f, v) for f, v in zip(FIELDS, values)]
        updates += [u(f, '没有' + f) for f in OPTIONAL]
        updates += [u('used_before', '用过恒古' if used else '没有用过恒古', 'answered' if used else 'declined')]
        if intent:
            updates += [u('recommendation_intent', '推荐用药')]
        return self.call(updates=updates, action=action)

    def delivered(self, result):
        return self.call(result, action='delivered')

    def test_completed_intake_with_unused_history_starts_introduction(self):
        automatic = self.enter(intent=False)
        self.assertEqual(automatic['sop_id'], SOP_ID)
        self.assertEqual(automatic['projection']['stage'], 'introduce_product')
        self.assertEqual(automatic['transition']['reason'], 'first_use_introduction')
        self.assertNotIn('recommendation_intent', automatic['projection']['sales_facts'])
        self.assertEqual(self.enter(used=True)['sop_id'], 'repurchase_positive_feedback')
        result = self.enter()
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'introduce_product')
        self.assertEqual(result['previous_sop_run']['projection']['slots'], result['projection']['slots'])
        self.assertFalse(result['projection']['product_introduced'])
        self.assertTrue(self.delivered(result)['projection']['product_introduced'])

    def test_full_purchase_and_after_sales(self):
        result = self.delivered(self.enter())
        result = self.call(result, updates=[u('suitability_inquiry', '我可以吃的是吧')])
        self.assertEqual(result['projection']['stage'], 'explain_product')
        result = self.delivered(result)
        result = self.call(result, updates=[u('package_choice', '我选3个疗程')])
        self.assertEqual(result['projection']['stage'], 'send_entry')
        self.assertIn(ENTRY, result['reply_text'])
        assert_owner_response(self, result, 'two_course_price')
        self.assertIn('18瓶', ''.join(result['reply_text'].split()))
        self.assertIn('1278元', ''.join(result['reply_text'].split()))
        result = self.delivered(result)
        result = self.call(result, updates=[u('package_choice', '1个疗程')], text='太贵了，我先用1个疗程')
        assert_owner_response(self, result, 'two_course_price')
        self.assertIn('6瓶', ''.join(result['reply_text'].split()))
        self.assertIn('456元', ''.join(result['reply_text'].split()))
        self.assertEqual(result['projection']['stage'], 'send_entry')
        self.assertIn(ENTRY, result['reply_text'])
        result = self.delivered(result)
        result = self.call(result, updates=[u('order_reported', '买好了'), u('shipping_inquiry', '什么时候发货')])
        self.assertEqual(result['projection']['order_status'], 'reported')
        self.assertEqual(result['projection']['stage'], 'send_usage_guide')
        self.assertIn('下午6点前', result['reply_text'])
        self.assertIn('我的订单', result['reply_text'])
        self.assertIn(result['projection']['usage_guide_text'], result['reply_text'])
        result = self.delivered(result)
        result = self.call(result, updates=[u('receipt_reported', '收到货了')])
        self.assertEqual(result['projection']['stage'], 'send_usage_guide')
        self.assertIn(result['projection']['usage_guide_text'], result['reply_text'])
        self.assertTrue(result['projection']['receipt_reported'])
        result = self.delivered(result)
        result = self.call(result, updates=[u('usage_started', '开始吃了'), u('usage_start_time', '今天开始吃的')])
        self.assertEqual(result['projection']['stage'], 'usage_time_recorded')
        self.assertEqual(result['projection']['usage_start_time']['value'], '今天开始吃的')

    def test_prepare_reply_and_restart(self):
        result = self.enter(action='prepare')
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=result)
        result = asyncio.run(handle(payload, Runner()))
        self.assertEqual(result['sop_id'], SOP_ID)
        result = self.delivered(result)
        result = self.call(result, updates=[u('product_ack', '了解了')])
        self.assertEqual(result['projection']['stage'], 'quote_package')
        self.assertEqual(result['projection']['package']['bottles'], 12)

    def test_undelivered_quote_cannot_advance_and_pause(self):
        result = self.enter()
        result = self.call(result, updates=[u('package_choice', '1个疗程')])
        result = self.call(result, updates=[u('quote_confirmation', '好的')])
        self.assertNotEqual(result['projection']['stage'], 'send_entry')
        result = self.call(result, text='暂停', control='pause')
        self.assertEqual(result['projection']['stage'], 'pause')

    def test_invalid_link_is_rejected(self):
        from first_use_sop import validate_reply
        from reception_agent import Reply
        result = self.delivered(self.enter())
        with self.assertRaises(ValueError):
            validate_reply(Reply(text='入口 #小程序://标邦云/invalid', asked_target=None), result['projection'])


if __name__ == '__main__':
    unittest.main()

"""Receipt-bound post-consultation purchase contracts through the real SOPEngine.

The model boundary is injected; no customer records, provider calls or orders are written.
"""
import asyncio
import copy
import json
import unittest

import test_repurchase_sop as support
from test_repurchase_sop import Runner, u
from intake_sop import FIELDS, OPTIONAL, advance
from reception_agent import handle, VERSION
from consultation_purchase_sop import SOP_ID, ENTRY, CATALOG_DATA


class ConsultationPurchaseTests(unittest.TestCase):
    call = support.RepurchaseTests.call

    def enter(self, signal='price_inquiry', action='reply', used_status='unknown'):
        values = ['膝盖', '2个多月', '走路痛', '没有确诊', '理疗，贴药膏', '用过本品' if used_status == 'answered' else '本品使用经历不清楚']
        updates = [u(f, v) for f, v in zip(FIELDS, values)]
        updates += [u(f, f'{f}没有') for f in OPTIONAL]
        updates += [u('used_before', '用过本品' if used_status == 'answered' else '本品使用经历不清楚', used_status)]
        if signal:
            updates += [u(signal, '这个贵吗' if signal == 'price_inquiry' else '请介绍这个药')]
        return self.call(updates=updates, action=action)

    def delivered(self, result):
        return self.call(result, action='delivered')

    def objection(self):
        quote = self.delivered(self.enter())
        return self.call(quote, updates=[u('price_objection', '还是很贵啊')])

    def test_completed_intake_price_entry_unknown_use_and_catalog(self):
        result = self.enter()
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'quote_package')
        package = result['projection']['package']
        self.assertEqual([package[k] for k in ('courses', 'bottles', 'days', 'total', 'saving')],
                         [2, 12, 24, 852, 216])
        for fact in ('2个疗程', '12瓶', '24天', '852元', '216元'):
            self.assertIn(fact, result['reply_text'])
        self.assertEqual(CATALOG_DATA['default_package'], 'bottles_12')
        self.assertEqual(result['engine'], 'agentscope.sop.SOPEngine')
        previous = result['previous_sop_run']
        self.assertEqual(previous['sop_id'], 'first_consultation')
        self.assertEqual(previous['projection']['phase'], 'completed')
        self.assertEqual(previous['projection']['slots'], result['projection']['slots'])
        self.assertNotEqual(previous['sop_run_id'], result['sop_run_id'])

    def test_incomplete_intake_and_used_customer_do_not_enter(self):
        result = self.call(updates=[u('location', '膝盖'), u('price_inquiry', '多少钱')])
        self.assertEqual(result['sop_id'], 'first_consultation')
        self.assertEqual(self.enter(used_status='answered')['sop_id'], 'repurchase_positive_feedback')
        self.assertEqual(self.enter(signal=None)['sop_id'], 'first_consultation')

    def test_recommendation_introduces_once_then_quotes_once(self):
        intro = self.enter('recommendation_intent')
        self.assertEqual(intro['projection']['stage'], 'introduce_product')
        self.assertFalse(intro['projection']['product_introduced'])
        intro = self.delivered(intro)
        quote = self.call(intro, updates=[u('product_ack', '了解了')])
        self.assertEqual(quote['projection']['stage'], 'quote_package')
        self.assertNotIn('给您介绍一下', quote['reply_text'])
        quote = self.delivered(quote)
        again = self.call(quote, text='谢谢')
        self.assertEqual(again['projection']['stage'], 'wait_quote_confirmation')
        self.assertNotIn('852', again['reply_text'])
        self.assertNotIn('给您介绍一下', again['reply_text'])

    def test_price_objection_gift_confirmation_entry_and_restart(self):
        gift = self.objection()
        self.assertEqual(gift['projection']['stage'], 'price_objection')
        self.assertIn('赠送1盒田七镇痛膏', gift['reply_text'])
        self.assertNotIn('852', gift['reply_text'])
        self.assertNotIn('给您介绍一下', gift['reply_text'])
        gift = self.delivered(gift)
        self.assertEqual(gift['projection']['gift_package'], 'bottles_12')
        waiting = self.call(gift, text='我考虑一下')
        self.assertEqual(waiting['projection']['stage'], 'wait_price_objection')
        self.assertNotIn('田七', waiting['reply_text'])
        restored = json.loads(json.dumps(waiting, ensure_ascii=False))
        link = self.call(restored, updates=[u('quote_confirmation', '试试看吧')])
        self.assertEqual(link['projection']['stage'], 'send_entry')
        self.assertIn(ENTRY, link['reply_text'])
        for fragment in ('预约开方', '2个疗程', '填写信息', '收货地址', '提交订单'):
            self.assertIn(fragment, link['reply_text'])
        for fragment in ('852', '田七', '给您介绍一下'):
            self.assertNotIn(fragment, link['reply_text'])
        delivered = self.delivered(link)
        self.assertEqual(delivered['projection']['stage'], 'wait_order')
        self.assertEqual(delivered['run_state'], self.delivered(delivered)['run_state'])
        pending = self.call(delivered, text='我下单了')
        self.assertEqual(pending['projection']['payment_status'], 'unknown')
        self.assertNotIn(ENTRY, pending['reply_text'])

    def test_missing_quote_receipt_does_not_enable_gift_or_entry(self):
        quote = self.enter()
        self.assertIsNone(quote['projection']['quoted_package'])
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.call(quote, action='delivered', delivery_receipt=None)
        objection = self.call(quote, updates=[u('price_objection', '还是很贵啊')])
        self.assertEqual(objection['projection']['stage'], 'quote_package')
        self.assertNotIn('赠送', objection['reply_text'])
        confirm = self.call(objection, updates=[u('quote_confirmation', '试试看吧')])
        self.assertNotEqual(confirm['projection']['stage'], 'send_entry')
        self.assertNotIn(ENTRY, confirm['reply_text'])

    def test_one_course_change_requotes_and_resets_gift_delivery(self):
        gift = self.delivered(self.objection())
        changed = self.call(gift, updates=[u('package_choice', '改成1个疗程'),
                                         u('quote_confirmation', '好的')])
        self.assertEqual(changed['projection']['stage'], 'quote_package')
        self.assertEqual(changed['projection']['package']['bottles'], 6)
        self.assertIn('456元', changed['reply_text'])
        self.assertNotIn(ENTRY, changed['reply_text'])
        self.assertNotIn('田七', changed['reply_text'])
        self.assertIsNone(changed['projection']['gift_package'])
        changed = self.delivered(changed)
        self.assertIsNone(changed['projection']['gift_package'])
        objection = self.call(changed, updates=[u('price_objection', '还是贵')])
        self.assertIn('赠送1盒田七镇痛膏', objection['reply_text'])
        self.assertIsNone(objection['projection']['gift_package'])
        self.assertEqual(self.delivered(objection)['projection']['gift_package'], 'bottles_6')

    def test_pause_stop_handoff_deferral_and_safety(self):
        for control in ('pause', 'stop', 'handoff'):
            with self.subTest(control=control):
                result = self.call(self.enter(), text='暂停', control=control)
                self.assertEqual(result['projection']['stage'], control)
                self.assertIsNone(result['projection']['pending_action'])
                still = self.call(result, updates=[u('price_inquiry', '多少钱')])
                self.assertEqual(still['projection']['stage'], control)
                resumed = self.call(still, text='继续', control='resume')
                self.assertEqual(resumed['projection']['stage'], 'quote_package')
        for field, stage in (('defer_purchase', 'deferred'), ('safety_issue', 'safety')):
            with self.subTest(field=field):
                result = self.call(self.enter(), updates=[u(field, '先不买' if field == 'defer_purchase' else '用了不舒服')])
                self.assertEqual(result['projection']['stage'], stage)
                self.assertNotIn(ENTRY, result['reply_text'])
                self.assertNotIn('852', result['reply_text'])

    def test_preparation_no_reanalysis_and_tampering_rejected(self):
        prepared = self.enter(action='prepare')
        self.assertIsNone(prepared['reply_text'])
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        runner = Runner()
        result = asyncio.run(handle(payload, runner))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
        self.assertEqual(result['previous_sop_run'], prepared['previous_sop_run'])
        for kind in ('transition', 'package', 'reply'):
            with self.subTest(kind=kind):
                bad = copy.deepcopy(payload)
                if kind == 'transition':
                    bad['prepared']['transition']['from_sop_run_id'] = 'forged'
                elif kind == 'package':
                    bad['prepared']['run_state']['steps'][0]['package']['total'] = 1
                with self.assertRaises(ValueError):
                    asyncio.run(handle(bad, Runner(text='12瓶只要1元') if kind == 'reply' else Runner()))

    def test_delivered_other_medication_intro_is_inherited(self):
        updates = [u('used_before', '没有用过恒古', 'declined'),
                   u('other_medication', '有在用其他药'), u('medication_name', '药品甲'),
                   u('medication_orthopedic', '用于骨折恢复')]
        source = self.call(updates=updates)
        self.assertEqual(source['sop_id'], 'first_use_other_medication')
        unsent = self.call(source, updates=[u('price_inquiry', '多少钱')])
        self.assertEqual(unsent['sop_id'], source['sop_id'])
        source = self.delivered(source)
        quote = self.call(source, updates=[u('price_inquiry', '多少钱')])
        self.assertEqual(quote['sop_id'], SOP_ID)
        self.assertTrue(quote['projection']['product_introduced'])
        self.assertEqual(quote['projection']['stage'], 'quote_package')
        self.assertIn('852元', quote['reply_text'])
        self.assertNotIn('彝药', quote['reply_text'])
        self.assertEqual(quote['previous_sop_run']['sop_run_id'], source['sop_run_id'])

    def test_legacy_first_use_delivered_quote_preserves_18_bottle_package(self):
        # Construct a persisted legacy native run directly; current intake now routes to the new SOP.
        binding = dict(scope='synthetic', conversation_id='c1', request_id='legacy-quote', through_seq=0)
        command = dict(action='advance', binding=binding, saved=None, sop_id='first_use_recommendation',
                       sop_version='1', has_customer_message=True,
                       analysis=dict(updates=[u('used_before', '没用过', 'declined'),
                                              u('price_inquiry', '多少钱')], control='continue'))
        legacy = asyncio.run(advance(command))
        legacy.update(version=VERSION, agent_state={}, analysis=command['analysis'],
                      reply_text=legacy['projection']['response_text'])
        self.assertEqual(legacy['projection']['package']['bottles'], 18)
        legacy = self.delivered(legacy)
        result = self.call(legacy, updates=[u('price_objection', '还是很贵啊')])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'price_objection')
        self.assertEqual(result['projection']['package']['bottles'], 18)
        self.assertEqual(result['projection']['quoted_package'], 'bottles_18')
        self.assertNotIn('1278', result['reply_text'])
        self.assertNotIn('彝药', result['reply_text'])
        self.assertIn('1盒田七镇痛膏', result['reply_text'])


if __name__ == '__main__':
    unittest.main()

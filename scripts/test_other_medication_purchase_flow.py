from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target, legacy_quote
"""Medication purchase dialogue with real SOPEngine and synthetic model output.

No model provider, customer API, order API or business database is used. Delivery
receipts are synthetic, and persisted state is round-tripped through JSON.
"""
import asyncio
import copy
import json
import re
import unittest
from unittest.mock import patch

from agentscope.sop import SOPRunState
from first_use_sop import ENTRY, SOP_ID as FIRST_USE_ID
from other_medication_sop import SOP_ID, project as medication_project
from reception_test_support import handle
from repurchase_sop import USAGE_GUIDE_TEXT
import test_natural_reception as natural_support
import test_repurchase_sop as support
from test_repurchase_sop import Runner, u, assert_owner_response


ASK_TEXT = '您现在是在用什么药呢'
PRODUCT_TEXT = ('咱们的恒古骨伤愈合剂，是一款骨伤科口服处方中药，彝药经典组方，主打活血益气、补肝肾、接骨续筋、消肿止痛，促进骨折愈合。'
                '\n\n同时它还能通补结合：一方面活血化瘀、快速缓解肿痛；另一方面补肝肾、强筋骨，兼顾治标止痛和固本修复。')
ORTHOPEDIC_OPENING = '这个我知道，跟咱们这个是不一样的呢，'
ORTHOPEDIC_ENDING = '可以理解是不仅治标，也治本的，更好的调养好身体'
UNRELATED_OPENING = '您这个药不是调理咱们上面说的问题的，不冲突哈'


def restored(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def compact(text):
    return re.sub(r'\s+', '', text)


class OtherMedicationPurchaseFlowTests(unittest.TestCase):
    call = support.RepurchaseTests.call

    def enter(self, orthopedic=None, action='reply'):
        updates = [u('location', '膝盖'), u('symptoms', '酸痛'),
                   u('used_before', '没使用过恒古', 'declined'),
                   u('other_medication', '有在用其他的药')]
        if orthopedic is not None:
            name = '三七伤药片' if orthopedic else '氨氯地平'
            updates += [u('medication_name', name),
                        u('medication_orthopedic', name,
                          'answered' if orthopedic else 'declined')]
        return self.call(updates=updates, action=action)

    def delivered(self, value):
        result = self.call(restored(value), action='delivered')
        self.assertEqual(self.runner.calls, [])
        return restored(result)

    def natural_call(self, saved, text, updates=(), mode='natural'):
        self.seq = getattr(self, 'seq', 0) + 1
        binding = dict(scope=saved['binding']['scope'],
                       conversation_id=saved['binding']['conversation_id'],
                       request_id=f'natural-medication-{self.seq}', through_seq=self.seq)
        payload = dict(action='reply', saved=restored(saved), binding=binding,
                       sop_id=SOP_ID, sop_version='1', has_customer_message=True,
                       context=dict(prior_messages=[], new_customer_message=text,
                                    business_facts={}, analyses={}))
        return asyncio.run(handle(payload, natural_support.RoutingRunner(updates, mode=mode)))

    def introduced(self, orthopedic=True):
        result = self.enter(orthopedic)
        return self.delivered(result)

    def explained(self, orthopedic=True):
        result = self.call(self.introduced(orthopedic),
                           updates=[u('suitability_inquiry', '我可以吃的是吧')])
        self.assertEqual(result['projection']['stage'], 'explain_product')
        return self.delivered(result)

    def quoted(self, courses=3, delivered=True):
        result = legacy_quote(self.call(self.explained(),
                           updates=[u('package_choice', f'我选{courses}个疗程')]))
        self.assertEqual(result['projection']['stage'], 'quote_package')
        return self.delivered(result) if delivered else result

    def shipping(self, delivered=False):
        result = self.call(self.quoted(courses=1),
                           updates=[u('quote_confirmation', '好的')])
        self.assertEqual(result['projection']['stage'], 'send_entry')
        result = self.delivered(result)
        result = self.call(result, updates=[u('shipping_inquiry', '什么时候发货')])
        self.assertEqual(result['projection']['stage'], 'shipping_info')
        return self.delivered(result) if delivered else result

    def guide(self):
        result = self.call(self.shipping(delivered=True),
                           updates=[u('shipping_ack', 'ok')])
        self.assertEqual(result['projection']['stage'], 'send_usage_guide')
        return result

    def assert_same_run(self, result, origin, stage):
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['sop_run_id'], origin['sop_run_id'])
        self.assertEqual(result['previous_sop_run'], origin['previous_sop_run'])
        self.assertEqual(result['projection']['stage'], stage)
        self.assertEqual(result['projection']['slots']['location']['value'], '膝盖')
        self.assertEqual(result['projection']['slots']['symptoms']['value'], '酸痛')

    def assert_selection_entry(self, result, courses, bottles, days, total, saving):
        self.assertEqual(result['projection']['stage'], 'send_entry')
        package = result['projection']['package']
        for field, expected in (('courses', courses), ('bottles', bottles),
                                ('days', days), ('total', total), ('saving', saving)):
            self.assertEqual(package[field], expected)
        reply = compact(result['reply_text'])
        assert_owner_response(self, result, 'two_course_price')
        for token in (f'{courses}个疗程', f'{bottles}瓶', f'{days}天',
                      f'{total}元', f'省{saving}元'):
            self.assertIn(token, reply)
        self.assertIn(ENTRY, result['reply_text'])
        self.assertIsNone(result['projection']['link_package'])

    def test_question_and_both_full_product_branches(self):
        asked = self.enter()
        self.assertEqual(asked['sop_id'], SOP_ID)
        self.assertEqual(asked['projection']['stage'], 'ask_medication')
        self.assertEqual(asked['reply_text'], ASK_TEXT)
        self.assertEqual(expected_target(asked), 'medication_name')
        for orthopedic in (True, False):
            with self.subTest(orthopedic=orthopedic):
                source = self.enter(orthopedic)
                self.assertIn(PRODUCT_TEXT, source['reply_text'])
                opening = ORTHOPEDIC_OPENING if orthopedic else UNRELATED_OPENING
                self.assertTrue(source['reply_text'].startswith(opening))
                if orthopedic:
                    self.assertIn(ORTHOPEDIC_ENDING, source['reply_text'])
                for indication in ('新鲜', '陈旧骨折', '腰椎间盘突出', '骨关节病', '股骨头坏死'):
                    self.assertIn(indication, source['reply_text'])
                self.assertNotIn('您的情况也是符合的', source['reply_text'])
                self.assertIsNone(expected_target(source))
                self.assertFalse(source['projection']['product_introduced'])
                self.assertTrue(self.delivered(source)['projection']['product_introduced'])

    def test_both_branches_complete_purchase_shipping_guide_and_usage_in_same_run(self):
        for orthopedic in (True, False):
            with self.subTest(orthopedic=orthopedic):
                initial = self.introduced(orthopedic)
                result = self.call(initial, updates=[u('suitability_inquiry', '我可以吃的是吧')])
                self.assert_same_run(result, initial, 'explain_product')
                assert_owner_response(self, result, 'first_use_suitability')
                self.assertEqual(result['projection']['purchase_package']['courses'], 2)
                self.assertNotIn('是的哈', result['reply_text'])
                self.assertNotIn('您的情况是属于调理前期', result['reply_text'])
                result = self.delivered(result)
                result = self.call(result, updates=[u('package_choice', '我选3个疗程')])
                self.assert_same_run(result, initial, 'send_entry')
                self.assert_selection_entry(result, 3, 18, 36, 1278, 324)
                result = self.delivered(result)
                result = self.call(result, updates=[u('price_objection', '太贵了'),
                                                    u('package_choice', '1个疗程')],
                                   text='太贵了，我先用1个疗程看看吧')
                self.assert_same_run(result, initial, 'send_entry')
                self.assert_selection_entry(result, 1, 6, 12, 456, 78)
                self.assert_same_run(result, initial, 'send_entry')
                assert_owner_response(self, result, 'purchase_entry')
                self.assertEqual(result['reply_text'].count(ENTRY), 1)
                for token in ('预约开方', '1个疗程', '提交订单'):
                    self.assertIn(token, result['reply_text'])
                result = self.delivered(result)
                self.assert_same_run(result, initial, 'wait_order')
                result = self.call(result, updates=[u('order_reported', '买好了'),
                                                    u('shipping_inquiry', '什么时候发货')])
                self.assert_same_run(result, initial, 'send_usage_guide')
                self.assertEqual(result['projection']['order_status'], 'reported')
                for token in ('6点', '当天', '右下角', '我的订单'):
                    self.assertIn(token, result['reply_text'])
                self.assertEqual(result['projection']['usage_guide_text'], USAGE_GUIDE_TEXT)
                self.assertIn(USAGE_GUIDE_TEXT, result['reply_text'])
                self.assertIn('收到货', result['reply_text'])
                result = self.delivered(result)
                self.assert_same_run(result, initial, 'wait_receipt_feedback')
                result = self.call(result, updates=[u('receipt_reported', '收到货了')])
                self.assert_same_run(result, initial, 'send_usage_guide')
                self.assertIn(USAGE_GUIDE_TEXT, result['reply_text'])
                self.assertIsNone(expected_target(result))
                self.assertTrue(result['projection']['receipt_reported'])
                result = self.delivered(result)
                result = self.call(result, updates=[u('usage_started', '开始吃了')])
                self.assert_same_run(result, initial, 'ask_usage_time')
                result = self.delivered(result)
                result = self.call(result, updates=[u('usage_start_time', '今天早上开始吃的')])
                self.assert_same_run(result, initial, 'usage_time_recorded')
                self.assertEqual(result['projection']['usage_start_time']['value'], '今天早上开始吃的')
                self.assertEqual(result['projection']['usage_start_time']['request_id'],
                                 result['binding']['request_id'])

    def test_prepare_reply_reuses_analysis_in_medication_run(self):
        source = self.introduced(False)
        for updates, stage in (([u('suitability_inquiry', '我可以吃的是吧')], 'explain_product'),
                               ([u('package_choice', '我选3个疗程')], 'send_entry')):
            with self.subTest(stage=stage):
                prepared = self.call(source, updates=updates, action='prepare')
                payload = copy.deepcopy(self.payload)
                payload.update(action='reply_prepared', prepared=restored(prepared))
                runner = Runner()
                result = asyncio.run(handle(payload, runner))
                self.assertEqual([name for name, _ in runner.calls], ['reply'])
                self.assertEqual(result['analysis'], prepared['analysis'])
                self.assert_same_run(result, source, stage)
                self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
                source = self.delivered(result)

    def test_nested_purchase_state_survives_json_and_formal_receipts(self):
        quoted = self.quoted(courses=3)
        nested = quoted['run_state']['steps'][0]['purchase_state']
        self.assertEqual(nested['package']['bottles'], 18)
        self.assertEqual(nested['quoted_package'], nested['package']['id'])
        self.assertIsNone(nested['link_package'])
        result = self.call(restored(quoted), updates=[u('quote_confirmation', '好的')])
        result = self.delivered(result)
        nested = result['run_state']['steps'][0]['purchase_state']
        self.assertEqual(nested['quoted_package'], nested['package']['id'])
        self.assertEqual(nested['link_package'], nested['package']['id'])
        self.assertEqual(result['sop_run_id'], quoted['sop_run_id'])
        waiting = self.call(restored(result), text='我去看看')
        self.assertEqual(waiting['projection']['stage'], 'wait_order')
        self.assertEqual(waiting['run_state']['steps'][0]['purchase_state']['link_package'],
                         nested['link_package'])
        self.assertNotIn(ENTRY, waiting['reply_text'])

    def test_undelivered_quote_cannot_authorize_good_to_send_entry(self):
        quote = self.quoted(courses=3, delivered=False)
        self.assertIsNone(quote['projection']['quoted_package'])
        premature = self.call(restored(quote), updates=[u('quote_confirmation', '好的')])
        self.assertEqual(premature['sop_id'], SOP_ID)
        self.assertNotEqual(premature['projection']['stage'], 'send_entry')
        self.assertNotIn(ENTRY, premature['reply_text'])
        delivered = self.delivered(quote)
        consented = self.call(delivered, updates=[u('quote_confirmation', '好的')])
        self.assertEqual(consented['projection']['stage'], 'send_entry')

    def test_changed_package_sends_current_entry_and_discards_old_milestones(self):
        old = self.quoted(courses=3)
        changed = self.call(old, updates=[u('package_choice', '改成1个疗程'),
                                          u('quote_confirmation', '好的')])
        self.assert_selection_entry(changed, 1, 6, 12, 456, 78)
        self.assertIsNone(changed['projection']['quoted_package'])
        self.assertIsNone(changed['projection']['link_package'])
        fresh = self.delivered(changed)
        self.assertEqual(fresh['projection']['quoted_package'], 'bottles_6')
        self.assertNotEqual(fresh['projection']['quoted_package'], old['projection']['quoted_package'])
        self.assertEqual(fresh['projection']['link_package'], 'bottles_6')
        self.assertEqual(fresh['projection']['stage'], 'wait_order')

    def test_invalid_package_cannot_fall_back_to_previously_confirmed_quote(self):
        old = self.quoted(courses=3)
        invalid = self.call(old, updates=[u('package_choice', '改成8个疗程')])
        self.assertEqual(invalid['projection']['stage'], 'clarify_package')
        self.assertIsNone(invalid['projection']['package'])
        self.assertIsNone(invalid['projection']['quoted_package'])
        result = self.call(self.delivered(invalid), updates=[u('quote_confirmation', '好的')])
        self.assertNotEqual(result['projection']['stage'], 'send_entry')
        self.assertNotIn(ENTRY, result['reply_text'])

    def test_quote_link_shipping_and_guide_receipts_are_idempotent(self):
        quote = self.quoted(courses=1, delivered=False)
        states = [quote]
        link = self.call(self.delivered(quote), updates=[u('quote_confirmation', '好的')])
        states.append(link)
        shipping = self.call(self.delivered(link), updates=[u('shipping_inquiry', '什么时候发货')])
        states.append(shipping)
        guide = self.call(self.delivered(shipping), updates=[u('shipping_ack', 'ok')])
        states.append(guide)
        for original in states:
            with self.subTest(stage=original['projection']['stage']):
                once = self.delivered(original)
                twice = self.delivered(once)
                self.assertEqual(once['run_state'], twice['run_state'])
                self.assertEqual(once['projection'], twice['projection'])
                self.assertEqual(once['sop_run_id'], quote['sop_run_id'])

    def test_shipping_ack_does_not_send_guide_before_shipping_receipt(self):
        shipping = self.shipping()
        self.assertFalse(shipping['projection']['shipping_answered'])
        premature = self.call(shipping, updates=[u('shipping_ack', 'ok')])
        self.assertEqual(premature['projection']['stage'], 'shipping_info')
        self.assertNotIn(USAGE_GUIDE_TEXT, premature['reply_text'])
        delivered = self.delivered(shipping)
        guide = self.call(delivered, updates=[u('shipping_ack', 'ok')])
        self.assertEqual(guide['projection']['stage'], 'send_usage_guide')

    def test_guide_only_advances_on_formal_receipt_and_keeps_frozen_material(self):
        guide = self.guide()
        nested = guide['run_state']['steps'][0]['purchase_state']
        self.assertFalse(nested['guide_delivered'])
        self.assertFalse(nested['receipt_reminder_sent'])
        self.assertEqual(guide['projection']['usage_guide_status'], 'ready')
        with patch('repurchase_sop.USAGE_GUIDE_TEXT', None):
            sent = self.delivered(guide)
        nested = sent['run_state']['steps'][0]['purchase_state']
        self.assertTrue(nested['guide_delivered'])
        self.assertTrue(nested['receipt_reminder_sent'])
        self.assertEqual(sent['projection']['usage_guide_status'], 'sent')
        self.assertEqual(sent['projection']['stage'], 'wait_receipt_feedback')
        waiting = self.call(restored(sent), text='谢谢')
        self.assertEqual(waiting['projection']['stage'], 'wait_receipt_feedback')
        self.assertNotIn(USAGE_GUIDE_TEXT, waiting['reply_text'])

    def test_missing_formal_receipt_cannot_mark_guide_sent(self):
        guide = self.guide()
        with self.assertRaises(ValueError):
            self.call(guide, action='delivered', delivery_receipt=None)
        self.assertFalse(guide['run_state']['steps'][0]['purchase_state']['guide_delivered'])

    def test_prepared_guide_must_include_complete_configured_material(self):
        source = self.shipping(delivered=True)
        prepared = self.call(source, updates=[u('shipping_ack', 'ok')], action='prepare')
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=restored(prepared))
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, Runner(text='您收到货后跟我说，我帮您记录使用时间。'))))
        result = asyncio.run(handle(payload, Runner()))
        self.assertIn(USAGE_GUIDE_TEXT, result['reply_text'])
        self.assertEqual(result['sop_run_id'], source['sop_run_id'])

    def test_prepared_nested_package_cannot_override_configured_price(self):
        prepared = self.call(self.explained(), action='prepare',
                             updates=[u('package_choice', '我选3个疗程')])
        payload = copy.deepcopy(self.payload)
        tampered = restored(prepared)
        tampered['run_state']['steps'][0]['purchase_state']['package']['total'] = 1
        with self.assertRaisesRegex(ValueError, 'catalog'):
            medication_project(SOPRunState.model_validate(tampered['run_state']))
        payload.update(action='reply_prepared', prepared=tampered)
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, Runner())))

    def test_prepared_quoted_package_cannot_bind_to_another_package(self):
        prepared = self.call(self.quoted(courses=3), action='prepare',
                             updates=[u('price_inquiry', '再确认下多少钱')])
        payload = copy.deepcopy(self.payload)
        tampered = restored(prepared)
        purchase = tampered['run_state']['steps'][0]['purchase_state']
        self.assertEqual(purchase['package']['id'], 'bottles_18')
        purchase['quoted_package'] = 'bottles_6'
        with self.assertRaisesRegex(ValueError, 'package binding'):
            medication_project(SOPRunState.model_validate(tampered['run_state']))
        payload.update(action='reply_prepared', prepared=tampered)
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, Runner())))

    def test_pause_blocks_purchase_until_explicit_resume(self):
        source = self.quoted(courses=1)
        paused = self.call(source, text='先暂停', control='pause')
        self.assert_same_run(paused, source, 'pause')
        blocked = self.call(restored(paused), updates=[u('quote_confirmation', '好的')])
        self.assert_same_run(blocked, source, 'pause')
        self.assertNotIn(ENTRY, blocked['reply_text'])
        resumed = self.call(blocked, updates=[u('quote_confirmation', '好的')],
                            text='继续，好的', control='resume')
        self.assert_same_run(resumed, source, 'send_entry')

    def test_natural_detours_hold_quote_without_interpreting_ack_as_purchase(self):
        source = self.quoted(courses=1)
        current = source
        purchase = copy.deepcopy(source['run_state']['steps'][0]['purchase_state'])
        for text in ('最近工作很忙', '这周还得加班', '周末想休息'):
            current = self.natural_call(restored(current), text=text)
            self.assert_same_run(current, source, 'quote_package')
            self.assertIsNone(expected_target(current))
            self.assertNotIn(ENTRY, current['reply_text'])
            current = self.delivered(current)
            nested = current['run_state']['steps'][0]['purchase_state']
            for field in ('package', 'quoted_package', 'link_package', 'guide_delivered'):
                self.assertEqual(nested[field], purchase[field])
        ack = self.natural_call(current, text='好的')
        self.assertEqual(ack['conversation_state']['mode'], 'natural')
        self.assertNotIn(ENTRY, ack['reply_text'])
        returned = self.natural_call(self.delivered(ack), text='刚才1个疗程的套餐我确认了',
                                    updates=[u('quote_confirmation', '套餐我确认了')],
                                    mode='sop')
        self.assert_same_run(returned, source, 'send_entry')
        self.assertEqual(returned['projection']['package']['bottles'], 6)

    def test_existing_explicit_package_and_link_handoff_is_preserved(self):
        source = self.introduced()
        purchase = self.call(source, updates=[u('package_choice', '1个疗程'),
                                              u('request_link', '给我链接')])
        self.assertEqual(purchase['sop_id'], FIRST_USE_ID)
        self.assertEqual(purchase['projection']['stage'], 'send_entry')
        self.assertEqual(purchase['projection']['package']['bottles'], 6)
        self.assertIn(ENTRY, purchase['reply_text'])
        self.assertEqual(purchase['transition']['reason'], 'other_medication_purchase_requested')


if __name__ == '__main__':
    unittest.main()

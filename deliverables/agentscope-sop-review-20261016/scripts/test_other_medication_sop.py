"""Medication SOP contracts with synthetic messages and the real SOPEngine."""
import asyncio
import copy
import json
import unittest

import test_repurchase_sop as support
from test_repurchase_sop import Runner, u
from intake_sop import FIELDS, OPTIONAL
from reception_agent import handle
from other_medication_sop import SOP_ID
from first_use_sop import SOP_ID as PURCHASE_ID, ENTRY


ASK = '您现在是在用什么药呢，我帮您看看跟咱们这个会不会冲突哈'
PRODUCT = ('咱们的恒古骨伤愈合剂，是一款骨伤科口服处方中药，彝药经典组方，主打活血益气、补肝肾、接骨续筋、消肿止痛，促进骨折愈合。'
           '\n\n同时它还能通补结合：一方面活血化瘀、快速缓解肿痛；另一方面补肝肾、强筋骨，兼顾治标止痛和固本修复。')


class OtherMedicationTests(unittest.TestCase):
    call = support.RepurchaseTests.call

    def enter(self, name=None, orthopedic=None, action='reply'):
        updates = [u('used_before', '没使用过恒古', 'declined'), u('other_medication', '有在用其他的药')]
        if name:
            updates.append(u('medication_name', name))
        if orthopedic is not None:
            updates.append(u('medication_orthopedic', name or '当前药品用途', 'answered' if orthopedic else 'declined'))
        return self.call(updates=updates, action=action)

    def delivered(self, result):
        return self.call(result, action='delivered')

    def test_incomplete_intake_enters_with_exact_question(self):
        result = self.enter()
        self.assertEqual((result['sop_id'], result['sop_version']), (SOP_ID, '1'))
        self.assertEqual(result['transition']['reason'], 'other_medication_confirmed')
        self.assertEqual(result['transition']['from_sop_id'], 'first_consultation')
        self.assertNotEqual(result['sop_run_id'], result['previous_sop_run']['sop_run_id'])
        self.assertEqual(result['projection']['stage'], 'ask_medication')
        self.assertEqual(result['reply_text'], ASK)
        self.assertEqual(result['asked_target'], 'medication_name')
        self.assertFalse(result['projection']['product_introduced'])

    def test_both_signals_are_required(self):
        cases = [[], [u('used_before', '没用过', 'declined')], [u('other_medication', '正在用其他药')],
                 [u('used_before', '用过'), u('other_medication', '正在用其他药')],
                 [u('used_before', '没用过', 'declined'), u('other_medication', '没用其他药', 'declined')],
                 [u('used_before', '不知道', 'unknown'), u('other_medication', '正在用其他药')]]
        for updates in cases:
            with self.subTest(updates=updates):
                self.assertEqual(self.call(updates=updates)['sop_id'], 'first_consultation')

    def test_exact_branch_text_and_known_medicine_skips_question(self):
        for orthopedic, expected in [
            (True, '这个我知道，跟咱们这个是不一样的呢，' + PRODUCT + '\n\n可以理解是不仅治标，也治本的，更好的调养好身体'),
            (False, '您这个药不是调理咱们上面说的问题的，不冲突哈\n' + PRODUCT),
        ]:
            with self.subTest(orthopedic=orthopedic):
                result = self.enter('药品甲', orthopedic)
                self.assertEqual(result['reply_text'], expected)
                self.assertEqual(result['projection']['stage'], 'introduce_orthopedic' if orthopedic else 'introduce_unrelated')
                self.assertIsNone(result['asked_target'])
                self.assertNotIn(ASK, result['reply_text'])

    def test_known_name_unknown_use_is_clarified(self):
        result = self.enter('药品甲')
        self.assertEqual(result['projection']['stage'], 'clarify_use')
        self.assertEqual(result['asked_target'], 'medication_orthopedic')
        self.assertNotIn(ASK, result['reply_text'])
        result = self.call(self.delivered(result), updates=[u('medication_orthopedic', '用于骨折恢复')])
        self.assertEqual(result['projection']['stage'], 'introduce_orthopedic')

    def test_switch_from_existing_first_use_preserves_source_identity(self):
        values = ['膝盖', '半年', '酸痛', '没有确诊', '没用药', '没有用过恒古']
        updates = [u(f, v) for f, v in zip(FIELDS, values)]
        updates += [u(f, '没有' + f) for f in OPTIONAL]
        updates += [u('used_before', '没有用过恒古', 'declined'), u('recommendation_intent', '推荐用药')]
        source = self.call(updates=updates)
        self.assertEqual(source['sop_id'], 'first_consultation_purchase')
        result = self.call(source, updates=[u('other_medication', '有在用其他的药')])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['previous_sop_run']['sop_run_id'], source['sop_run_id'])
        self.assertEqual(result['transition']['from_sop_id'], 'first_consultation_purchase')
        self.assertEqual(result['transition']['reason'], 'other_medication_confirmed')
        self.assertEqual(result['projection']['slots'], result['previous_sop_run']['projection']['slots'])

    def test_pause_requires_explicit_resume(self):
        result = self.enter('药品甲', True)
        result = self.call(result, text='暂停', control='pause')
        self.assertEqual(result['projection']['stage'], 'pause')
        self.assertIsNone(result['projection']['pending_action'])
        result = self.call(result, text='谢谢')
        self.assertEqual(result['projection']['stage'], 'pause')
        result = self.call(result, text='继续', control='resume')
        self.assertEqual(result['projection']['stage'], 'introduce_orthopedic')

    def test_prepare_reply_prepared_does_not_reanalyze(self):
        prepared = self.enter('药品甲', False, action='prepare')
        self.assertIsNone(prepared['reply_text'])
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        runner = Runner()
        result = asyncio.run(handle(payload, runner))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
        self.assertEqual(result['transition'], prepared['transition'])
        self.assertEqual(result['reply_text'], '您这个药不是调理咱们上面说的问题的，不冲突哈\n' + PRODUCT)

    def test_missing_receipt_and_failed_send_do_not_mark_introduced(self):
        result = self.enter('药品甲', True)
        self.assertFalse(result['projection']['product_introduced'])
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.call(result, action='delivered', delivery_receipt=None)
        self.assertFalse(result['projection']['product_introduced'])
        again = self.call(result, text='收到')
        self.assertFalse(again['projection']['product_introduced'])
        self.assertEqual(again['projection']['stage'], 'introduce_orthopedic')
        delivered = self.delivered(again)
        self.assertTrue(delivered['projection']['product_introduced'])
        repeated = self.delivered(delivered)
        self.assertEqual(delivered['run_state'], repeated['run_state'])

    def test_persisted_restart_waits_after_delivery(self):
        result = self.delivered(self.enter('药品甲', True))
        restored = json.loads(json.dumps(result, ensure_ascii=False))
        next_turn = self.call(restored, text='知道了')
        self.assertEqual(next_turn['sop_run_id'], result['sop_run_id'])
        self.assertTrue(next_turn['projection']['product_introduced'])
        self.assertEqual(next_turn['projection']['stage'], 'wait_customer')
        self.assertNotIn(PRODUCT, next_turn['reply_text'])

    def test_corrected_medicine_does_not_inherit_previous_classification(self):
        result = self.delivered(self.enter('药品甲', True))
        changed = self.call(result, updates=[u('medication_name', '药品乙')])
        self.assertEqual(changed['projection']['stage'], 'clarify_use')
        self.assertFalse(changed['projection']['product_introduced'])
        self.assertNotIn('medication_orthopedic', changed['projection']['sales_facts'])
        changed = self.call(changed, updates=[u('medication_orthopedic', '用于其他问题', 'declined')])
        self.assertEqual(changed['projection']['stage'], 'introduce_unrelated')
        self.assertFalse(changed['projection']['product_introduced'])

    def test_same_medicine_and_classification_rewording_does_not_repeat(self):
        for orthopedic in (True, False):
            with self.subTest(orthopedic=orthopedic):
                result = self.delivered(self.enter('药品甲', orthopedic))
                changed = self.call(result, updates=[u(
                    'medication_orthopedic', '换一种说法说明同一个用途',
                    'answered' if orthopedic else 'declined')])
                self.assertTrue(changed['projection']['product_introduced'])
                self.assertEqual(changed['projection']['stage'], 'wait_customer')
                self.assertIsNone(changed['projection']['pending_action'])
                self.assertNotIn(PRODUCT, changed['reply_text'])

    def test_explicit_package_and_link_switch_to_purchase(self):
        for orthopedic in (True, False):
            with self.subTest(orthopedic=orthopedic):
                source = self.delivered(self.enter('药品甲', orthopedic))
                result = self.call(source, updates=[u('package_choice', '1个疗程'),
                                                   u('request_link', '给我链接')], control='purchase')
                self.assertEqual(result['sop_id'], PURCHASE_ID)
                self.assertEqual(result['projection']['stage'], 'send_entry')
                self.assertEqual(result['projection']['package']['bottles'], 6)
                self.assertEqual(result['projection']['package']['total'], 456)
                self.assertIn(ENTRY, result['reply_text'])
                self.assertTrue(result['projection']['product_introduced'])
                self.assertNotIn(PRODUCT, result['reply_text'])
                self.assertIsNone(result['projection']['question_target'])
                previous = result['previous_sop_run']
                self.assertEqual(previous['sop_run_id'], source['sop_run_id'])
                self.assertNotEqual(previous['sop_run_id'], result['sop_run_id'])
                self.assertEqual(previous['projection']['slots'], result['projection']['slots'])
                self.assertEqual(result['transition']['reason'], 'other_medication_purchase_requested')
                self.assertIsNone(result['run_state']['steps'][0]['link_package'])
                delivered = self.delivered(result)
                self.assertEqual(delivered['projection']['stage'], 'wait_order')
                self.assertEqual(delivered['run_state'], self.delivered(delivered)['run_state'])
                restored = json.loads(json.dumps(delivered, ensure_ascii=False))
                waiting = self.call(restored, text='知道了')
                self.assertEqual(waiting['sop_id'], PURCHASE_ID)
                self.assertEqual(waiting['sop_run_id'], result['sop_run_id'])
                self.assertEqual(waiting['projection']['stage'], 'wait_order')
                shipping = self.call(waiting, updates=[u('order_reported', '买好了')])
                self.assertEqual(shipping['projection']['stage'], 'shipping_info')

    def test_new_purchase_consultation_handles_partial_purchase_signals(self):
        from consultation_purchase_sop import SOP_ID as NEW_PURCHASE_ID
        unsent = self.enter('药品甲', True)
        updates = [u('package_choice', '1个疗程'), u('request_link', '给我链接')]
        self.assertEqual(self.call(unsent, updates=updates)['sop_id'], SOP_ID)
        source = self.delivered(self.enter('药品甲', True))
        for signals, stage in (([u('package_choice', '1个疗程')], 'quote_package'),
                               ([u('request_link', '给我链接')], 'send_entry'),
                               ([u('package_choice', '5瓶'), u('request_link', '给我链接')], 'clarify_package')):
            with self.subTest(signals=signals):
                result = self.call(source, updates=signals)
                self.assertEqual(result['sop_id'], NEW_PURCHASE_ID)
                self.assertEqual(result['projection']['stage'], stage)
                self.assertNotIn(PRODUCT, result['reply_text'])

    def test_purchase_switch_obeys_controls_safety_and_deferral(self):
        updates = [u('package_choice', '1个疗程'), u('request_link', '给我链接')]
        for control in ('pause', 'stop', 'handoff'):
            source = self.delivered(self.enter('药品甲', True))
            blocked = self.call(source, updates=updates, control=control)
            self.assertEqual(blocked['sop_id'], SOP_ID)
            self.assertEqual(blocked['projection']['stage'], control)
            self.assertEqual(self.call(blocked, updates=updates)['sop_id'], SOP_ID)
            resumed = self.call(blocked, updates=updates, control='resume')
            self.assertEqual(resumed['sop_id'], PURCHASE_ID)
        for field in ('safety_issue', 'defer_purchase'):
            source = self.delivered(self.enter('药品甲', True))
            blocked = self.call(source, updates=updates + [u(field, '暂缓或异常')])
            self.assertEqual(blocked['sop_id'], SOP_ID)

    def test_purchase_switch_prepare_reuses_analysis_and_rejects_tampering(self):
        source = self.delivered(self.enter('药品甲', False))
        prepared = self.call(source, updates=[u('package_choice', '1个疗程'),
                                             u('request_link', '给我链接')], action='prepare')
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        runner = Runner()
        result = asyncio.run(handle(payload, runner))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(result['sop_id'], PURCHASE_ID)
        self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
        self.assertEqual(result['previous_sop_run'], prepared['previous_sop_run'])
        tampered = copy.deepcopy(payload)
        tampered['prepared']['transition']['reason'] = 'other_medication_confirmed'
        with self.assertRaises(ValueError):
            asyncio.run(handle(tampered, Runner()))

    def test_new_medication_after_purchase_reenters_medication_consultation(self):
        source = self.delivered(self.enter('药品甲', True))
        purchase = self.delivered(self.call(source, updates=[u('package_choice', '1个疗程'),
                                                           u('request_link', '给我链接')]))
        changed = self.call(purchase, updates=[u('medication_name', '药品乙')])
        self.assertEqual(changed['sop_id'], SOP_ID)
        self.assertFalse(changed['projection']['product_introduced'])
        self.assertEqual(changed['projection']['stage'], 'clarify_use')

    def test_purchase_entry_validation_handles_punctuation_and_rejects_wrong_links(self):
        from first_use_sop import validate_reply
        from reception_agent import Reply
        source = self.delivered(self.enter('药品甲', True))
        result = self.call(source, updates=[u('package_choice', '1个疗程'), u('request_link', '给我链接')])
        for entry in (ENTRY + '。', '**' + ENTRY + '**', '(' + ENTRY + ')'):
            validate_reply(Reply(text=result['reply_text'].replace(ENTRY, entry), asked_target=None), result['projection'])
        for entry in (ENTRY + 'wrong', ENTRY + '\n#小程序://标邦云/wrong'):
            with self.assertRaises(ValueError):
                validate_reply(Reply(text=result['reply_text'].replace(ENTRY, entry), asked_target=None), result['projection'])


if __name__ == '__main__':
    unittest.main()

from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target
"""Medication SOP contracts with synthetic messages and the real SOPEngine."""
import asyncio
import copy
import json
import unittest

import test_repurchase_sop as support
from test_repurchase_sop import Runner, u, assert_owner_response
from intake_sop import FIELDS, OPTIONAL
from reception_test_support import handle
from other_medication_sop import (SOP_ID, ASK_PLASTER_TEXT, PRODUCT_INTRODUCTION_TEXT,
                                  PRODUCT_BRIEF_TEXT, FORMULA_TEXT, SCOPE_TEXT)
from first_use_sop import SOP_ID as PURCHASE_ID, ENTRY


ASK = '您现在是在用什么药呢'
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
        self.assertEqual(expected_target(result), 'medication_name')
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
            (True, '这个我知道，跟咱们这个是不一样的呢，' + PRODUCT + '\n\n可以理解是不仅治标，也治本的，更好的调养好身体' + '\n\n' + SCOPE_TEXT),
            (False, '您这个药不是调理咱们上面说的问题的，不冲突哈\n' + PRODUCT + '\n\n' + SCOPE_TEXT),
        ]:
            with self.subTest(orthopedic=orthopedic):
                result = self.enter('药品甲', orthopedic)
                self.assertIn(expected, result['reply_text'])
                self.assertEqual(result['projection']['stage'], 'introduce_orthopedic' if orthopedic else 'introduce_unrelated')
                self.assertIsNone(expected_target(result))
                self.assertNotIn(ASK, result['reply_text'])

    def test_known_name_unknown_use_is_clarified(self):
        result = self.enter('药品甲')
        self.assertEqual(result['projection']['stage'], 'clarify_use')
        self.assertEqual(expected_target(result), 'medication_orthopedic')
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
        self.assertIn('您这个药不是调理咱们上面说的问题的，不冲突哈\n' + PRODUCT + '\n\n' + SCOPE_TEXT,
                      result['reply_text'])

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
        self.assertEqual(next_turn['conversation_state']['mode'], 'natural')
        self.assertEqual(next_turn['projection']['product_introduced'], True)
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
                self.assertEqual(shipping['projection']['stage'], 'send_usage_guide')
                self.assertIn(shipping['projection']['usage_guide_text'], shipping['reply_text'])

    def test_partial_purchase_signals_continue_in_medication_flow(self):
        unsent = self.enter('药品甲', True)
        updates = [u('package_choice', '1个疗程'), u('request_link', '给我链接')]
        self.assertEqual(self.call(unsent, updates=updates)['sop_id'], SOP_ID)
        source = self.delivered(self.enter('药品甲', True))
        for signals, stage in (([u('package_choice', '1个疗程')], 'send_entry'),
                               ([u('request_link', '给我链接')], 'send_general_entry'),
                               ([u('package_choice', '5瓶'), u('request_link', '给我链接')], 'clarify_package')):
            with self.subTest(signals=signals):
                result = self.call(source, updates=signals)
                self.assertEqual(result['sop_id'], SOP_ID)
                self.assertEqual(result['projection']['stage'], stage)
                self.assertNotIn(PRODUCT, result['reply_text'])
                if stage == 'send_general_entry':
                    self.assertIn(ENTRY, result['reply_text'])
                    for unchosen in ('3个疗程', '18瓶', '1278元'):
                        self.assertNotIn(unchosen, result['reply_text'])
                    self.assertIsNone(result['projection']['accepted_package'])
                    self.assertIsNone(result['projection']['link_package'])
                    delivered = self.delivered(result)
                    self.assertTrue(delivered['projection']['general_entry_delivered'])
                    self.assertIsNone(delivered['projection']['link_package'])

    def test_purchase_switch_obeys_controls_safety_and_deferral(self):
        updates = [u('package_choice', '1个疗程'), u('request_link', '给我链接')]
        for control in ('pause', 'stop', 'handoff'):
            source = self.delivered(self.enter('药品甲', True))
            blocked = self.call(source, updates=updates, control=control)
            self.assertEqual(blocked['sop_id'], SOP_ID)
            self.assertEqual(blocked['projection']['stage'], control)
            self.assertEqual(self.call(blocked, updates=updates)['sop_id'], PURCHASE_ID if control == 'stop' else SOP_ID)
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
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(tampered, Runner())))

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
        assert_owner_response(self, result, 'purchase_entry')
        self.assertEqual(result['reply_text'].count(ENTRY), 1)
        canonical = result['projection']['response_text']
        for entry in (ENTRY + '。', '**' + ENTRY + '**', '(' + ENTRY + ')'):
            validate_reply(Reply(text=canonical.replace(ENTRY, entry), asked_target=None), result['projection'])
        for entry in (ENTRY + 'wrong', ENTRY + '\n#小程序://标邦云/wrong'):
            with self.assertRaises(ValueError):
                validate_reply(Reply(text=canonical.replace(ENTRY, entry), asked_target=None), result['projection'])

    def test_plaster_category_asks_only_for_specific_name_without_claiming_relief(self):
        result = self.call(updates=[u('medication', '贴腰痛的膏药'),
                                    u('used_before', '没有用过恒古', 'declined'),
                                    u('other_medication', '贴腰痛的膏药')])
        self.assertEqual(result['reply_text'], ASK_PLASTER_TEXT)
        self.assertEqual(expected_target(result), 'medication_name')
        self.assertNotIn('缓解', result['reply_text'])
        self.assertNotIn('冲突', result['reply_text'])
        self.assertEqual(result['projection']['slots']['medication']['value'], '贴腰痛的膏药')

    def test_unknown_or_declined_medicine_name_is_not_repeatedly_requested(self):
        for status, answer in (('unknown', '记不清名字了'), ('declined', '不想说药名')):
            with self.subTest(status=status):
                asked = self.delivered(self.enter())
                result = self.call(asked, updates=[u('medication_name', answer, status)])
                self.assertEqual(result['projection']['stage'], 'wait_medication')
                self.assertIsNone(expected_target(result))
                self.assertIsNone(result['projection']['pending_question'])
                self.assertNotIn(ASK, result['reply_text'])
                self.assertNotIn('药名呢？', result['reply_text'])
                restored = json.loads(json.dumps(self.delivered(result), ensure_ascii=False))
                waiting = self.call(restored, text='嗯')
                self.assertEqual(waiting['projection']['stage'], 'wait_medication')
                self.assertIsNone(expected_target(waiting))
                named = self.call(waiting, updates=[u('medication_name', '通络祛痛膏'),
                                                    u('medication_orthopedic', '通络祛痛膏')])
                self.assertEqual(named['projection']['stage'], 'introduce_orthopedic')

    def test_answering_only_the_category_does_not_loop_the_name_question(self):
        result = self.delivered(self.enter())
        result = self.call(result, updates=[u('medication', '在贴腰痛的膏药')])
        self.assertEqual(result['projection']['stage'], 'wait_medication')
        self.assertIsNone(expected_target(result))
        self.assertIn('具体药名', result['reply_text'])
        self.assertNotIn(ASK, result['reply_text'])
        self.assertNotIn('药名呢？', result['reply_text'])

    def test_current_intro_request_is_answered_before_name_collection(self):
        result = self.call(updates=[u('used_before', '没有用过恒古', 'declined'),
                                    u('other_medication', '贴药膏'),
                                    u('product_intro_request', '先给我介绍一下这个药')])
        self.assertEqual(result['projection']['stage'], 'answer_product_intro_request')
        assert_owner_response(self, result, 'product_intro')
        self.assertEqual(expected_target(result), 'product_ack')
        self.assertFalse(result['projection']['product_introduced'])
        self.assertFalse(result['projection']['product_overview_delivered'])
        delivered = self.delivered(result)
        self.assertTrue(delivered['projection']['product_overview_delivered'])
        self.assertFalse(delivered['projection']['product_introduced'])
        asked = self.call(delivered, text='我再看一下膏药盒')
        self.assertEqual(asked['projection']['stage'], 'ask_medication')
        self.assertNotIn(PRODUCT_INTRODUCTION_TEXT, asked['reply_text'])

    def test_recommendation_request_after_delivered_intro_answers_current_intent(self):
        source = self.delivered(self.enter('通络祛痛膏', True))
        result = self.call(source, updates=[u('recommendation_intent', '那你有什么推荐吗')])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'answer_recommendation_intent')
        self.assertTrue(result['reply_text'].startswith('有哈，给您推荐'))
        self.assertIn('恒古骨伤愈合剂', result['reply_text'])
        self.assertEqual(result['reply_text'].count('恒古骨伤愈合剂'), 1)
        self.assertIn('刚才介绍的', result['reply_text'])
        self.assertNotIn('处方中药', result['reply_text'])
        self.assertNotIn('固本修复', result['reply_text'])
        self.assertNotIn(PRODUCT, result['reply_text'])
        self.assertNotIn('这个我知道', result['reply_text'])
        self.assertIsNone(expected_target(result))

    def test_recommendation_without_a_delivered_intro_does_not_claim_prior_explanation(self):
        for source in (self.enter(), self.enter('通络祛痛膏', True)):
            with self.subTest(stage=source['projection']['stage']):
                result = self.call(source, updates=[u('recommendation_intent', '那你有什么推荐吗')])
                self.assertEqual(result['projection']['stage'], 'answer_recommendation_intent')
                self.assertNotIn('刚才介绍的', result['reply_text'])
                self.assertIn('处方中药', result['reply_text'])
                self.assertEqual(result['reply_text'].count('恒古骨伤愈合剂'), 1)

    def test_restored_delivered_intro_is_referenced_without_repeating_its_description(self):
        source = json.loads(json.dumps(self.delivered(self.enter('通络祛痛膏', True)), ensure_ascii=False))
        result = self.call(source, updates=[u('recommendation_intent', '那你有什么推荐吗')])
        self.assertIn('刚才介绍的', result['reply_text'])
        self.assertNotIn('处方中药', result['reply_text'])
        self.assertNotIn('固本修复', result['reply_text'])

    def test_explicit_suitability_uses_owner_reply_and_keeps_purchase_state(self):
        source = self.delivered(self.enter('通络祛痛膏', True))
        result = self.call(source, updates=[u('suitability_inquiry', '那适合我用吗')])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'explain_product')
        assert_owner_response(self, result, 'first_use_suitability')
        self.assertEqual(result['projection']['purchase_package']['courses'], 2)
        self.assertIsNone(expected_target(result))
        self.assertNotIn(PRODUCT, result['reply_text'])
        self.assertNotIn('适合您用', result['reply_text'])

    def test_current_product_questions_use_owner_scripts_after_delivered_introduction(self):
        source = self.delivered(self.enter('通络祛痛膏', True))
        for field, text in (('product_intro_request', '介绍一下这个药'),
                            ('efficacy_inquiry', '这个药有什么作用')):
            with self.subTest(field=field):
                result = self.call(source, updates=[u(field, text)])
                self.assertEqual(result['sop_id'], SOP_ID)
                self.assertEqual(result['projection']['stage'], 'answer_' + field)
                self.assertNotIn(PRODUCT, result['reply_text'])
                if field == 'product_intro_request':
                    assert_owner_response(self, result, 'product_intro')
                    self.assertEqual(expected_target(result), 'product_ack')
                else:
                    assert_owner_response(self, result, 'efficacy_answer')
                    self.assertIsNone(expected_target(result))
                waiting = self.call(self.delivered(result), text='嗯')
                self.assertEqual(waiting['conversation_state']['mode'],
                                 'sop' if field == 'product_intro_request' else 'natural')
                source_purchase = source['run_state']['steps'][0].get('purchase_state') or {}
                waiting_purchase = waiting['run_state']['steps'][0].get('purchase_state') or {}
                for milestone in ('accepted_package', 'quoted_package', 'link_package'):
                    self.assertEqual(waiting_purchase.get(milestone), source_purchase.get(milestone))
                self.assertNotIn(PRODUCT, waiting['reply_text'])

    def test_denied_product_request_does_not_activate_a_product_answer(self):
        source = self.delivered(self.enter('通络祛痛膏', True))
        for field in ('product_intro_request', 'efficacy_inquiry', 'recommendation_intent', 'suitability_inquiry'):
            with self.subTest(field=field):
                result = self.call(source, updates=[u(field, '先不用介绍推荐', 'declined')])
                self.assertEqual(result['projection']['stage'], 'wait_customer')
                self.assertFalse(result['projection']['answering_product_question'])
                self.assertIsNone(result['projection']['pending_action'])

    def test_current_product_request_preserves_control_and_safety_priority(self):
        for control in ('pause', 'stop', 'handoff'):
            with self.subTest(control=control):
                source = self.delivered(self.enter('通络祛痛膏', True))
                result = self.call(source, updates=[u('product_intro_request', '介绍一下这个药')], control=control)
                self.assertEqual(result['projection']['stage'], control)
                self.assertIsNone(result['projection']['pending_action'])
        source = self.delivered(self.enter('通络祛痛膏', True))
        result = self.call(source, updates=[u('safety_issue', '用药后不舒服'),
                                            u('product_intro_request', '介绍一下这个药')])
        self.assertEqual(result['projection']['stage'], 'safety')
        self.assertNotIn(PRODUCT, result['reply_text'])

    def test_legacy_pending_introduction_still_requires_and_accepts_matching_receipt(self):
        source = self.enter('通络祛痛膏', True)
        pending = source['run_state']['steps'][0]['pending_action']
        pending.pop('introduces_product')
        pending.pop('medication_identified')
        delivered = self.delivered(source)
        self.assertTrue(delivered['projection']['product_introduced'])
        self.assertTrue(delivered['projection']['product_overview_delivered'])
        self.assertEqual(delivered['run_state'], self.delivered(delivered)['run_state'])

    def test_changed_medicine_suitability_reply_does_not_forge_an_introduction(self):
        source = self.delivered(self.enter('通络祛痛膏', True))
        changed = self.call(source, updates=[u('medication_name', '药品乙'),
                                            u('medication_orthopedic', '药品乙'),
                                            u('suitability_inquiry', '那我能用你们这个吗')])
        self.assertEqual(changed['projection']['stage'], 'answer_suitability_inquiry')
        assert_owner_response(self, changed, 'first_use_suitability')
        delivered = self.delivered(changed)
        self.assertFalse(delivered['projection']['product_introduced'])
        acknowledged = self.call(delivered, text='明白了')
        self.assertEqual(acknowledged['conversation_state']['mode'], 'natural')
        next_turn = self.call(acknowledged, text='请继续刚才的介绍', control='resume')
        self.assertEqual(next_turn['projection']['stage'], 'introduce_orthopedic')


if __name__ == '__main__':
    unittest.main()

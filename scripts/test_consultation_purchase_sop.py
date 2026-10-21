from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target, legacy_quote
"""Receipt-bound post-consultation purchase contracts through the real SOPEngine.

The model boundary is injected; no customer records, provider calls or orders are written.
"""
import asyncio
import copy
import json
import unittest

import test_repurchase_sop as support
from test_repurchase_sop import Runner, u, assert_owner_response
from intake_sop import FIELDS, OPTIONAL
from reception_test_support import advance
from reception_agent import VERSION
from reception_test_support import handle
from consultation_purchase_sop import SOP_ID, ENTRY, CATALOG_DATA, eligible, unused_after_intake


class ConsultationPurchaseTests(unittest.TestCase):
    call = support.RepurchaseTests.call

    def enter(self, signal='price_inquiry', action='reply', used_status='unknown'):
        values = ['膝盖', '2个多月', '走路痛', '没有确诊', '理疗，贴药膏', '用过本品' if used_status == 'answered' else '本品使用经历不清楚']
        updates = [u(f, v) for f, v in zip(FIELDS, values)]
        updates += [u(f, f'{f}没有') for f in OPTIONAL]
        updates += [u('used_before', '用过本品' if used_status == 'answered' else '本品使用经历不清楚', used_status)]
        if signal:
            value = {'price_inquiry': '这个贵吗', 'package_choice': '我选2个疗程'}.get(signal, '请介绍这个药')
            updates += [u(signal, value)]
        return self.call(updates=updates, action=action)

    def delivered(self, result):
        return self.call(result, action='delivered')

    def unused_updates(self, diagnosis_status='answered', history='没有用过恒古'):
        values = ['腿部', '一个星期', '酸痛', '没有确诊', '没有用药', history]
        updates = [u(f, v, diagnosis_status if f == 'diagnosis' else 'answered')
                   for f, v in zip(FIELDS, values)]
        updates += [u(f, v) for f, v in zip(OPTIONAL,
                    ('受凉不加重', '没有晨僵', '没有旧伤', '活动不受影响'))]
        updates.append(u('used_before', history, 'declined'))
        return updates

    def test_unused_customer_receives_product_introduction_with_original_facts(self):
        result = self.call(updates=self.unused_updates())
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['transition']['reason'], 'first_use_introduction')
        self.assertEqual(result['projection']['stage'], 'introduce_product')
        assert_owner_response(self, result, 'product_intro')
        self.assertIn('口服处方药', result['reply_text'])
        self.assertEqual(result['projection']['slots'], result['previous_sop_run']['projection']['slots'])
        for field in ('recommendation_intent', 'package_choice', 'package_acceptance', 'quote_confirmation'):
            self.assertNotIn(field, result['projection']['sales_facts'])
        for field in ('accepted_package', 'quoted_package', 'link_package'):
            self.assertIsNone(result['projection'][field])
        self.assertFalse(result['projection']['product_introduced'])
        delivered = self.delivered(result)
        self.assertTrue(delivered['projection']['product_introduced'])
        self.assertEqual(delivered['run_state'], self.delivered(delivered)['run_state'])

    def fracture_introduction(self):
        updates = self.unused_updates()
        facts = {'location': '小腿骨折了', 'diagnosis': '小腿骨折了',
                 'symptoms': '酸痛，胀痛', 'medication': '有在医院固定打石膏了'}
        for item in updates:
            if item['field'] in facts:
                item.update(value=facts[item['field']], evidence=facts[item['field']])
            if item['field'] == 'duration':
                item.update(status='unknown', value='伤后多久记不清',
                            evidence='伤后多久记不清')
        return self.call(updates=updates)

    def test_fracture_introduction_keeps_source_facts_and_catalog_package(self):
        result = self.fracture_introduction()
        text = result['reply_text']
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'introduce_product')
        assert_owner_response(self, result, 'product_intro')
        for field, value in (('location', '小腿骨折了'), ('diagnosis', '小腿骨折了'),
                             ('symptoms', '酸痛，胀痛')):
            self.assertEqual(result['projection']['slots'][field]['value'], value)
        self.assertEqual(result['projection']['purchase_package']['courses'], 2)
        self.assertEqual(result['projection']['purchase_package']['bottles'], 12)
        self.assertEqual(result['projection']['purchase_package']['days'], 24)
        self.assertNotIn('服用方法，还是价格', text)
        self.assertNotIn('伤后多久记不清', text)
        self.assertEqual(expected_target(result), 'product_ack')
        self.assertFalse(result['projection']['product_introduced'])
        for field in ('offered_package', 'accepted_package', 'quoted_package', 'link_package'):
            self.assertIsNone(result['projection'][field], field)
        delivered = self.delivered(result)
        self.assertTrue(delivered['projection']['product_introduced'])
        # This fixed introduction contains no package offer. Its delivery only
        # records the introduction, so the package remains unoffered.
        self.assertIsNone(delivered['projection']['offered_package'])
        self.assertIsNone(delivered['projection']['accepted_package'])
        self.assertIsNone(delivered['projection']['quoted_package'])
        self.assertIsNone(delivered['projection']['link_package'])

    def test_suitability_question_keeps_symptom_context_and_package_offer(self):
        intro = self.delivered(self.fracture_introduction())
        question = '这个药适合我用吗'
        result = self.call(intro, text=question, updates=[u('suitability_inquiry', question)])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'explain_product')
        assert_owner_response(self, result, 'first_use_suitability')
        self.assertEqual(result['projection']['slots'], intro['projection']['slots'])
        self.assertEqual(result['projection']['purchase_package']['bottles'], 12)
        self.assertEqual(result['projection']['question_target'], 'package_acceptance')
        self.assertIsNone(result['projection']['accepted_package'])
        self.assertIsNone(result['projection']['quoted_package'])
        self.assertIsNone(result['projection']['link_package'])

    def test_explicit_selection_after_introduction_includes_price_and_entry(self):
        intro = self.delivered(self.fracture_introduction())
        quote = self.call(intro, text='我选2个疗程', updates=[u('package_choice', '我选2个疗程')])
        self.assertEqual(quote['projection']['stage'], 'send_entry')
        assert_owner_response(self, quote, 'two_course_price')
        for fact in ('2个疗程', '12瓶', '24天', '852元', '216元'):
            self.assertIn(fact, ''.join(quote['reply_text'].split()))
        self.assertIsNone(quote['projection']['quoted_package'])
        self.assertIsNone(quote['projection']['link_package'])
        self.assertIn(ENTRY, quote['reply_text'])

    def test_unconfirmed_symptoms_are_not_inserted_into_the_product_reply(self):
        updates = self.unused_updates()
        for item in updates:
            if item['field'] == 'symptoms':
                item.update(status='unknown', value='不知道是不是麻木', evidence='不知道是不是麻木')
        result = self.call(updates=updates)
        assert_owner_response(self, result, 'product_intro')
        self.assertNotIn('不知道是不是麻木', result['reply_text'])
        self.assertEqual(result['projection']['slots']['location']['value'], '腿部')
        self.assertEqual(result['projection']['slots']['symptoms']['status'], 'unknown')
        self.assertEqual(result['projection']['purchase_package']['courses'], 2)

    def test_unused_customer_with_incomplete_intake_receives_introduction(self):
        updates = self.unused_updates()
        next(item for item in updates if item['field'] == 'duration').update(
            value='持续多久记不清', evidence='持续多久记不清', status='unknown')
        result = self.call(updates=updates)
        self.assertEqual(result['previous_sop_run']['projection']['outcome'], 'incomplete')
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'introduce_product')
        self.assertEqual(result['projection']['slots']['duration']['status'], 'unknown')

    def test_explicit_unused_wording_variants_receive_product_introduction(self):
        for history in ('我以前从未服过恒古', '我还没开始服用恒古', '之前没有服过这个药'):
            with self.subTest(history=history):
                result = self.call(updates=self.unused_updates(history=history))
                self.assertEqual(result['sop_id'], SOP_ID)
                self.assertEqual(result['transition']['reason'], 'first_use_introduction')
                self.assertEqual(result['projection']['stage'], 'introduce_product')
                self.assertEqual(result['projection']['sales_facts']['used_before']['value'], history)
                self.assertFalse(result['projection']['product_introduced'])
                self.assertIsNone(result['projection']['accepted_package'])

    def test_partial_use_or_no_effect_does_not_start_unused_introduction(self):
        for history in ('服用后没效果', '没有效果', '没服完这个药', '还没有服用完恒古',
                        '没用完恒古', '没吃过几次恒古', '没用多久恒古'):
            with self.subTest(history=history):
                result = self.call(updates=self.unused_updates(history=history))
                self.assertEqual(result['sop_id'], 'first_consultation')
                self.assertFalse(result.get('transition'))

    def test_no_answer_to_delivered_product_history_question_starts_introduction(self):
        updates = [item for item in self.unused_updates()
                   if item['field'] not in ('product_history', 'used_before')]
        pending = self.delivered(self.call(updates=updates))
        self.assertEqual(pending['projection']['asked'][-1], 'product_history')
        prepared = self.call(pending, updates=[u('product_history', '没有'),
                                              u('used_before', '没有', 'declined')],
                             text='没有', action='prepare')
        payload = copy.deepcopy(self.payload)
        result = asyncio.run(handle(dict(payload, action='reply_prepared', prepared=prepared), Runner()))
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['transition']['reason'], 'first_use_introduction')
        self.assertEqual(result['projection']['stage'], 'introduce_product')
        self.assertEqual(result['projection']['slots']['product_history']['status'], 'answered')
        self.assertEqual(result['projection']['sales_facts']['used_before']['status'], 'declined')
        self.assertNotIn('recommendation_intent', result['projection']['sales_facts'])

    def test_current_price_question_keeps_its_existing_answer_route(self):
        result = self.call(updates=self.unused_updates() + [u('price_inquiry', '多少钱')])
        self.assertEqual(result['transition']['reason'], 'consultation_purchase_requested')
        self.assertEqual(result['projection']['stage'], 'price_answer')

    def test_automatic_introduction_requires_grounded_unused_fact(self):
        valid = self.call(updates=self.unused_updates())['previous_sop_run']['projection']
        self.assertTrue(unused_after_intake(valid, 'first_consultation'))
        for status in ('answered', 'unknown'):
            changed = copy.deepcopy(valid)
            changed['sales_facts']['used_before']['status'] = status
            self.assertFalse(eligible(changed, None, 'first_consultation'))
        for value in ('不想说', '不清楚', '如果没有用过', '可能没用过', '没有印象'):
            changed = copy.deepcopy(valid)
            changed['sales_facts']['used_before'].update(value=value, evidence=value)
            self.assertFalse(eligible(changed, None, 'first_consultation'))
        for source in ('first_use_recommendation', 'first_use_other_medication'):
            self.assertFalse(unused_after_intake(valid, source))
        changed = copy.deepcopy(valid)
        changed['slots']['product_history'].update(status='unknown', value='不清楚', evidence='不清楚')
        changed['sales_facts']['used_before'].update(value='没有', evidence='没有')
        self.assertFalse(eligible(changed, None, 'first_consultation'))
        for control in ('pause', 'stop', 'handoff'):
            changed = dict(valid, control=control)
            self.assertFalse(eligible(changed, None, 'first_consultation'))
        for blocker in ('safety_issue', 'defer_purchase'):
            changed = copy.deepcopy(valid)
            changed['sales_facts'][blocker] = u(blocker, '客户明确表达', 'answered')
            self.assertFalse(eligible(changed, None, 'first_consultation'))
        for phase in ('awaiting', 'running'):
            self.assertFalse(eligible(dict(valid, phase=phase), None, 'first_consultation'))

    def test_unused_fact_during_intake_keeps_collecting(self):
        result = self.call(updates=[u('location', '腿痛'), u('product_history', '没用过恒古'),
                                    u('used_before', '没用过恒古', 'declined')])
        self.assertEqual(result['sop_id'], 'first_consultation')
        self.assertEqual(result['projection']['question_target'], 'duration')

    def objection(self):
        quote = self.delivered(legacy_quote(self.enter('package_choice')))
        return self.call(quote, updates=[u('price_objection', '还是很贵啊')])

    def test_completed_intake_price_entry_unknown_use_and_catalog(self):
        result = self.enter()
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'price_answer')
        package = result['projection']['answer_package']
        self.assertEqual([package[k] for k in ('courses', 'bottles', 'days', 'total', 'saving')],
                         [2, 12, 24, 852, 216])
        compact = ''.join(result['reply_text'].split())
        for fact in ('2个疗程', '12瓶', '852元'):
            self.assertIn(fact, compact)
        self.assertIsNone(result['run_state']['steps'][0]['package'])
        self.assertIsNone(result['projection']['accepted_package'])
        self.assertIsNone(result['projection']['quoted_package'])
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
        assert_owner_response(self, gift, 'price_objection')
        self.assertEqual(gift['projection']['purchase_package']['gift_boxes'], 1)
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
        assert_owner_response(self, link, 'purchase_entry')
        self.assertEqual(link['reply_text'].count(ENTRY), 1)
        for fragment in ('预约开方', '2个疗程的', '提交订单'):
            self.assertIn(fragment, ''.join(link['reply_text'].split()))
        for fragment in ('852', '田七', '给您介绍一下'):
            self.assertNotIn(fragment, link['reply_text'])
        delivered = self.delivered(link)
        self.assertEqual(delivered['projection']['stage'], 'wait_order')
        self.assertEqual(delivered['run_state'], self.delivered(delivered)['run_state'])
        pending = self.call(delivered, text='我下单了')
        self.assertEqual(pending['projection']['payment_status'], 'unknown')
        self.assertNotIn(ENTRY, pending['reply_text'])

    def test_missing_quote_receipt_does_not_enable_gift_or_entry(self):
        quote = self.enter('package_choice')
        self.assertIsNone(quote['projection']['quoted_package'])
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.call(quote, action='delivered', delivery_receipt=None)
        objection = self.call(quote, updates=[u('price_objection', '还是很贵啊')])
        self.assertEqual(objection['projection']['stage'], 'price_objection')
        self.assertIsNone(objection['projection']['quoted_package'])
        self.assertEqual(objection['projection']['price_objection_delivered_step'], 0)
        confirm = self.call(objection, updates=[u('quote_confirmation', '试试看吧')])
        self.assertNotEqual(confirm['projection']['stage'], 'send_entry')
        self.assertNotIn(ENTRY, confirm['reply_text'])

    def test_one_course_change_sends_entry_and_resets_gift_delivery(self):
        gift = self.delivered(self.objection())
        changed = self.call(gift, updates=[u('package_choice', '改成1个疗程'),
                                         u('quote_confirmation', '好的')])
        self.assertEqual(changed['projection']['stage'], 'send_entry')
        self.assertEqual(changed['projection']['package']['bottles'], 6)
        assert_owner_response(self, changed, 'two_course_price')
        self.assertIn('456元', ''.join(changed['reply_text'].split()))
        self.assertIn(ENTRY, changed['reply_text'])
        self.assertEqual(changed['projection']['purchase_package']['gift_boxes'], 1)
        self.assertIsNone(changed['projection']['gift_package'])
        changed = self.delivered(changed)
        self.assertIsNone(changed['projection']['gift_package'])
        objection = self.call(changed, updates=[u('price_objection', '还是贵')])
        self.assertEqual(objection['projection']['stage'], 'discuss_budget')
        self.assertIn('按瓶购买', objection['reply_text'])
        self.assertIsNone(objection['projection']['gift_package'])
        self.assertIsNone(self.delivered(objection)['projection']['gift_package'])

    def test_pause_stop_handoff_deferral_and_safety(self):
        for control in ('pause', 'stop', 'handoff'):
            with self.subTest(control=control):
                result = self.call(self.enter('package_choice'), text='暂停', control=control)
                self.assertEqual(result['projection']['stage'], control)
                self.assertIsNone(result['projection']['pending_action'])
                still = self.call(result, updates=[u('price_inquiry', '多少钱')])
                self.assertEqual(still['projection']['stage'], 'price_answer' if control == 'stop' else control)
                resumed = self.call(still, text='继续', control='resume')
                self.assertEqual(resumed['projection']['stage'], 'quote_package')
        for field, stage in (('defer_purchase', 'deferred'), ('safety_issue', 'safety')):
            with self.subTest(field=field):
                result = self.call(self.enter(), updates=[u(field, '先不买' if field == 'defer_purchase' else '用了不舒服')])
                self.assertEqual(result['projection']['stage'], stage)
                self.assertNotIn(ENTRY, result['reply_text'])
                self.assertNotIn('852', result['reply_text'])

    def test_preparation_no_reanalysis_and_tampering_rejected(self):
        prepared = self.enter('package_choice', action='prepare')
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
                generated = assert_public_or_identity(self, lambda: asyncio.run(handle(bad, Runner(text='12瓶只要1元') if kind == 'reply' else Runner())))

    def test_other_medication_uses_two_course_default_without_recurrence_or_old_injury(self):
        updates = [u('used_before', '没有用过恒古', 'declined'),
                   u('other_medication', '有在用其他药'), u('medication_name', '药品甲'),
                   u('medication_orthopedic', '用于骨折恢复')]
        source = self.call(updates=updates)
        self.assertEqual(source['sop_id'], 'first_use_other_medication')
        unsent = self.call(source, updates=[u('price_inquiry', '多少钱')])
        self.assertEqual(unsent['sop_id'], source['sop_id'])
        source = self.delivered(source)
        answer = self.call(source, updates=[u('price_inquiry', '多少钱')])
        self.assertEqual(answer['sop_id'], source['sop_id'])
        self.assertTrue(answer['projection']['product_introduced'])
        self.assertEqual(answer['projection']['stage'], 'price_answer')
        self.assertEqual(answer['projection']['answer_package']['bottles'], 12)
        assert_owner_response(self, answer, 'two_course_price')
        self.assertIn('852元', ''.join(answer['reply_text'].split()))
        self.assertNotIn('彝药', answer['reply_text'])
        self.assertEqual(answer['sop_run_id'], source['sop_run_id'])
        self.assertIsNone(answer['projection']['accepted_package'])
        self.assertIsNone(answer['projection']['quoted_package'])

    def test_legacy_first_use_delivered_quote_preserves_18_bottle_package(self):
        # Construct a persisted legacy native run directly; current intake now routes to the new SOP.
        binding = dict(scope='synthetic', conversation_id='c1', request_id='legacy-quote', through_seq=0)
        command = dict(action='advance', binding=binding, saved=None, sop_id='first_use_recommendation',
                       sop_version='1', has_customer_message=True,
                       analysis=dict(updates=[u('used_before', '没用过', 'declined'),
                                              u('package_choice', '我选3个疗程')], control='continue'))
        legacy = asyncio.run(advance(command))
        legacy.update(version=VERSION, agent_state={}, analysis=command['analysis'],
                      reply_text=legacy['projection']['response_text'])
        legacy = legacy_quote(legacy)
        self.assertEqual(legacy['projection']['package']['bottles'], 18)
        legacy = self.delivered(legacy)
        result = self.call(legacy, updates=[u('price_objection', '还是很贵啊')])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'price_objection')
        self.assertEqual(result['projection']['package']['bottles'], 18)
        self.assertEqual(result['projection']['quoted_package'], 'bottles_18')
        self.assertNotIn('1278', result['reply_text'])
        self.assertNotIn('彝药', result['reply_text'])
        assert_owner_response(self, result, 'price_objection')
        self.assertEqual(result['projection']['purchase_package']['gift_boxes'], 1)


if __name__ == '__main__':
    unittest.main()

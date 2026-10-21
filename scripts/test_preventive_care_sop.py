from reception_test_support import assert_public_or_identity
from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
"""Preventive-care transitions using the real engine and an injected model boundary."""
import asyncio
import copy
import json
import unittest

import test_repurchase_sop as support
from test_repurchase_sop import Runner, u
from preventive_care_sop import SOP_ID, ENTRY, validate_reply
from reception_test_support import handle
from human_response_templates import render_human_response
from repurchase_sop import CATALOG_FACTS


class PreventiveCareTests(unittest.TestCase):
    call = support.RepurchaseTests.call

    def no_discomfort(self):
        return [u('symptoms', '没有不舒服'), u('current_discomfort', '没有不舒服', 'declined')]

    def enter(self, action='reply', **kwargs):
        return self.call(updates=self.no_discomfort() + [u('preventive_care_intent', '只是想预防保健')],
                         action=action, **kwargs)

    def test_no_discomfort_only_asks_preventive_intent(self):
        result = self.call(updates=self.no_discomfort())
        self.assertEqual(result['sop_id'], 'first_consultation')
        self.assertEqual(result['projection']['question_target'], 'preventive_care_intent')
        self.assertNotIn('duration', result['projection'].get('asked', []))

    def test_confirmed_intent_finishes_intake_and_starts_distinct_run(self):
        intake = self.call(updates=self.no_discomfort())
        intake = self.call(intake, action='delivered')
        result = self.call(intake, updates=[u('preventive_care_intent', '是的')])
        self.assertEqual(result['sop_id'], SOP_ID)
        previous = result['previous_sop_run']
        self.assertEqual(previous['sop_id'], 'first_consultation')
        self.assertEqual(previous['projection']['outcome'], 'preventive_care')
        self.assertEqual(previous['run_state']['phase'], 'completed')
        self.assertNotEqual(result['sop_run_id'], previous['sop_run_id'])
        self.assertEqual(result['projection']['slots'], previous['projection']['slots'])
        self.assertEqual(result['transition']['reason'], 'preventive_care_confirmed')

    def test_both_evidence_signals_required(self):
        cases = [[], [u('preventive_care_intent', '只是想保健')],
                 [u('symptoms', '没有不舒服')],
                 [u('current_discomfort', '没有不舒服', 'declined')],
                 self.no_discomfort(),
                 self.no_discomfort() + [u('preventive_care_intent', '不想保健', 'declined')]]
        for updates in cases:
            with self.subTest(updates=updates):
                self.assertEqual(self.call(updates=updates)['sop_id'], 'first_consultation')

    def test_no_diagnosis_does_not_imply_no_discomfort(self):
        result = self.call(updates=[u('diagnosis', '没有确诊'),
                                   u('preventive_care_intent', '想做日常保健')])
        self.assertEqual(result['sop_id'], 'first_consultation')

    def test_pause_and_safety_prevent_initial_handoff(self):
        self.assertEqual(self.enter(control='pause')['sop_id'], 'first_consultation')
        result = self.call(updates=self.no_discomfort() +
                           [u('preventive_care_intent', '只是想预防保健'),
                            u('safety_issue', '服药后不舒服')])
        self.assertEqual(result['sop_id'], 'first_consultation')

    def test_current_symptoms_cannot_enter_despite_preventive_intent(self):
        result = self.call(updates=[u('symptoms', '膝盖疼'), u('current_discomfort', '膝盖疼'),
                                   u('preventive_care_intent', '想保健')])
        self.assertEqual(result['sop_id'], 'first_consultation')

    def test_historical_customer_evidence_can_enter(self):
        updates = [u('symptoms', '没有不舒服', source='prior:0'),
                   u('current_discomfort', '没有不舒服', 'declined', source='prior:0'),
                   u('preventive_care_intent', '只想预防保健', source='prior:0')]
        result = self.call(updates=updates,
                           context=dict(prior_messages=[dict(role='user', content='没有不舒服，只想预防保健')],
                                        new_customer_message='谢谢'))
        self.assertEqual(result['sop_id'], SOP_ID)

    def test_assistant_evidence_cannot_authorize_entry(self):
        generated = assert_public_or_identity(self, lambda: self.call(updates=self.no_discomfort() + [u('preventive_care_intent', '只是想预防保健', source='prior:0')], context=dict(prior_messages=[dict(role='assistant', content='只是想预防保健')], new_customer_message='没有不舒服')))

    def test_quote_uses_current_catalog_without_purchase_entry(self):
        result = self.call(self.enter(), updates=[u('price_inquiry', '1个疗程多少钱')])
        self.assertEqual(result['projection']['stage'], 'quote_package')
        package = result['projection']['package']
        self.assertEqual((package['bottles'], package['total'], package['saving'], package['days']),
                         (6, 456, 78, 12))
        compact = ''.join(result['reply_text'].split())
        for fact in ('6瓶', '456元', '78元', '12天'):
            self.assertIn(fact, compact)
        self.assertIn(render_human_response('two_course_price', package=package, catalog=CATALOG_FACTS),
                      result['reply_text'])
        self.assertNotIn(ENTRY, result['reply_text'])
        self.assertEqual(result['projection']['prescription_status'], 'unknown')
        self.assertEqual(result['projection']['suitability'], 'requires_doctor_assessment')

    def test_acknowledgment_does_not_authorize_link(self):
        result = self.call(self.enter(), updates=[u('price_inquiry', '多少钱')])
        result = self.call(result, action='delivered')
        result = self.call(result, updates=[u('quote_confirmation', '好')])
        self.assertNotEqual(result['projection']['stage'], 'send_entry')
        self.assertNotIn(ENTRY, result['reply_text'])

    def test_explicit_request_sends_appointment_entry_and_preserves_unknown_status(self):
        result = self.call(self.enter(), updates=[u('request_link', '发预约开方入口')])
        self.assertEqual(result['projection']['stage'], 'send_entry')
        self.assertIn(ENTRY, result['reply_text'])
        self.assertIn('预约开方', result['reply_text'])
        self.assertIn(render_human_response('purchase_entry', package=result['projection']['package'],
                                           catalog=CATALOG_FACTS, entry=ENTRY), result['reply_text'])
        for key in ('order_status', 'payment_status', 'prescription_status'):
            self.assertEqual(result['projection'][key], 'unknown')
        for claim in ('已开方', '已付款', '已下单'):
            self.assertNotIn(claim, result['reply_text'])

    def test_generated_intro_cannot_advance_until_delivered(self):
        intro = self.enter()
        premature = self.call(intro, updates=[u('product_ack', '了解了')])
        self.assertEqual(premature['projection']['stage'], 'introduce_product')
        delivered = self.call(premature, action='delivered')
        result = self.call(delivered, updates=[u('product_ack', '了解了')])
        self.assertEqual(result['projection']['stage'], 'explain_suitability')
        self.assertEqual(result['sop_run_id'], intro['sop_run_id'])
        self.assertEqual(result['previous_sop_run'], intro['previous_sop_run'])

    def test_delivered_restart_and_idempotency(self):
        result = self.call(self.enter(), updates=[u('request_link', '发链接')])
        delivered = self.call(result, action='delivered')
        again = self.call(delivered, action='delivered')
        self.assertEqual(delivered['run_state'], again['run_state'])
        restored = self.call(json.loads(json.dumps(delivered)), text='谢谢')
        self.assertIn('send_entry', restored['run_state']['steps'][0]['delivered_stages'])
        self.assertEqual(restored['conversation_state']['mode'], 'natural')
        self.assertNotIn(ENTRY, restored['reply_text'])
        self.assertEqual(restored['sop_run_id'], result['sop_run_id'])
        self.assertEqual(restored['previous_sop_run'], result['previous_sop_run'])
        resumed = self.call(restored, text='继续按刚才的安排说', control='resume')
        self.assertEqual(resumed['projection']['stage'], 'wait_assessment')
        self.assertNotIn(ENTRY, resumed['reply_text'])

    def test_pause_persists_until_resume(self):
        result = self.call(self.enter(), text='先暂停', control='pause')
        self.assertEqual(result['projection']['stage'], 'pause')
        result = self.call(result, updates=[u('request_link', '发链接')])
        self.assertEqual(result['projection']['stage'], 'pause')
        result = self.call(result, text='继续聊', control='resume')
        self.assertNotEqual(result['projection']['stage'], 'pause')
        self.assertNotIn(ENTRY, result['reply_text'])

    def test_deferral_persists_then_explicit_intent_resumes(self):
        result = self.call(self.enter(), updates=[u('defer_purchase', '暂不考虑')])
        self.assertEqual(result['projection']['stage'], 'deferred')
        result = self.call(result, text='谢谢')
        self.assertEqual(result['projection']['stage'], 'deferred')
        result = self.call(result, updates=[u('request_link', '想继续预约开方，请发入口')])
        self.assertEqual(result['projection']['stage'], 'send_entry')

    def test_changed_symptoms_return_to_new_intake_with_history(self):
        old = self.enter()
        result = self.call(old, updates=[u('symptoms', '最近膝盖疼'),
                                         u('current_discomfort', '最近膝盖疼')])
        self.assertEqual(result['sop_id'], 'first_consultation')
        self.assertEqual(result['transition']['reason'], 'preventive_care_reassessment')
        self.assertNotEqual(result['sop_run_id'], old['sop_run_id'])
        self.assertEqual(result['previous_sop_run']['sop_id'], SOP_ID)
        self.assertEqual(result['previous_sop_run']['previous_sop_run'], old['previous_sop_run'])
        self.assertEqual(result['projection']['slots']['symptoms']['value'], '最近膝盖疼')

    def test_reassessment_preserves_exact_slots_without_duplicate_update(self):
        result = self.call(self.enter(), updates=[u('symptoms', '最近膝盖疼'),
                                                  u('current_discomfort', '最近膝盖疼')])
        self.assertEqual(result['sop_id'], 'first_consultation')
        source_slots = result['previous_sop_run']['projection']['slots']
        target_slots = result['projection']['slots']
        self.assertEqual(target_slots, source_slots)
        symptom = target_slots['symptoms']
        self.assertEqual(symptom['value'], '最近膝盖疼')
        self.assertEqual([item['value'] for item in symptom['history']], ['没有不舒服'])
        self.assertNotIn(symptom['request_id'], [item['request_id'] for item in symptom['history']])

    def test_changed_diagnosis_returns_to_intake(self):
        result = self.call(self.enter(), updates=[u('diagnosis', '之前确诊过骨关节炎')])
        self.assertEqual(result['sop_id'], 'first_consultation')
        self.assertEqual(result['transition']['reason'], 'preventive_care_reassessment')

    def test_reassessment_prepare_join_validates_transition(self):
        prepared = self.call(self.enter(), updates=[u('symptoms', '现在膝盖疼'),
                                                    u('current_discomfort', '现在膝盖疼')], action='prepare')
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        result = asyncio.run(handle(payload, Runner()))
        self.assertEqual(result['sop_id'], 'first_consultation')
        self.assertEqual(result['transition']['reason'], 'preventive_care_reassessment')
        bad = copy.deepcopy(payload)
        bad['prepared']['transition']['reason'] = 'forged'
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(bad, Runner())))

    def test_prepare_join_without_reanalysis_and_tampering_rejected(self):
        prepared = self.enter(action='prepare')
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        runner = Runner()
        result = asyncio.run(handle(payload, runner))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
        self.assertEqual(result['previous_sop_run'], prepared['previous_sop_run'])
        for path in ('transition', 'previous'):
            bad = copy.deepcopy(payload)
            if path == 'transition':
                bad['prepared']['transition']['from_sop_run_id'] = 'forged'
            else:
                bad['prepared']['previous_sop_run']['projection']['sales_facts'].pop('preventive_care_intent')
            with self.subTest(path=path):
                generated = assert_public_or_identity(self, lambda: asyncio.run(handle(bad, Runner())))

    def test_new_sop_cannot_skip_completed_intake(self):
        with self.assertRaises(ValueError):
            self.call(sop_id=SOP_ID)

    def test_reply_must_preserve_grounded_text(self):
        result = self.enter()
        with self.assertRaises(ValueError):
            validate_reply('您身体都有淤堵，先吃一个疗程。', result['projection'])


if __name__ == '__main__':
    unittest.main()

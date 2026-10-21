"""Real SOPEngine contracts; injected inference, no customer or booking writes."""
import asyncio
import copy
import json
import unittest
from reception_agent import handle
import test_repurchase_sop as support
from test_repurchase_sop import Runner, u
from internet_hospital_sop import SOP_ID, OFFER, INTRO, ARCHIVE, BOOKED, CONSULTATION_ENTRY


class HospitalReferralTests(unittest.TestCase):
    call = support.RepurchaseTests.call

    def enter(self, **kwargs):
        return self.call(updates=[u('diagnosis', '医院说是胃炎'), u('disease_referral', '医院说是胃炎')], **kwargs)

    def delivered(self, result):
        return self.call(result, action='delivered')

    def archive(self):
        offer = self.delivered(self.enter())
        intro = self.call(offer, updates=[u('consultation_intent', '好的')])
        intro = self.delivered(intro)
        archive = self.call(intro, updates=[u('referral_intro_ack', '好的')])
        return self.delivered(archive)

    def test_early_transition_preserves_first_consultation_and_exact_offer(self):
        result = self.enter()
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['reply_text'], OFFER)
        previous = result['previous_sop_run']
        self.assertEqual(previous['run_state']['phase'], 'completed')
        self.assertEqual(previous['projection']['outcome'], 'referral')
        self.assertIsNone(previous['projection']['question_target'])
        self.assertEqual(result['projection']['slots'], previous['projection']['slots'])
        self.assertNotEqual(result['sop_run_id'], previous['sop_run_id'])
        self.assertEqual(result['transition']['reason'], 'disease_referral_confirmed')

    def test_no_routing_without_explicit_grounded_disease_classification(self):
        cases = [[], [u('diagnosis', '胃炎')], [u('disease_referral', '胃炎')],
                 [u('diagnosis', '骨关节炎'), u('disease_referral', '骨关节炎', 'declined')],
                 [u('diagnosis', '疾病不明', 'unknown'), u('disease_referral', '疾病不明', 'unknown')],
                 [u('diagnosis', '腰突和胃炎'), u('disease_referral', '腰突和胃炎', 'unknown')],
                 [u('diagnosis', '怀疑胃炎'), u('disease_referral', '怀疑胃炎', 'unknown')],
                 [u('diagnosis', '胃炎'), u('disease_referral', '膝盖酸痛')]]
        for updates in cases:
            with self.subTest(updates=updates):
                self.assertEqual(self.call(updates=updates)['sop_id'], 'first_consultation')

    def test_referral_has_priority_over_medication_and_purchase(self):
        signals = [u('diagnosis', '胃炎'), u('disease_referral', '胃炎'),
                   u('used_before', '没用过', 'declined'), u('other_medication', '正在用其他药'),
                   u('recommendation_intent', '推荐一下')]
        self.assertEqual(self.call(updates=signals)['sop_id'], SOP_ID)

    def test_conversation_finishes_without_archive_fields_photos_or_booking_receipt(self):
        archive = self.archive()
        self.assertEqual(archive['projection']['response_text'], ARCHIVE)
        self.assertEqual(archive['projection']['stage'], 'collect_archive')
        result = self.call(archive, updates=[u('archive_complete', '填完了')])
        self.assertEqual(result['reply_text'], BOOKED)
        self.assertIn('已经帮您约好了', result['reply_text'])
        self.assertIn(CONSULTATION_ENTRY, result['reply_text'])
        self.assertEqual(result['projection']['stage'], 'send_booking')
        self.assertNotIn('archive_age', result['projection']['sales_facts'])
        delivered = self.delivered(result)
        self.assertEqual(delivered['projection']['stage'], 'complete')
        self.assertEqual(delivered['run_state']['phase'], 'completed')
        self.assertEqual(delivered['projection']['completion_basis'], 'conversation_only')
        self.assertEqual(delivered['run_state'], self.delivered(delivered)['run_state'])
        restored = json.loads(json.dumps(delivered))
        again = self.call(restored, text='谢谢')
        self.assertEqual(again['sop_run_id'], delivered['sop_run_id'])
        self.assertNotIn('已经帮您约好了', again['reply_text'])

    def test_acknowledgements_advance_only_the_delivered_stage(self):
        offer = self.enter()
        intro = self.call(offer, updates=[u('consultation_intent', '好的')])
        self.assertEqual(intro['projection']['stage'], 'offer_referral')
        offer = self.delivered(offer)
        intro = self.call(offer, updates=[u('consultation_intent', '好的'),
                                        u('referral_intro_ack', '好的'), u('archive_complete', '都填完了')])
        self.assertEqual(intro['reply_text'], INTRO)
        intro = self.delivered(intro)
        archive = self.call(intro, updates=[u('referral_intro_ack', '好的')])
        self.assertEqual(archive['reply_text'], ARCHIVE)
        archive = self.delivered(archive)
        partial = self.call(archive, text='照片发了')
        self.assertEqual(partial['projection']['stage'], 'collect_archive')
        self.assertNotIn(CONSULTATION_ENTRY, partial['reply_text'])

    def test_decline_and_pause_do_not_send_booking(self):
        offer = self.delivered(self.enter())
        refused = self.call(offer, updates=[u('consultation_intent', '先不用', 'declined')])
        self.assertEqual(refused['projection']['stage'], 'declined')
        self.assertIsNone(refused['asked_target'])
        resumed = self.call(refused, updates=[u('consultation_intent', '帮我预约')])
        self.assertEqual(resumed['reply_text'], INTRO)
        archive = self.archive()
        for control in ('pause', 'stop', 'handoff'):
            paused = self.call(archive, text='暂停', control=control)
            blocked = self.call(paused, updates=[u('archive_complete', '填完了')])
            self.assertEqual(blocked['projection']['stage'], control)
            self.assertNotIn(CONSULTATION_ENTRY, blocked['reply_text'])
            resumed = self.call(blocked, updates=[u('archive_complete', '填完了')], control='resume')
            self.assertEqual(resumed['reply_text'], BOOKED)

    def test_prepare_reply_prepared_reuses_analysis_and_rejects_tampering(self):
        for saved, updates in [(None, [u('diagnosis', '胃炎'), u('disease_referral', '胃炎')]),
                               (self.archive(), [u('archive_complete', '填完了')])]:
            prepared = self.call(saved, updates=updates, action='prepare')
            payload = copy.deepcopy(self.payload)
            payload.update(action='reply_prepared', prepared=prepared)
            runner = Runner()
            result = asyncio.run(handle(payload, runner))
            self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
            self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
            if saved is None:
                bad = copy.deepcopy(payload)
                bad['prepared']['transition']['reason'] = 'negative_feedback_confirmed'
                with self.assertRaises(ValueError):
                    asyncio.run(handle(bad, Runner()))

    def test_delivery_is_reply_receipt_only_and_requires_matching_identity(self):
        result = self.enter()
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.call(result, action='delivered', delivery_receipt=None)
        archived = self.delivered(result)
        self.assertEqual(archived['previous_sop_run'], result['previous_sop_run'])

    def test_pause_blocks_entry_and_explicit_resume_allows_it(self):
        paused = self.enter(control='pause')
        self.assertEqual(paused['sop_id'], 'first_consultation')
        self.assertEqual(self.call(paused, text='收到')['sop_id'], 'first_consultation')
        self.assertEqual(self.call(paused, text='继续', control='resume')['sop_id'], SOP_ID)

    def test_corrected_diagnosis_invalidates_old_routing_signal(self):
        paused = self.enter(control='pause')
        changed = self.call(paused, updates=[u('diagnosis', '骨关节炎')], control='resume')
        self.assertEqual(changed['sop_id'], 'first_consultation')
        self.assertNotIn('disease_referral', changed['projection']['sales_facts'])

    def test_direct_entry_and_wrong_reply_are_rejected(self):
        self.enter()
        payload = copy.deepcopy(self.payload)
        payload.update(sop_id=SOP_ID, saved=None)
        with self.assertRaises(ValueError):
            asyncio.run(handle(payload, Runner()))
        payload = copy.deepcopy(self.payload)
        with self.assertRaisesRegex(ValueError, 'configured text'):
            asyncio.run(handle(payload, Runner([u('diagnosis', '医院说是胃炎'), u('disease_referral', '医院说是胃炎')], text='已经约好了')))


if __name__ == '__main__':
    unittest.main()

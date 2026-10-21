"""Unknown-diagnosis dialogue contracts with real SOPEngine and injected analysis.

These checks exercise deterministic routing and delivery, not model classification
or real archive/booking operations.
"""
import asyncio
import copy
import json
import unittest
from reception_agent import handle
import test_repurchase_sop as support
from test_repurchase_sop import Runner, u
from unknown_diagnosis_sop import SOP_ID, OFFER, INTRO, ARCHIVE, BOOKED, CONSULTATION_ENTRY


def unknown_updates(text='我不知道是什么病', marker_status='answered'):
    return [u('diagnosis', text, 'unknown'), u('diagnosis_unknown', text, marker_status)]


class UnknownDiagnosisTests(unittest.TestCase):
    call = support.RepurchaseTests.call

    def enter(self, **kwargs):
        return self.call(updates=unknown_updates(), **kwargs)

    def delivered(self, result):
        return self.call(result, action='delivered')

    def archive(self):
        offer = self.delivered(self.enter())
        intro = self.delivered(self.call(offer, updates=[u('consultation_intent', '好的')]))
        return self.delivered(self.call(intro, updates=[u('referral_intro_ack', '好的')]))

    def test_immediate_transition_preserves_first_consultation_and_offer(self):
        old = self.delivered(self.call(updates=[u('location', '膝盖')]))
        result = self.call(old, updates=unknown_updates())
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['reply_text'], OFFER)
        previous = result['previous_sop_run']
        self.assertEqual(previous['sop_id'], 'first_consultation')
        self.assertEqual(previous['sop_run_id'], old['sop_run_id'])
        self.assertEqual(previous['run_state']['phase'], 'completed')
        self.assertEqual(previous['projection']['outcome'], 'unknown_diagnosis')
        self.assertIsNone(previous['projection']['question_target'])
        self.assertEqual(result['projection']['slots'], previous['projection']['slots'])
        self.assertEqual(result['projection']['slots']['location']['value'], '膝盖')
        self.assertNotEqual(result['sop_run_id'], previous['sop_run_id'])
        self.assertEqual(result['transition']['reason'], 'diagnosis_unknown_confirmed')
        self.assertEqual([stage for stage, _ in self.runner.calls], ['analysis', 'reply'])

    def test_missing_symptom_suspected_other_person_and_refusal_do_not_route(self):
        cases = [[], [u('symptoms', '膝盖酸痛')],
                 [u('diagnosis', '我不知道是什么病', 'unknown')],
                 [u('diagnosis', '怀疑是胃炎', 'unknown')],
                 [u('diagnosis', '我妈妈不知道是什么病', 'unknown')],
                 [u('diagnosis', '我不想说诊断', 'declined')],
                 [u('diagnosis', '医院确诊骨关节炎'), u('diagnosis_unknown', '医院确诊骨关节炎')],
                 unknown_updates(marker_status='declined'),
                 [u('diagnosis_unknown', '我不知道是什么病')],
                 [u('diagnosis', '我不知道是什么病', 'unknown'), u('diagnosis_unknown', '膝盖酸痛')]]
        for updates in cases:
            with self.subTest(updates=updates):
                self.assertEqual(self.call(updates=updates)['sop_id'], 'first_consultation')

    def test_short_answer_requires_actual_latest_diagnosis_question(self):
        first = self.call(updates=[u('location', '膝盖'), u('duration', '半年'), u('symptoms', '酸痛')])
        self.assertEqual(first['asked_target'], 'diagnosis')
        first = self.delivered(first)
        self.assertEqual(first['projection']['asked'][-1], 'diagnosis')
        result = self.call(first, updates=unknown_updates('不知道'))
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['analysis']['updates'][1]['status'], 'unknown')
        wrong_target = self.delivered(self.call())
        with self.assertRaises(ValueError):
            self.call(wrong_target, updates=unknown_updates('不知道'))

    def test_no_context_short_unknown_marker_does_not_route(self):
        result = self.call(updates=unknown_updates('不知道', marker_status='unknown'))
        self.assertEqual(result['sop_id'], 'first_consultation')

    def test_other_person_long_unknown_marker_does_not_route(self):
        result = self.call(updates=unknown_updates('我妈妈不知道是什么病', marker_status='unknown'))
        self.assertEqual(result['sop_id'], 'first_consultation')

    def test_unknown_route_precedes_medication_or_recommendation(self):
        updates = unknown_updates() + [u('used_before', '没用过', 'declined'),
                                      u('other_medication', '正在用其他药'),
                                      u('recommendation_intent', '推荐一下')]
        self.assertEqual(self.call(updates=updates)['sop_id'], SOP_ID)

    def test_dialogue_finishes_without_archive_photos_or_booking_receipt(self):
        archive = self.archive()
        self.assertEqual(archive['projection']['response_text'], ARCHIVE)
        self.assertEqual(archive['projection']['stage'], 'collect_archive')
        result = self.call(archive, updates=[u('archive_complete', '已填完回复')])
        self.assertEqual(result['reply_text'], BOOKED)
        self.assertIn('我先建档约医生', result['reply_text'])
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

    def test_only_one_delivered_step_advances_per_reply(self):
        offer = self.enter()
        premature = self.call(offer, updates=[u('consultation_intent', '好的')])
        self.assertEqual(premature['projection']['stage'], 'offer_referral')
        offer = self.delivered(offer)
        intro = self.call(offer, updates=[u('consultation_intent', '好的'),
                                        u('referral_intro_ack', '好的'), u('archive_complete', '都填完了')])
        self.assertEqual(intro['reply_text'], INTRO)
        self.assertEqual(intro['projection']['stage'], 'send_doctor_intro')
        intro = self.delivered(intro)
        archive = self.call(intro, updates=[u('referral_intro_ack', '好的'), u('archive_complete', '都填完了')])
        self.assertEqual(archive['reply_text'], ARCHIVE)
        self.assertEqual(archive['projection']['stage'], 'collect_archive')
        archive = self.delivered(archive)
        partial = self.call(archive, text='照片发了')
        self.assertEqual(partial['projection']['stage'], 'collect_archive')
        self.assertNotIn(CONSULTATION_ENTRY, partial['reply_text'])

    def test_fee_question_is_not_consent(self):
        offer = self.delivered(self.enter())
        result = self.call(offer, updates=[u('consultation_fee_inquiry', '多少钱')])
        self.assertEqual(result['projection']['stage'], 'offer_referral')
        self.assertNotIn(CONSULTATION_ENTRY, result['reply_text'])

    def test_decline_pause_and_explicit_resume(self):
        offer = self.delivered(self.enter())
        refused = self.call(offer, updates=[u('consultation_intent', '先不用', 'declined')])
        self.assertEqual(refused['projection']['stage'], 'declined')
        self.assertIsNone(refused['asked_target'])
        waiting = self.call(refused, text='谢谢')
        self.assertEqual(waiting['projection']['stage'], 'declined')
        resumed = self.call(waiting, updates=[u('consultation_intent', '帮我预约')])
        self.assertEqual(resumed['reply_text'], INTRO)
        archive = self.archive()
        for control in ('pause', 'stop', 'handoff'):
            with self.subTest(control=control):
                paused = self.call(archive, text='暂停', control=control)
                blocked = self.call(paused, updates=[u('archive_complete', '填完了')])
                self.assertEqual(blocked['projection']['stage'], control)
                self.assertNotIn(CONSULTATION_ENTRY, blocked['reply_text'])
                resumed = self.call(blocked, updates=[u('archive_complete', '填完了')], control='resume')
                self.assertEqual(resumed['reply_text'], BOOKED)

    def test_prepare_reply_reuses_analysis_and_rejects_transition_tampering(self):
        for saved, updates in [(None, unknown_updates()), (self.archive(), [u('archive_complete', '填完了')])]:
            prepared = self.call(saved, updates=updates, action='prepare')
            payload = copy.deepcopy(self.payload)
            payload.update(action='reply_prepared', prepared=prepared)
            runner = Runner()
            result = asyncio.run(handle(payload, runner))
            self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
            self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
            if saved is None:
                bad = copy.deepcopy(payload)
                bad['prepared']['transition']['reason'] = 'disease_referral_confirmed'
                with self.assertRaises(ValueError):
                    asyncio.run(handle(bad, Runner()))

    def test_delivery_requires_matching_reply_receipt_and_keeps_history(self):
        result = self.enter()
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.call(result, action='delivered', delivery_receipt=None)
        bad_binding = copy.deepcopy(result['binding'])
        bad_binding['request_id'] = 'wrong-request'
        with self.assertRaises(ValueError):
            self.call(result, action='delivered', binding=bad_binding)
        delivered = self.delivered(result)
        self.assertEqual(delivered['previous_sop_run'], result['previous_sop_run'])

    def test_pause_blocks_entry_until_resume_and_correction_clears_marker(self):
        paused = self.enter(control='pause')
        self.assertEqual(paused['sop_id'], 'first_consultation')
        self.assertEqual(self.call(paused, text='收到')['sop_id'], 'first_consultation')
        self.assertEqual(self.call(paused, text='继续', control='resume')['sop_id'], SOP_ID)
        changed = self.call(paused, updates=[u('diagnosis', '医院确诊骨关节炎')], control='resume')
        self.assertEqual(changed['sop_id'], 'first_consultation')
        self.assertNotIn('diagnosis_unknown', changed['projection']['sales_facts'])

    def test_direct_entry_and_rewritten_reply_are_rejected(self):
        self.enter()
        payload = copy.deepcopy(self.payload)
        payload.update(sop_id=SOP_ID, saved=None)
        with self.assertRaises(ValueError):
            asyncio.run(handle(payload, Runner()))
        payload = copy.deepcopy(self.payload)
        with self.assertRaisesRegex(ValueError, 'configured text'):
            asyncio.run(handle(payload, Runner(unknown_updates(), text='已经约好了')))


if __name__ == '__main__':
    unittest.main()

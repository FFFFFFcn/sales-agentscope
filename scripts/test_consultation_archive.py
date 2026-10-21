"""Archive intake regressions with synthetic dialogue and delivery receipts.

These checks use the real reception/SOP engine with injected analysis. They do
not classify customer messages with a live model or submit an archive/booking.
"""
import asyncio
import copy
import json
import unittest

from intake_sop import FIELDS, REGISTRY
from reception_agent import validate_analysis
from reception_diagnostics import AnalysisValidationError
from reception_test_support import handle
import test_repurchase_sop as support
from test_repurchase_sop import Runner, u


BRANCHES = (
    'internet_hospital_referral',
    'consultation_unknown_diagnosis',
    'consultation_negative_feedback',
)
ARCHIVE_VALUES = {
    'archive_age': '35岁',
    'archive_gender': '女',
    'archive_phone': '13800000000',
    'archive_symptoms': '骨折',
    'archive_allergies': '无过敏',
}
LABELS = {
    'archive_age': '年龄',
    'archive_gender': '性别',
    'archive_phone': '手机号',
    'archive_symptoms': '想调理的症状',
    'archive_allergies': '过敏史',
}


def archive_updates(*, exclude=(), source='current'):
    return [u(field, value, source=source)
            for field, value in ARCHIVE_VALUES.items() if field not in exclude]


class PromptRunner(Runner):
    def __init__(self, updates):
        super().__init__(updates)
        self.prompts = {}

    async def __call__(self, stage, prompt, data, saved):
        self.prompts[stage] = prompt
        return await super().__call__(stage, prompt, data, saved)


class ConsultationArchiveTests(unittest.TestCase):
    call = support.RepurchaseTests.call

    def delivered(self, result):
        return self.call(result, action='delivered')

    def enter(self, sop_id):
        if sop_id == 'internet_hospital_referral':
            updates = [u('diagnosis', '医院说是胃炎'),
                       u('disease_referral', '医院说是胃炎')]
        elif sop_id == 'consultation_unknown_diagnosis':
            updates = [u('diagnosis', '我不知道是什么病', 'unknown'),
                       u('diagnosis_unknown', '我不知道是什么病')]
        else:
            # Unknown original symptoms allow the archive test to supply the
            # customer's current symptom explicitly, without inventing a fact.
            values = ['膝盖', '半年', '症状记不清', '没有确诊', '没用药', '用过恒古']
            updates = [u(field, value, 'unknown' if field == 'symptoms' else 'answered')
                       for field, value in zip(FIELDS, values)]
            updates += [u('used_before', '用过恒古'),
                        u('negative_feedback', '没有改善'),
                        u('used_when', '去年'), u('used_duration', '一个月'),
                        u('feedback_detail', '没有改善，也没有任何不舒服'),
                        u('safety_issue', '没有任何不舒服', 'declined')]
        result = self.call(updates=updates)
        self.assertEqual(result['sop_id'], sop_id)
        return result

    def introduction(self, sop_id):
        offer = self.delivered(self.enter(sop_id))
        intro = self.call(offer, updates=[u('consultation_intent', '帮我预约')])
        self.assertEqual(intro['projection']['stage'], 'send_doctor_intro')
        return intro

    def archive(self, sop_id):
        intro = self.delivered(self.introduction(sop_id))
        ack = (u('consultation_intent', '好的，继续建档')
               if sop_id == 'consultation_negative_feedback'
               else u('referral_intro_ack', '了解了'))
        archive = self.call(intro, updates=[ack])
        self.assertEqual(archive['projection']['stage'], 'collect_archive')
        self.assertEqual(archive['projection']['question_target'], 'archive_complete')
        return self.delivered(archive)

    def assert_next_stage(self, result, sop_id):
        expected = ('archive_ack' if sop_id == 'consultation_negative_feedback'
                    else 'send_booking')
        self.assertEqual(result['projection']['stage'], expected)
        self.assertNotIn('archive_complete', result['projection']['sales_facts'])

    def test_split_details_only_ask_phone_then_advance_without_completion_phrase(self):
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                archive = self.archive(sop_id)
                partial = self.call(archive, updates=archive_updates(exclude=('archive_phone',)))
                projection = partial['projection']
                self.assertEqual(projection['stage'], 'collect_archive')
                self.assertEqual(projection['archive_missing'], ['archive_phone'])
                self.assertEqual(projection['question_target'], 'archive_phone')
                self.assertIn('手机号', projection['response_text'])
                for field in ARCHIVE_VALUES:
                    if field != 'archive_phone':
                        self.assertNotIn(LABELS[field], projection['response_text'])
                # The phone may arrive before the partial reply has a receipt.
                restored = json.loads(json.dumps(partial))
                complete = self.call(restored, updates=[u('archive_phone', ARCHIVE_VALUES['archive_phone'])])
                self.assert_next_stage(complete, sop_id)
                for field, value in ARCHIVE_VALUES.items():
                    self.assertEqual(complete['projection']['sales_facts'][field]['value'], value)

    def test_all_five_details_advance_in_one_message(self):
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                complete = self.call(self.archive(sop_id), updates=archive_updates())
                self.assert_next_stage(complete, sop_id)
                self.assertEqual(complete['projection']['archive_missing'], [])

    def test_interrupted_or_unanswered_details_merge_with_current_phone(self):
        first_text = '35岁 女 骨折 无过敏'
        for sop_id in BRANCHES:
            for history_key in ('interrupted_customer_messages', 'unanswered_customer_messages'):
                with self.subTest(sop_id=sop_id, history_key=history_key):
                    archive = self.archive(sop_id)
                    # Reserve a sequence for the first message whose reply was
                    # interrupted, then receive the phone in the next request.
                    self.seq += 1
                    prior = dict(role='user', seq=self.seq, content=first_text)
                    context = dict(prior_messages=[prior],
                                   new_customer_message=ARCHIVE_VALUES['archive_phone'],
                                   **{history_key: [dict(seq=prior['seq'], content=first_text)]})
                    updates = archive_updates(exclude=('archive_phone',), source='prior:0')
                    updates.append(u('archive_phone', ARCHIVE_VALUES['archive_phone']))
                    complete = self.call(archive, updates=updates, context=context)
                    self.assert_next_stage(complete, sop_id)
                    self.assertEqual(complete['projection']['sales_facts']['archive_age']['source'], 'prior:0')
                    self.assertEqual(complete['projection']['sales_facts']['archive_phone']['source'], 'current')

    def test_every_consultation_analysis_prompt_recovers_unanswered_messages(self):
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                archive = self.archive(sop_id)
                updates = [u('archive_age', '35岁')]
                self.call(archive, updates=updates)
                runner = PromptRunner(updates)
                asyncio.run(handle(copy.deepcopy(self.payload), runner))
                prompt = runner.prompts['analysis']
                self.assertIn('interrupted_customer_messages', prompt)
                self.assertIn('unanswered_customer_messages', prompt)
                self.assertIn('prior_messages', prompt)
                self.assertIn('prior:', prompt)

    def test_current_correction_wins_over_older_recovered_details(self):
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                partial = self.call(self.archive(sop_id), updates=archive_updates(exclude=('archive_phone',)))
                corrected = self.call(partial, updates=[u('archive_age', '36岁')])
                self.assertEqual(corrected['projection']['sales_facts']['archive_age']['value'], '36岁')
                complete = self.call(corrected, updates=[u('archive_age', '35岁', source='prior:0'),
                                                        u('archive_phone', ARCHIVE_VALUES['archive_phone'])],
                                     context=dict(prior_messages=[dict(role='user', content='35岁')],
                                                  new_customer_message=ARCHIVE_VALUES['archive_phone']))
                self.assert_next_stage(complete, sop_id)
                self.assertEqual(complete['projection']['sales_facts']['archive_age']['value'], '36岁')

    def test_newer_interrupted_correction_replaces_older_saved_detail(self):
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                partial = self.call(self.archive(sop_id), updates=archive_updates(exclude=('archive_phone',)))
                self.seq += 1
                prior = dict(role='user', seq=self.seq, content='刚才年龄说错了，我是36岁')
                complete = self.call(partial, updates=[u('archive_age', '36岁', source='prior:0'),
                                                      u('archive_phone', ARCHIVE_VALUES['archive_phone'])],
                                     context=dict(prior_messages=[prior],
                                                  interrupted_customer_messages=[dict(seq=prior['seq'], content=prior['content'])],
                                                  new_customer_message=ARCHIVE_VALUES['archive_phone']))
                self.assert_next_stage(complete, sop_id)
                self.assertEqual(complete['projection']['sales_facts']['archive_age']['value'], '36岁')

    def test_known_symptoms_are_reused_without_asking_again(self):
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                known = self.call(self.archive(sop_id), updates=[u('symptoms', '骨折')])
                self.assertNotIn('想调理的症状', known['projection']['response_text'])
                complete = self.call(known, updates=archive_updates(exclude=('archive_symptoms',)))
                self.assert_next_stage(complete, sop_id)
                self.assertEqual(complete['projection']['slots']['symptoms']['value'], '骨折')
                self.assertNotIn('archive_symptoms', complete['projection']['sales_facts'])

    def test_unknown_and_refused_are_not_reasked_or_counted_as_complete(self):
        for sop_id in BRANCHES:
            for status, value in (('unknown', '过敏史不清楚'), ('refused', '过敏史不方便透露')):
                with self.subTest(sop_id=sop_id, status=status):
                    updates = archive_updates(exclude=('archive_allergies',))
                    updates.append(u('archive_allergies', value, status))
                    partial = self.call(self.archive(sop_id), updates=updates)
                    self.assertEqual(partial['projection']['stage'], 'collect_archive')
                    self.assertNotIn('过敏史', partial['projection']['response_text'])
                    self.assertNotIn('手机号', partial['projection']['response_text'])
                    self.assertEqual(partial['projection']['sales_facts']['archive_allergies']['status'], status)
                    self.assertNotIn('archive_complete', partial['projection']['sales_facts'])

    def test_short_unknown_or_refusal_answers_the_delivered_single_archive_question(self):
        for sop_id in BRANCHES:
            for status, value in (('unknown', '不知道'), ('refused', '不想说')):
                with self.subTest(sop_id=sop_id, status=status):
                    partial = self.call(self.archive(sop_id),
                                        updates=archive_updates(exclude=('archive_allergies',)))
                    self.assertEqual(partial['projection']['archive_missing'], ['archive_allergies'])
                    self.assertEqual(partial['projection']['question_target'], 'archive_allergies')
                    delivered = self.delivered(partial)
                    self.assertEqual(delivered['projection']['asked'][-1], 'archive_allergies')
                    answered = self.call(delivered,
                                         updates=[u('archive_allergies', value, status)])
                    projection = answered['projection']
                    self.assertEqual(projection['sales_facts']['archive_allergies']['status'], status)
                    self.assertEqual(projection['sales_facts']['archive_allergies']['evidence'], value)
                    self.assertEqual(projection['archive_missing'], [])
                    self.assertEqual(projection['stage'], 'collect_archive')
                    self.assertNotIn('过敏史', projection['response_text'])
                    self.assertNotIn('archive_complete', projection['sales_facts'])
                    self.assertFalse(any(error.get('code') == 'generic_response_wrong_target'
                                         for error in answered.get('metadata', {}).get('errors', [])))

    def test_explicit_completion_shortcut_remains_available(self):
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                result = self.call(self.archive(sop_id), updates=[u('archive_complete', '资料都填好了')])
                expected = ('archive_ack' if sop_id == 'consultation_negative_feedback'
                            else 'send_booking')
                self.assertEqual(result['projection']['stage'], expected)
                self.assertEqual(result['projection']['sales_facts']['archive_complete']['status'], 'answered')

    def test_pending_automatic_booking_returns_to_archive_after_detail_correction(self):
        for sop_id in BRANCHES[:2]:
            for status, value in (('unknown', '过敏史不清楚'), ('refused', '过敏史不方便透露')):
                with self.subTest(sop_id=sop_id, status=status):
                    booking = self.call(self.archive(sop_id), updates=archive_updates())
                    self.assert_next_stage(booking, sop_id)
                    # Generated booking text has no delivery receipt yet.
                    corrected = self.call(booking, updates=[u('archive_allergies', value, status)])
                    projection = corrected['projection']
                    self.assertEqual(projection['stage'], 'collect_archive')
                    self.assertEqual(projection['sales_facts']['archive_allergies']['status'], status)
                    self.assertEqual(projection['archive_missing'], [])
                    self.assertIsNone(projection['question_target'])
                    self.assertNotIn('过敏史', projection['response_text'])
                    self.assertNotIn('已经帮您约好了', corrected['reply_text'])
                    confirmed = self.call(corrected, updates=[u('archive_allergies', '确认无过敏')])
                    self.assert_next_stage(confirmed, sop_id)
                    self.assertEqual(confirmed['projection']['sales_facts']['archive_allergies']['status'], 'answered')

    def test_explicit_or_delivered_booking_is_preserved_after_detail_correction(self):
        for sop_id in BRANCHES[:2]:
            for basis in ('explicit_completion', 'delivered_booking'):
                for status, value in (('unknown', '过敏史不清楚'), ('refused', '过敏史不方便透露')):
                    with self.subTest(sop_id=sop_id, basis=basis, status=status):
                        archive = self.archive(sop_id)
                        updates = ([u('archive_complete', '资料都填好了')]
                                   if basis == 'explicit_completion' else archive_updates())
                        booking = self.call(archive, updates=updates)
                        self.assertEqual(booking['projection']['stage'], 'send_booking')
                        if basis == 'delivered_booking':
                            booking = self.delivered(booking)
                            self.assertEqual(booking['projection']['stage'], 'complete')
                        corrected = self.call(booking, updates=[u('archive_allergies', value, status)])
                        expected = 'send_booking' if basis == 'explicit_completion' else 'complete'
                        self.assertEqual(corrected['projection']['stage'], expected)
                        self.assertEqual(corrected['sop_run_id'], booking['sop_run_id'])
                        self.assertEqual(corrected['projection']['sales_facts']['archive_allergies']['status'], status)

    def test_pause_stop_and_handoff_take_priority_over_complete_details(self):
        for sop_id in BRANCHES:
            for control, text in (('pause', '先暂停'), ('stop', '先停止'), ('handoff', '转人工')):
                with self.subTest(sop_id=sop_id, control=control):
                    context_text = text + '，' + '，'.join(ARCHIVE_VALUES.values())
                    blocked = self.call(self.archive(sop_id), updates=archive_updates(),
                                        text=context_text, control=control)
                    self.assertEqual(blocked['projection']['stage'], control)
                    unchanged = self.call(blocked, text='资料收到了吗')
                    self.assertEqual(unchanged['projection']['stage'], control)
                    resumed = self.call(unchanged, text='继续', control='resume')
                    self.assert_next_stage(resumed, sop_id)

    def test_current_consultation_refusal_takes_priority_over_complete_details(self):
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                updates = archive_updates() + [u('consultation_intent', '暂时不约', 'declined')]
                blocked = self.call(self.archive(sop_id), updates=updates)
                expected = 'deferred' if sop_id == 'consultation_negative_feedback' else 'declined'
                self.assertEqual(blocked['projection']['stage'], expected)

    def test_complete_details_do_not_replace_consent_or_doctor_intro_delivery(self):
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                offer = self.delivered(self.enter(sop_id))
                premature = self.call(offer, updates=archive_updates())
                self.assertNotIn(premature['projection']['stage'], ('send_booking', 'archive_ack'))
                intro = self.call(premature, updates=[u('consultation_intent', '帮我预约')])
                self.assertEqual(intro['projection']['stage'], 'send_doctor_intro')
                self.assertEqual(intro['projection']['doctor_intro_status'], 'ready')
                updates = archive_updates() + [u('archive_complete', '资料都发完了')]
                if sop_id != 'consultation_negative_feedback':
                    updates.append(u('referral_intro_ack', '了解了'))
                undelivered = self.call(intro, updates=updates)
                self.assertEqual(undelivered['projection']['stage'], 'send_doctor_intro')

    def test_archive_cannot_be_restored_into_another_customer(self):
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                saved = self.archive(sop_id)
                binding = dict(scope='synthetic', conversation_id='another-customer',
                               request_id='other-archive-request', through_seq=self.seq + 1)
                with self.assertRaisesRegex(ValueError, 'another conversation_id'):
                    self.call(saved, updates=archive_updates(), binding=binding)

    def test_advisor_archive_details_cannot_be_used_as_customer_evidence(self):
        context = dict(prior_messages=[dict(role='assistant', content='35岁 女 骨折 无过敏')],
                       new_customer_message=ARCHIVE_VALUES['archive_phone'])
        raw = dict(updates=archive_updates(exclude=('archive_phone',), source='prior:0'),
                   control='continue', control_evidence=None, optional_question=None)
        for sop_id in BRANCHES:
            with self.subTest(sop_id=sop_id):
                with self.assertRaises(AnalysisValidationError):
                    validate_analysis(raw, context, dict(projection={}), REGISTRY[(sop_id, '1')])


if __name__ == '__main__':
    unittest.main()

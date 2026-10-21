"""Native engine contracts with synthetic identities and delivery receipts only."""
import asyncio
import copy
import json
import unittest
from reception_test_support import advance
from intake_sop import REGISTRY, CONTROL_TEXTS
from agentscope.sop import SOPRunState
from negative_feedback_sop import SOP_ID, DOCTOR_INTRODUCTION, DOCTOR_INTRODUCTION_MESSAGE, DOCTOR_INTRODUCTION_IMAGE, CONSULTATION_ENTRY, eligible, validate_reply


def u(field, value, status='answered', source='current'):
    return dict(field=field, value=value, evidence=value, status=status, source=source)


class NegativeFeedbackTests(unittest.TestCase):
    def call(self, saved=None, updates=(), control='continue', action='advance', **extra):
        self.seq = getattr(self, 'seq', 0) + (action != 'delivered')
        binding = (copy.deepcopy(saved['binding']) if action == 'delivered' else
                   dict(scope='synthetic', conversation_id='negative-c1', request_id=f'n{self.seq}', through_seq=self.seq))
        payload = dict(sop_id=SOP_ID, sop_version='1', saved=copy.deepcopy(saved), action=action,
                       binding=binding, has_customer_message=True,
                       analysis=dict(updates=list(updates), control=control))
        if action == 'delivered':
            payload['delivery_receipt'] = dict(message_id=f'm{self.seq}')
        payload.update(extra)
        return asyncio.run(advance(payload))

    def enter(self, extra=()):
        return self.call(updates=[u('used_before', '用过'), u('negative_feedback', '效果不好')] + list(extra))

    def consent(self, extra=()):
        return self.enter([u('used_when', '1年前'), u('used_duration', '一个月'),
                           u('feedback_detail', '没有改善'), u('consultation_intent', '帮我预约')] + list(extra))

    def test_entry_does_not_require_completed_intake(self):
        p = self.enter()['projection']
        self.assertTrue(eligible(p))
        self.assertEqual(p['stage'], 'check_post_use_discomfort')
        self.assertEqual(p['question_target'], 'safety_issue')
        self.assertFalse(eligible(dict(p, control='pause')))

    def test_past_timing_unknown_does_not_repeat(self):
        r = self.enter([u('consultation_intent', '帮我预约')])
        r = self.call(r, [u('used_when', '记不清', 'unknown')])
        self.assertEqual(r['projection']['question_target'], 'used_duration')
        r = self.call(r, [u('used_duration', '一个月'), u('feedback_detail', '没改善')])
        self.assertEqual(r['projection']['stage'], 'send_doctor_intro')

    def test_discomfort_requires_current_assessment(self):
        r = self.consent([u('feedback_detail', '吃了头晕，也没有好')])
        self.assertEqual(r['projection']['stage'], 'check_current_discomfort')
        r = self.call(r, [u('current_discomfort', '现在还晕')])
        self.assertEqual(r['projection']['stage'], 'professional_assessment')
        r = self.call(r, [u('current_discomfort', '现在不晕了', 'declined')])
        self.assertEqual(r['projection']['stage'], 'send_doctor_intro')

    def test_explicit_no_discomfort_does_not_trigger_safety_question(self):
        for extra in ([u('safety_issue', '没有任何不舒服', 'declined')], []):
            r = self.consent([u('feedback_detail', '完全没有改善，也没有任何不舒服')] + extra)
            self.assertEqual(r['projection']['stage'], 'send_doctor_intro')

    def test_fee_question_does_not_imply_consent(self):
        r = self.enter([u('used_when', '去年'), u('used_duration', '一个月'),
                        u('feedback_detail', '没改善'), u('consultation_fee_inquiry', '问诊需要钱吗')])
        self.assertEqual(r['projection']['stage'], 'check_post_use_discomfort')
        self.assertIn('问诊免费', r['projection']['response_text'])
        self.assertNotIn('consultation_intent', r['projection']['sales_facts'])

    def test_decline_persists_and_only_current_consent_restores(self):
        r = self.consent([u('consultation_intent', '暂时不约', 'declined')])
        self.assertEqual(r['projection']['stage'], 'deferred')
        r = self.call(r, [u('consultation_intent', '帮我预约', source='prior:0')])
        self.assertEqual(r['projection']['stage'], 'deferred')
        r = self.call(r, [u('consultation_intent', '现在帮我预约')])
        self.assertEqual(r['projection']['stage'], 'send_doctor_intro')

    def test_intro_requires_receipt_and_delivery_is_idempotent(self):
        r = self.consent()
        self.assertEqual(r['projection']['response_text'], DOCTOR_INTRODUCTION_MESSAGE)
        self.assertEqual(r['projection']['doctor_intro_text'], DOCTOR_INTRODUCTION_MESSAGE)
        self.assertEqual(r['projection']['doctor_intro_image'], '/doctors/cao-yi-introduction.jpeg')
        self.assertEqual(r['projection']['doctor_intro_image'], DOCTOR_INTRODUCTION_IMAGE)
        self.assertNotIn(DOCTOR_INTRODUCTION, r['projection']['response_text'])
        self.assertEqual(r['projection']['doctor_intro_status'], 'ready')
        pending = self.call(r)
        self.assertEqual(pending['projection']['stage'], 'send_doctor_intro')
        delivered = self.call(pending, action='delivered')
        self.assertEqual(delivered['projection']['doctor_intro_status'], 'sent')
        duplicate = self.call(delivered, action='delivered')
        self.assertEqual(duplicate['projection'], delivered['projection'])
        with self.assertRaises(ValueError):
            self.call(r, action='delivered', delivery_receipt=None)

    def test_intro_remains_exact_short_message_with_fee_inquiry(self):
        r = self.consent([u('consultation_fee_inquiry', '问诊需要钱吗')])
        self.assertEqual(r['projection']['response_text'], DOCTOR_INTRODUCTION_MESSAGE)
        validate_reply(r['projection']['response_text'], r['projection'])

    def test_self_report_ack_then_entry_then_wait(self):
        r = self.consent([u('symptoms', '腰痛')])
        r = self.call(r, action='delivered')
        r = self.call(r)
        self.assertEqual(r['projection']['stage'], 'collect_archive')
        self.assertEqual(r['projection']['archive_missing'], ['archive_age', 'archive_gender', 'archive_phone', 'archive_allergies'])
        self.assertNotIn('想调理的症状', r['projection']['response_text'])
        r = self.call(r, [u('archive_complete', '资料都填好了')])
        self.assertEqual(r['projection']['stage'], 'archive_ack')
        self.assertEqual(r['projection']['archive_completion_status'], 'self_reported')
        self.assertEqual(r['projection']['attachments_status'], 'not_required')
        self.assertEqual(r['projection']['booking_status'], 'not_submitted')
        self.assertEqual(self.call(r)['projection']['stage'], 'archive_ack')
        r = self.call(r, action='delivered')
        r = self.call(r)
        self.assertEqual(r['projection']['stage'], 'send_consultation_entry')
        self.assertIn(CONSULTATION_ENTRY, r['projection']['response_text'])
        validate_reply(r['projection']['response_text'], r['projection'])
        r = self.call(r, action='delivered')
        r = self.call(r)
        self.assertEqual(r['projection']['stage'], 'wait_consultation')
        self.assertNotIn(CONSULTATION_ENTRY, r['projection']['response_text'])

    def test_explicit_entry_request_after_delivered_intro(self):
        r = self.consent()
        r = self.call(r, action='delivered')
        r = self.call(r, [u('consultation_entry_request', '问诊入口给我')])
        self.assertEqual(r['projection']['stage'], 'send_consultation_entry')

    def test_archive_partial_answer_only_lists_missing(self):
        r = self.consent()
        r = self.call(r, action='delivered')
        r = self.call(r)
        self.assertEqual(r['projection']['archive_missing'], ['archive_age', 'archive_gender', 'archive_phone', 'archive_symptoms', 'archive_allergies'])
        self.assertIn('5. 过敏史', r['projection']['response_text'])
        self.assertEqual(len([line for line in r['projection']['response_text'].splitlines() if line[:1].isdigit()]), 5)
        r = self.call(r, [u('archive_age', '40岁'), u('archive_gender', '男')])
        self.assertNotIn('年龄', r['projection']['response_text'])
        self.assertNotIn('性别', r['projection']['response_text'])
        self.assertIn('手机号', r['projection']['response_text'])

    def test_original_current_symptoms_do_not_imply_post_use_discomfort(self):
        r = self.consent([u('current_discomfort', '腰还是跟原来一样痛')])
        self.assertEqual(r['projection']['stage'], 'send_doctor_intro')
        self.assertNotIn('用后不适', r['projection']['response_text'])

    def test_controls_persist_until_resume(self):
        for control in ('pause', 'stop', 'handoff'):
            r = self.consent()
            r = self.call(r, control=control)
            self.assertEqual(r['projection']['stage'], control)
            self.assertEqual(r['projection']['response_text'], CONTROL_TEXTS[control])
            if control == 'handoff':
                self.assertFalse(r['run_state']['steps'][0]['handoff_notice_delivered'])
                r = self.call(r, action='delivered')
                self.assertTrue(r['run_state']['steps'][0]['handoff_notice_delivered'])
                self.assertEqual(r['run_state'], self.call(r, action='delivered')['run_state'])
                r = json.loads(json.dumps(r, ensure_ascii=False))
            r = self.call(r)
            self.assertEqual(r['projection']['stage'], control)
            self.assertEqual(r['projection']['response_text'], CONTROL_TEXTS[control])
            r = self.call(r, control='resume')
            self.assertEqual(r['projection']['stage'], 'send_doctor_intro')

    def test_history_cannot_override_current_bad(self):
        r = self.enter()
        r = self.call(r, [u('negative_feedback', '之前效果好', 'declined', 'prior:0')])
        self.assertEqual(r['projection']['sales_facts']['negative_feedback']['value'], '效果不好')

    def test_actual_question_suppression_and_doctor_validation(self):
        r = self.enter()
        state = SOPRunState.model_validate(r['run_state'])
        REGISTRY[(SOP_ID, '1')].set_actual_question(state, None)
        r['run_state'] = state.model_dump(mode='json')
        delivered = self.call(r, action='delivered')
        self.assertNotIn('used_when', delivered['projection']['asked'])
        p = self.consent()['projection']
        validate_reply(dict(text=p['response_text']), p)
        for text in (DOCTOR_INTRODUCTION_MESSAGE + '\n\n' + DOCTOR_INTRODUCTION, DOCTOR_INTRODUCTION_MESSAGE + '\n![医生](/doctors/cao-yi-introduction.jpeg)', '曹医生是名中医', '已经帮您约好了', '#小程序://入口', '已建档'):
            with self.assertRaises(ValueError):
                validate_reply(dict(text=text), p)

    def test_configured_response_owns_booking_wording_and_consultation_entry(self):
        for stage, text in (('archive_ack', '已建档，已经帮您约好了。'),
                            ('archive_ack', '问诊入口：\n' + CONSULTATION_ENTRY),
                            ('send_consultation_entry', '请按页面提示继续。')):
            with self.subTest(stage=stage, text=text):
                projection = dict(stage=stage, response_text=text)
                validate_reply(text, projection)
                with self.assertRaises(ValueError):
                    validate_reply(text + '其他内容', projection)


if __name__ == '__main__':
    unittest.main()

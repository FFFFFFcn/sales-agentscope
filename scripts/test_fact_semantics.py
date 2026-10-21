"""Structured denial/refusal regressions; native SOP, no provider or customer API."""
import asyncio
import copy
import unittest

from fact_semantics import is_answered_fact, is_explicit_negative_fact, is_refused_fact
from reception_test_support import advance
from negative_feedback_sop import no_post_use_discomfort
import other_medication_sop
import repurchase_opening_sop
from repurchase_sop import RepurchaseState, RepurchaseStep, merge_facts, unfavorable_feedback


def fact(field, value, status='answered'):
    return dict(field=field, value=value, evidence=value, status=status, source='current')


class FactSemanticsTests(unittest.TestCase):
    def call(self, sop_id, updates=(), saved=None, delivered=False):
        self.seq = getattr(self, 'seq', 0) + (not delivered)
        binding = (copy.deepcopy(saved['binding']) if delivered else
                   dict(scope='synthetic-refusal', conversation_id='c1',
                        request_id=f'fact-{self.seq}', through_seq=self.seq))
        command = dict(sop_id=sop_id, sop_version='1', saved=copy.deepcopy(saved),
                       action='delivered' if delivered else 'advance', binding=binding,
                       has_customer_message=True,
                       analysis=dict(updates=list(updates), control='continue'))
        if delivered:
            command['delivery_receipt'] = dict(message_id=f'synthetic-{self.seq}')
        return asyncio.run(advance(command))

    def negative(self, extra=()):
        return self.call('consultation_negative_feedback', [
            fact('used_before', '用过恒古'), fact('negative_feedback', '没效果'), *extra])

    def test_status_helpers_use_structured_meaning(self):
        self.assertTrue(is_refused_fact(fact('safety_issue', '不愿谈', 'refused')))
        self.assertFalse(is_explicit_negative_fact(fact('safety_issue', '不愿谈', 'refused')))
        self.assertTrue(is_explicit_negative_fact(fact('safety_issue', '没有', 'declined')))
        self.assertTrue(is_answered_fact(fact('safety_issue', '出现头晕')))

    def test_unresolved_safety_invites_doctor_instead_of_recommending_courses(self):
        for status, value in (('unknown', '记不清'), ('refused', '不愿意谈这个')):
            with self.subTest(status=status):
                result = self.negative([fact('safety_issue', value, status)])
                self.assertFalse(no_post_use_discomfort(result['projection']['sales_facts']))
                self.assertEqual(result['projection']['stage'], 'invite_consultation')
                self.assertEqual(result['projection']['question_target'], 'consultation_intent')
                self.assertNotIn('推荐您拿2个疗程', result['projection']['response_text'])

    def test_explicit_no_adverse_effects_still_recommends_courses(self):
        result = self.negative([fact('safety_issue', '没有用后不适', 'declined')])
        self.assertEqual(result['projection']['stage'], 'explain_courses')

    def test_refused_current_condition_keeps_assessment_and_consultation(self):
        result = self.negative([fact('feedback_detail', '喝完头晕'),
                                fact('current_discomfort', '现在情况不方便讲', 'refused')])
        self.assertEqual(result['projection']['stage'], 'professional_assessment')
        delivered = self.call(result['sop_id'], saved=result, delivered=True)
        invited = self.call(result['sop_id'], saved=delivered)
        self.assertEqual(invited['projection']['stage'], 'invite_consultation')

    def test_real_consultation_decline_remains_deferred(self):
        result = self.negative([fact('safety_issue', '不知道', 'unknown'),
                                fact('consultation_intent', '先不约', 'declined')])
        self.assertEqual(result['projection']['stage'], 'deferred')

    def test_medication_purpose_refusal_and_unknown_return_product_scope(self):
        for status in ('unknown', 'refused'):
            result = self.call('first_use_other_medication', [
                fact('used_before', '没用过恒古', 'declined'),
                fact('other_medication', '正在用其他药'), fact('medication_name', '药品甲'),
                fact('medication_orthopedic', '暂时不说明用途', status)])
            self.assertEqual(result['projection']['stage'], 'assess_medication')
            self.assertEqual(result['projection']['response_text'], other_medication_sop.SCOPE_TEXT)
            self.assertNotIn('不冲突', result['projection']['response_text'])
            self.assertIsNone(result['projection']['question_target'])

    def test_refusal_does_not_retract_receipt_or_start_time(self):
        binding = dict(request_id='synthetic-1', through_seq=1)
        original_time = fact('usage_start_time', '今天早上开始吃的')
        for field in ('receipt_reported', 'usage_started', 'usage_start_time'):
            with self.subTest(field=field):
                facts = {name: fact(name, value) for name, value in (
                    ('receipt_reported', '收到了'), ('usage_started', '已经开始吃了'))}
                facts['usage_start_time'] = copy.deepcopy(original_time)
                state = RepurchaseState(sales_facts=facts, receipt_reported=True,
                                        after_sales_started=True,
                                        usage_start_time=copy.deepcopy(original_time))
                update = fact(field, '这个先不说了', 'refused')
                merge_facts(state.sales_facts, [update], binding)
                step = RepurchaseStep(dict(binding=binding))
                self.assertTrue(step.after_sales(state, {field: update}))
                self.assertTrue(state.receipt_reported)
                self.assertEqual(state.usage_start_time, original_time)
                self.assertEqual(state.sales_facts[field]['status'], 'answered')
                self.assertEqual(state.stage, 'usage_time_recorded')

    def test_explicit_not_started_still_corrects_start_time(self):
        state = RepurchaseState(receipt_reported=True, after_sales_started=True,
                                usage_start_time=fact('usage_start_time', '今天'))
        update = fact('usage_started', '其实还没有开始', 'declined')
        state.sales_facts['usage_started'] = update
        RepurchaseStep(dict(binding=dict(request_id='synthetic', through_seq=1))).after_sales(
            state, {'usage_started': update})
        self.assertIsNone(state.usage_start_time)
        self.assertEqual(state.stage, 'wait_receipt_feedback')

    def test_feedback_refusal_is_not_unfavorable_feedback(self):
        self.assertFalse(unfavorable_feedback({'positive_feedback':
                         fact('positive_feedback', '不想评价', 'refused')}))

    def test_opening_reuses_refusal_without_turning_it_into_recovery(self):
        result = self.call('repurchase_opening', [
            fact('current_discomfort', '现在情况不方便说', 'refused'),
            fact('usage_feedback', '这个不想评价', 'refused')])
        self.assertEqual(result['projection']['sales_facts']['recovery_status']['status'], 'refused')
        self.assertEqual(result['projection']['stage'], 'opening_complete')
        self.assertEqual(result['projection']['outcome'], 'incomplete')


if __name__ == '__main__':
    unittest.main()

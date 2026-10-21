"""Offline contracts: explicit negative intake facts are answers, not sales refusals."""
import asyncio
import unittest

from reception_agent import Update
from reception_test_support import handle
from test_reception_agent import update
from test_repurchase_sop import Runner


class IntakeNegativeStatusTests(unittest.TestCase):
    def test_explicit_negative_facts_override_extractor_status_without_changing_evidence(self):
        cases = [('medication', '目前没在用药'), ('medication', '没有用药'),
                 ('medication', '目前没吃药'), ('product_history', '以前没用过恒古骨伤愈合剂'),
                 ('product_history', '从未使用过恒古骨伤愈合剂'),
                 ('aggravation', '受凉劳累不会加重'), ('morning_stiffness', '早上不僵硬'),
                 ('old_injury', '没有旧伤'), ('mobility', '走路不受影响'),
                 ('diagnosis', '没有这些病'), ('symptoms', '不疼'), ('medication', '没有')]
        for field, text in cases:
            for status in ('answered', 'unknown', 'declined'):
                with self.subTest(field=field, text=text, status=status):
                    source = update(field, text, status=status, evidence=text + '。')
                    result = Update.model_validate(source).model_dump()
                    self.assertEqual(result, dict(source, status='answered'))

    def test_unknown_refusal_conditional_and_question_are_not_promoted(self):
        for value, status in [('不知道', 'unknown'), ('不清楚', 'unknown'), ('记不清', 'unknown'),
                              ('不愿回答', 'refused'), ('目前不方便说有没有用药', 'refused'),
                              ('不知道有没有用药', 'unknown'), ('可能没用过', 'unknown'),
                              ('如果没用药', 'unknown'), ('没有用药？', 'unknown')]:
            with self.subTest(value=value):
                self.assertEqual(Update.model_validate(update('medication', value, status=status)).status, status)
        self.assertEqual(Update.model_validate(update('product_history', '没有', status='unknown', evidence='没有印象')).status, 'unknown')

    def test_sales_negative_decisions_keep_declined(self):
        for field, value in [('used_before', '以前没用过恒古骨伤愈合剂'),
                             ('other_medication', '目前没在用药'), ('package_acceptance', '不接受'),
                             ('request_link', '不要链接'), ('positive_feedback', '没有效果')]:
            with self.subTest(field=field):
                source = update(field, value, status='declined')
                self.assertEqual(Update.model_validate(source).model_dump(), source)

    def test_ambiguous_short_answers_are_not_promoted_for_unrelated_fields(self):
        cases = [(field, text) for field in ('duration', 'location', 'symptoms', 'diagnosis',
                                            'morning_stiffness', 'old_injury')
                 for text in ('没有', '没', '无', '不会', '不是')]
        cases += [(field, '不是') for field in ('medication', 'product_history', 'aggravation', 'mobility')]
        cases += [('medication', '不会'), ('product_history', '不影响')]
        for field, text in cases:
            with self.subTest(field=field, text=text):
                source = update(field, text, status='unknown')
                self.assertEqual(Update.model_validate(source).model_dump(), source)

    def test_negative_short_answers_only_apply_to_their_declared_fields(self):
        for field, text in [('medication', '没有'), ('product_history', '没'),
                            ('aggravation', '不会'), ('aggravation', '不加重'), ('mobility', '不影响')]:
            with self.subTest(field=field, text=text):
                self.assertEqual(Update.model_validate(update(field, text, status='declined')).status, 'answered')

    def test_complete_intake_with_negative_optional_medication_and_product_history(self):
        saved = None
        fields = [('location', '左膝不舒服'), ('duration', '持续半年了'), ('symptoms', '是酸痛'),
                  ('diagnosis', '医院确诊骨关节炎'), ('aggravation', '受凉劳累不会加重'),
                  ('medication', '目前没在用药'), ('product_history', '以前没用过恒古骨伤愈合剂')]
        for index, (field, value) in enumerate(fields, 1):
            updates = [update(field, value, status='declined' if index >= 5 else 'answered')]
            if field == 'medication':
                updates.append(update('other_medication', value, status='declined'))
            if field == 'product_history':
                updates.append(update('used_before', value, status='declined'))
            payload = dict(action='reply', binding=dict(scope='offline-negative', conversation_id='c1',
                           request_id=f'r{index}', through_seq=index), saved=saved,
                           context=dict(prior_messages=[], new_customer_message=value, business_facts={}, analyses={}),
                           has_customer_message=True, sop_id='first_consultation', sop_version='1')
            result = asyncio.run(handle(payload, Runner(updates)))
            if field != 'product_history':
                result = asyncio.run(handle(dict(payload, action='delivered', saved=result), Runner()))
            saved = result
        self.assertEqual(saved['sop_id'], 'first_consultation_purchase')
        self.assertEqual(saved['previous_sop_run']['projection']['outcome'], 'complete')
        self.assertEqual(saved['previous_sop_run']['projection']['phase'], 'completed')
        self.assertEqual(saved['projection']['stage'], 'introduce_product')
        for field, _ in fields:
            self.assertEqual(saved['projection']['slots'][field]['status'], 'answered')
        self.assertEqual(saved['projection']['sales_facts']['used_before']['status'], 'declined')
        self.assertEqual(saved['projection']['sales_facts']['other_medication']['status'], 'declined')


if __name__ == '__main__':
    unittest.main()

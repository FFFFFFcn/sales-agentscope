from reception_test_support import expected_target
"""Question meaning through real SOPs; injected models and synthetic receipts."""
import copy
import unittest

from reply_guidance import build_reply_guidance
from test_other_medication_sop import OtherMedicationTests
from test_reply_guidance import GuidanceRunner, ReplyGuidanceTests
from test_repurchase_sop import u


class ReplyQuestionSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.harness = ReplyGuidanceTests()

    def finish(self, fixture, prepared):
        result, runner = self.harness.finish_prepared(fixture.payload, prepared)
        data = self.harness.reply_data(runner)
        return result, data

    def test_unpunctuated_medicine_question_keeps_one_goal_and_accepts_the_name(self):
        fixture = OtherMedicationTests()
        prepared = fixture.enter(action='prepare')
        reply, data = self.finish(fixture, prepared)
        self.assertEqual(reply['reply_text'], '您现在是在用什么药呢')
        self.assertEqual(expected_target(reply), 'medication_name')
        self.assertTrue(data['reply_guidance']['body_requests_response'])
        self.assertFalse(data['reply_guidance']['allow_suffix'])
        sent = self.harness.delivered(reply)
        next_reply = self.harness.call(sent, text='三七伤药片', updates=[
            u('medication_name', '三七伤药片'), u('medication_orthopedic', '三七伤药片')])
        self.assertEqual(next_reply['projection']['stage'], 'introduce_orthopedic')
        self.assertEqual(next_reply['projection']['sales_facts']['medication_name']['value'], '三七伤药片')

    def test_template_semantics_are_independent_of_question_marks(self):
        fixture = OtherMedicationTests()
        _, data = self.finish(fixture, fixture.enter(action='prepare'))
        for text in ('您现在是在用什么药呢', '您现在是在用什么药呢？', '您现在是在用什么药呢???'):
            changed = copy.deepcopy(data)
            changed['projection']['response_text'] = text
            guidance = build_reply_guidance(changed)
            self.assertTrue(guidance['body_requests_response'])
            self.assertFalse(guidance['allow_suffix'])
            self.assertEqual(guidance['body_question_target'], 'medication_name')

    def test_quote_without_a_question_can_only_append_its_own_target(self):
        data = dict(sop_id='repurchase_moderate_feedback', sop_version='1',
                    new_customer_message='想了解这个套餐',
                    projection=dict(stage='quote_package', question_target='quote_confirmation',
                                    control='continue', package=dict(id='bottles_12'),
                                    response_text='2个疗程共12瓶，套餐价852元。'))
        for body in ('2个疗程共12瓶，套餐价852元。', '2个疗程共12瓶，套餐价852元。\n商品标签？'):
            data['projection']['response_text'] = body
            guidance = build_reply_guidance(data)
            self.assertFalse(guidance['body_requests_response'])
            self.assertTrue(guidance['allow_suffix'])
            self.assertEqual(guidance['allowed_followups'], ['您确认选择这个套餐吗？'])

    def test_unpunctuated_free_topic_reply_keeps_its_delivered_scope(self):
        source = self.harness.call(text='最近工作很忙', mode='natural', runner=GuidanceRunner(
            mode='natural', text='最近事情确实多，您这周主要在忙什么', asked_target=None))
        self.assertNotIn('reply_guidance', source)
        sent = self.harness.delivered(source)
        self.assertIn('delivery_receipt', sent['reply_guidance'])
        reply = self.harness.call(sent, text='好', mode='natural')
        self.assertEqual(reply['analysis']['turn_mode'], 'natural')
        self.assertEqual(reply['analysis']['updates'], [])
        self.assertIsNone(expected_target(reply))


if __name__ == '__main__':
    unittest.main()

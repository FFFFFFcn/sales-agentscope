"""Synthetic original-message contracts for the existing repeat-purchase follow-up."""
import asyncio
import copy
import unittest
from reception_agent import validate_transition
from reception_test_support import handle
from intake_sop import FIELDS, OPTIONAL
from repurchase_sop import SOP_ID, ENTRY, CATALOG_FACTS
from human_response_templates import render_human_response
import test_repurchase_sop as helpers

u = helpers.u


class RepurchaseFollowupTests(unittest.TestCase):
    call = helpers.RepurchaseTests.call

    def enter(self, extra=(), current_symptoms=True):
        values = ['腰部', '半年', '现在腰痛' if current_symptoms else '症状记不清',
                  '没有确诊', '没用其他药', '以前用过本品']
        updates = [u(f, v, 'unknown' if f == 'symptoms' and not current_symptoms else 'answered')
                   for f, v in zip(FIELDS, values)]
        updates += [u(f, f'{f}没有') for f in OPTIONAL]
        updates += [u('used_before', '以前用过本品')]
        return self.call(updates=updates + list(extra))

    def delivered_reply(self, result, updates=(), **kwargs):
        result = self.call(result, action='delivered')
        return self.call(result, updates=updates, **kwargs)

    def assert_stage(self, result, stage, target=None):
        self.assertEqual(result['projection']['stage'], stage)
        if target is not None:
            self.assertEqual(result['projection']['question_target'], target)
        self.assertLessEqual(result['reply_text'].count('？') + result['reply_text'].count('?'), 1)
        if stage in ('send_entry', 'send_general_entry'):
            self.assertIn(ENTRY, result['reply_text'])
        else:
            self.assertNotIn(ENTRY, result['reply_text'])

    def test_used_before_enters_existing_sop_without_positive_or_intent(self):
        result = self.enter()
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assert_stage(result, 'collect_courses', 'used_courses')
        self.assertEqual(result['previous_sop_run']['sop_id'], 'first_consultation')
        self.assertEqual(result['previous_sop_run']['run_state']['phase'], 'completed')
        self.assertNotIn('positive_feedback', result['projection']['sales_facts'])
        self.assertNotIn('repurchase_intent', result['projection']['sales_facts'])

    def test_example_keeps_purchase_quantity_distinct_from_actual_duration(self):
        result = self.enter(current_symptoms=False)
        result = self.delivered_reply(result, [u('used_courses', '上次买了1个疗程')])
        self.assert_stage(result, 'collect_duration', 'used_duration')
        self.assertNotIn('used_duration', result['projection']['sales_facts'])
        result = self.delivered_reply(result, [u('used_duration', '服用了12天')])
        self.assert_stage(result, 'collect_current_condition', 'current_discomfort')
        result = self.delivered_reply(result, [u('current_discomfort', '我现在还是腰痛不舒服')])
        self.assert_stage(result, 'collect_feedback', 'positive_feedback')
        self.assertNotIn('negative_feedback', result['projection']['sales_facts'])
        result = self.delivered_reply(result, [u('positive_feedback', '效果说不清', 'unknown')])
        self.assert_stage(result, 'offer_package')
        self.assertIn('852元', ''.join(result['reply_text'].split()))
        self.assertIn(render_human_response('two_course_recommendation',
                                           package=result['projection']['package'], catalog=CATALOG_FACTS),
                      result['reply_text'])
        self.assertIsNone(result['projection']['quoted_package'])
        self.assertIsNone(result['projection']['accepted_package'])
        self.assertIn('12 瓶', result['reply_text'])
        self.assertIn('24 天', result['reply_text'])
        result = self.delivered_reply(result, [u('package_acceptance', '那继续吃看看')])
        self.assert_stage(result, 'send_entry')
        self.assertIsNone(result['projection']['link_package'])
        self.assertIn(ENTRY, result['reply_text'])

    def test_inherited_current_symptoms_are_reused(self):
        result = self.enter([u('used_courses', '买过一个疗程'), u('used_duration', '用了12天')])
        self.assert_stage(result, 'collect_feedback', 'positive_feedback')
        self.assertEqual(result['projection']['slots']['symptoms']['value'], '现在腰痛')
        self.assertNotIn('current_discomfort', result['projection']['sales_facts'])

    def test_explicit_unknown_or_refusal_advances_once_after_delivery(self):
        result = self.enter(current_symptoms=False)
        result = self.delivered_reply(result, [u('used_courses', '买了多少记不清', 'unknown')])
        self.assert_stage(result, 'collect_duration')
        result = self.delivered_reply(result, [u('used_duration', '不想说用了多久', 'declined')])
        self.assert_stage(result, 'collect_current_condition')
        result = self.delivered_reply(result, [u('current_discomfort', '目前情况不想说', 'declined')])
        self.assert_stage(result, 'collect_feedback', 'positive_feedback')
        result = self.delivered_reply(result, [u('positive_feedback', '效果不想说', 'unknown')])
        self.assert_stage(result, 'offer_package')
        result = self.call(result, text='谢谢')
        self.assert_stage(result, 'offer_package')

    def test_silence_does_not_complete_unanswered_question(self):
        result = self.enter()
        result = self.delivered_reply(result, text='嗯')
        self.assert_stage(result, 'collect_courses', 'used_courses')

    def test_legacy_positive_and_intent_skip_new_followup(self):
        result = self.enter([u('positive_feedback', '效果好'), u('repurchase_intent', '想复购'),
                             u('used_courses', '用过1个疗程')])
        self.assert_stage(result, 'offer_package')
        self.assertNotIn('used_duration', result['projection']['sales_facts'])

    def test_explicit_package_and_link_preserve_existing_paths(self):
        result = self.enter([u('package_choice', '买2个疗程')])
        self.assert_stage(result, 'send_entry')
        result = self.enter([u('request_link', '发链接')])
        self.assertEqual(result['projection']['stage'], 'send_general_entry')
        self.assertIn(ENTRY, result['reply_text'])
        self.assertIsNone(result['projection']['accepted_package'])
        self.assertIsNone(result['projection']['link_package'])
        for unchosen in ('3个疗程', '18瓶', '1278元'):
            self.assertNotIn(unchosen, result['reply_text'])
        result = self.call(result, action='delivered')
        self.assertTrue(result['projection']['general_entry_delivered'])
        self.assertIsNone(result['projection']['link_package'])
        result = self.call(result, updates=[u('package_choice', '买3瓶'), u('request_link', '发链接')])
        self.assertEqual(result['projection']['stage'], 'send_entry')
        self.assertIn(ENTRY, result['reply_text'])

    def test_explicit_negative_during_followup_starts_distinct_negative_run(self):
        result = self.enter()
        old_run = result['sop_run_id']
        result = self.delivered_reply(result, [u('negative_feedback', '吃了没有改善')])
        self.assertEqual(result['sop_id'], 'consultation_negative_feedback')
        self.assertNotEqual(result['sop_run_id'], old_run)
        self.assertEqual(result['previous_sop_run']['sop_id'], SOP_ID)
        self.assertEqual(result['previous_sop_run']['sop_run_id'], old_run)
        self.assertEqual(result['previous_sop_run']['previous_sop_run']['sop_id'], 'first_consultation')
        self.assertNotIn(ENTRY, result['reply_text'])
        self.assertNotIn('852', result['reply_text'])

    def test_negative_entry_cannot_use_ordinary_sales(self):
        for update in (u('positive_feedback', '效果不好', 'declined'),
                       u('negative_feedback', '没有改善')):
            with self.subTest(field=update['field']):
                result = self.enter([update])
                self.assertNotEqual(result['projection'].get('stage'), 'offer_package')
                self.assertNotIn(ENTRY, result['reply_text'])
                self.assertNotIn('852', result['reply_text'])

    def test_safety_stops_promotion_even_with_selected_package(self):
        result = self.enter()
        result = self.call(result, updates=[u('safety_issue', '用了后症状加重'),
                                            u('package_choice', '买2个疗程'),
                                            u('request_link', '发链接')])
        self.assert_stage(result, 'safety')
        self.assertNotIn('852', result['reply_text'])


    def test_explicit_feedback_refusal_is_not_negative_efficacy(self):
        result = self.enter([u('used_courses', '买过1个疗程'), u('used_duration', '用了12天')])
        self.assert_stage(result, 'collect_feedback', 'positive_feedback')
        result = self.delivered_reply(result, [u('positive_feedback', '效果不想说', 'refused')])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assert_stage(result, 'offer_package')
        self.assertNotIn('negative_feedback', result['projection']['sales_facts'])

    def test_explicit_no_effect_blocks_package_and_link_requests(self):
        result = self.enter()
        result = self.call(result, updates=[u('positive_feedback', '没有效果', 'declined'),
                                           u('package_choice', '买2个疗程'),
                                           u('request_link', '发链接')])
        self.assertNotIn(result['projection']['stage'], ('offer_package', 'quote_package', 'send_entry'))
        self.assertNotIn(ENTRY, result['reply_text'])
        self.assertNotIn('852', result['reply_text'])

    def test_safety_precedes_negative_feedback_handoff(self):
        result = self.enter()
        result = self.call(result, updates=[u('safety_issue', '用后症状加重'),
                                           u('negative_feedback', '吃了没有改善'),
                                           u('package_choice', '买2个疗程'),
                                           u('request_link', '发链接')])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assert_stage(result, 'safety')
        self.assertNotIn('852', result['reply_text'])

    def test_negative_transition_prepare_join_delivery_preserves_run_chain(self):
        source = self.enter()
        source = self.call(source, action='delivered')
        source_id = source['sop_run_id']
        intake_id = source['previous_sop_run']['sop_run_id']
        prepared = self.call(source, action='prepare', updates=[u('negative_feedback', '吃了没有改善')])
        payload = copy.deepcopy(self.payload)
        self.assertEqual(prepared['sop_id'], 'consultation_negative_feedback')
        self.assertEqual(prepared['previous_sop_run']['sop_run_id'], source_id)
        self.assertEqual(prepared['previous_sop_run']['previous_sop_run']['sop_run_id'], intake_id)
        self.assertTrue(validate_transition(payload, prepared))
        tampered = copy.deepcopy(prepared)
        tampered['previous_sop_run']['projection']['stage'] = 'offer_package'
        with self.assertRaises(ValueError):
            validate_transition(payload, tampered)
        payload.update(action='reply_prepared', prepared=prepared)
        runner = helpers.Runner()
        result = asyncio.run(handle(payload, runner))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
        self.assertEqual(result['transition'], prepared['transition'])
        self.assertEqual(result['previous_sop_run'], prepared['previous_sop_run'])
        delivered = self.call(result, action='delivered')
        self.assertEqual(delivered['sop_run_id'], prepared['sop_run_id'])
        self.assertEqual(delivered['transition'], prepared['transition'])
        self.assertEqual(delivered['previous_sop_run'], prepared['previous_sop_run'])


if __name__ == '__main__':
    unittest.main()

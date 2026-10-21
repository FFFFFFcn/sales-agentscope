"""Sales hooks with explicit scripts and synthetic, receipt-bound conversations.

The reply runner is injected. These tests do not call a model or customer store.
"""
import copy
import unittest

from intake_sop import CONTROL_TEXTS
from reply_guidance import (build_reply_guidance, contract_reply_text,
                            fixed_reply_body)


class SalesHookGuidanceTests(unittest.TestCase):
    def data(self, *, stage='price_answer', target=None, scene='two_course_price',
             body='2个疗程是12瓶，可以服用24天，套餐价852元。',
             requests_response=False, allow_hook=True, control='continue', **extra):
        data = dict(
            sop_id='first_consultation_purchase', sop_version='1',
            new_customer_message='2个疗程多少钱', prior_messages=[],
            projection=dict(stage=stage, question_target=target, control=control,
                            response_text='旧节点正文。'),
            specified_reply=dict(scene_id=scene, body=body,
                                 body_requests_response=requests_response,
                                 allow_hook=allow_hook))
        data.update(extra)
        return data

    def test_specified_body_precedes_old_script_and_general_answer_prompts(self):
        for stage, mode in (('price_answer', 'sop'), ('answer_package_duration', 'sop'),
                            ('price_objection', 'sop'), ('price_answer', 'natural')):
            with self.subTest(stage=stage, mode=mode):
                data = self.data(stage=stage, conversation_mode=mode)
                before = copy.deepcopy(data)
                guidance = build_reply_guidance(data)
                self.assertEqual(fixed_reply_body(data), data['specified_reply']['body'])
                self.assertEqual(guidance['fixed_body'], data['specified_reply']['body'])
                self.assertEqual(data, before)

    def test_null_business_target_still_allows_a_contextual_hook_after_full_body(self):
        data = self.data()
        guidance = build_reply_guidance(data)
        self.assertEqual(guidance['mode'], 'respond')
        self.assertIsNone(guidance['question_target'])
        self.assertTrue(guidance['hook_required'])
        self.assertTrue(guidance['allow_suffix'])
        self.assertTrue(guidance['contextual_hook'])
        body = guidance['fixed_body']
        candidate = guidance['allowed_followups'][0]
        self.assertEqual(contract_reply_text(body + '\n\n' + candidate, data), body)
        contextual = '您刚才提到想先看操作步骤，需要我接着说预约开方这一步吗？'
        self.assertNotIn(contextual, guidance['allowed_followups'])
        self.assertEqual(contract_reply_text(body + '\n\n' + contextual, data), body)
        rewritten = body.replace('852', '1') + '\n\n' + candidate
        self.assertEqual(contract_reply_text(rewritten, data), rewritten)

    def test_declared_question_or_instruction_is_already_the_next_step(self):
        for body in ('您现在在用什么药呢？', '您现在在用什么药呢',
                     '请按页面提示填写信息并提交订单'):
            with self.subTest(body=body):
                data = self.data(body=body, requests_response=True)
                guidance = build_reply_guidance(data)
                self.assertEqual(guidance['fixed_body'], body)
                self.assertTrue(guidance['body_requests_response'])
                self.assertFalse(guidance['hook_required'])
                self.assertFalse(guidance['allow_suffix'])
                self.assertEqual(guidance['allowed_followups'], [])
                self.assertEqual(contract_reply_text(body, data), body)

    def test_pending_target_precedes_generic_sales_topics(self):
        data = self.data(target='medication_name', scene='other_medication',
                         body='您刚才说还在吃其他药。')
        guidance = build_reply_guidance(data)
        self.assertEqual(guidance['mode'], 'sop_target')
        self.assertEqual(guidance['question_target'], 'medication_name')
        self.assertEqual(guidance['allowed_followups'], ['您现在用的药具体叫什么名字呢？'])
        self.assertTrue(guidance['allow_suffix'])
        data['specified_reply'].update(body='您现在用的药具体叫什么名字呢？',
                                       body_requests_response=True)
        guidance = build_reply_guidance(data)
        self.assertEqual(guidance['body_question_target'], 'medication_name')
        self.assertFalse(guidance['allow_suffix'])

    def test_candidate_topics_follow_the_answer_and_skip_known_or_recent_questions(self):
        price = build_reply_guidance(self.data())['allowed_followups']
        gift_data = self.data(stage='answer_gift_introduction', scene='gift_intro',
                              body='这盒赠品是外用贴膏。')
        gift = build_reply_guidance(gift_data)['allowed_followups']
        self.assertNotEqual(price, gift)
        self.assertIn('主药', gift[0])
        data = self.data()
        data['projection']['usage_guide_status'] = 'sent'
        guidance = build_reply_guidance(data)
        self.assertTrue(guidance['allowed_followups'])
        self.assertTrue(all('服用安排' not in question for question in guidance['allowed_followups']))
        remaining = guidance['allowed_followups'][0]
        data['prior_messages'] = [dict(role='assistant', content='说明正文。\n\n' + remaining)]
        guidance = build_reply_guidance(data)
        self.assertNotIn(remaining, guidance['allowed_followups'])
        self.assertTrue(guidance['hook_required'])
        self.assertTrue(guidance['allow_suffix'])
        legacy_intro = self.data(stage='product_intro')
        legacy_intro.pop('specified_reply')
        guidance = build_reply_guidance(legacy_intro)
        self.assertTrue(guidance['allowed_followups'])
        self.assertTrue(all('服用安排' not in question for question in guidance['allowed_followups']))

    def test_editable_price_and_owner_answers_keep_their_distinct_body_boundaries(self):
        for stage in ('price_answer', 'answer_gift_introduction', 'answer_efficacy_time',
                      'answer_small_course_efficacy'):
            with self.subTest(stage=stage):
                data = self.data(stage=stage)
                data.pop('specified_reply')
                guidance = build_reply_guidance(data)
                if stage == 'price_answer':
                    self.assertIsNone(guidance['fixed_body'])
                    self.assertEqual(guidance['expression_mode'], 'natural')
                else:
                    self.assertEqual(guidance['fixed_body'], '旧节点正文。')
                self.assertTrue(guidance['hook_required'])
                self.assertEqual(guidance['allow_suffix'], stage != 'price_answer')

    def test_generated_answer_can_use_contextual_hooks_without_a_fixed_body(self):
        data = self.data(stage='price_objection')
        data.pop('specified_reply')
        guidance = build_reply_guidance(data)
        self.assertIsNone(guidance['fixed_body'])
        self.assertTrue(guidance['hook_required'])
        self.assertFalse(guidance['allow_suffix'])
        self.assertTrue(guidance['allowed_followups'])

    def test_existing_control_and_refund_or_operation_turns_do_not_add_sales_hooks(self):
        for control in ('pause', 'stop', 'handoff'):
            with self.subTest(control=control):
                guidance = build_reply_guidance(self.data(control=control))
                self.assertEqual(guidance['mode'], 'closed')
                self.assertEqual(guidance['fixed_body'], CONTROL_TEXTS[control])
                self.assertFalse(guidance['hook_required'])
                self.assertFalse(guidance['allow_suffix'])
        for stage in ('safety', 'feedback_unresolved', 'negative_feedback', 'deferred',
                      'close_price_objection', 'send_entry', 'wait_order', 'shipping_info',
                      'send_usage_guide'):
            with self.subTest(stage=stage):
                guidance = build_reply_guidance(self.data(stage=stage))
                self.assertFalse(guidance['hook_required'])
                self.assertFalse(guidance['allow_suffix'])
        guidance = build_reply_guidance(self.data(sop_id='refund_after_sales'))
        self.assertFalse(guidance['hook_required'])
        self.assertFalse(guidance['allow_suffix'])

    def test_template_can_explicitly_keep_the_reply_without_an_extra_hook(self):
        guidance = build_reply_guidance(self.data(allow_hook=False))
        self.assertFalse(guidance['hook_required'])
        self.assertFalse(guidance['allow_suffix'])


class SalesHookAcknowledgementTests(unittest.TestCase):
    def test_yes_to_the_sent_price_concern_question_keeps_the_explicit_price_objection(self):
        import test_consultation_purchase_sop as purchase_fixtures
        import test_reply_guidance as guidance_fixtures
        from test_repurchase_sop import u
        from human_response_templates import render_human_response

        fixture = purchase_fixtures.ConsultationPurchaseTests()
        source = fixture.enter('package_choice')
        harness = guidance_fixtures.ReplyGuidanceTests()
        question = harness.call(source, text='价格我还在考虑',
                                updates=[u('price_consideration', '价格我还在考虑')])
        self.assertEqual(question['human_response']['scene_id'], 'clarify_price_concern')
        self.assertEqual(question['reply_text'], render_human_response('clarify_price_concern'))
        sent = harness.delivered(question)
        before = copy.deepcopy(sent['projection'])
        reply = harness.call(sent, text='是', updates=[u('price_objection', '是')])
        self.assertEqual(reply['analysis']['turn_mode'], 'sop')
        self.assertIn(u('price_objection', '是'), reply['analysis']['updates'])
        self.assertEqual(reply['projection']['stage'], 'price_objection')
        for field in ('purchase_package', 'accepted_package', 'quoted_package', 'link_package'):
            self.assertEqual(reply['projection'].get(field), before.get(field), field)

    def test_good_after_delivered_price_hook_does_not_confirm_a_purchase(self):
        import test_consultation_purchase_sop as purchase_fixtures
        import test_reply_guidance as guidance_fixtures
        from test_repurchase_sop import u
        from reception_agent import ENTRY

        fixture = purchase_fixtures.ConsultationPurchaseTests()
        quoted = fixture.delivered(fixture.enter('package_choice'))
        harness = guidance_fixtures.ReplyGuidanceTests()
        runner = guidance_fixtures.GuidanceRunner(updates=[u('price_inquiry', '2个疗程多少钱')])
        answer = harness.call(quoted, text='2个疗程多少钱', runner=runner)
        reply_data = harness.reply_data(runner)
        guidance = reply_data['reply_guidance']
        self.assertTrue(guidance['hook_required'])
        self.assertTrue(answer['reply_text'].startswith(guidance['fixed_body'] + '\n\n'))
        sent = harness.delivered(answer)
        self.assertEqual(sent['reply_guidance']['mode'], 'topic_followup')
        self.assertIsNone(sent['reply_guidance']['asked_target'])
        before = copy.deepcopy(sent['projection'])

        over_eager = guidance_fixtures.GuidanceRunner(
            updates=[u('quote_confirmation', '好')], mode='sop', validate_schema=False)
        acknowledged = harness.call(sent, text='好', runner=over_eager)
        self.assertEqual(acknowledged['analysis']['updates'], [])
        self.assertEqual(acknowledged['conversation_state']['mode'], 'natural')
        self.assertNotIn(ENTRY, acknowledged['reply_text'])
        for field in ('purchase_package', 'accepted_package', 'quoted_package', 'link_package'):
            self.assertEqual(acknowledged['projection'].get(field), before.get(field), field)


if __name__ == '__main__':
    unittest.main()

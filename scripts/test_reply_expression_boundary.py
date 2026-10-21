"""Offline expression contracts: advice is editable, owner text is immutable."""
import asyncio
import copy
import json
import unittest
from unittest.mock import patch

import reception_agent as reception
import reply_review
from human_response_templates import render_human_response
from intake_sop import CONTROL_TEXTS
from negative_feedback_sop import DOCTOR_INTRODUCTION_MESSAGE
from other_medication_sop import ASK_TEXT, ORTHOPEDIC_TEXT, SCOPE_TEXT
from repurchase_sop import CATALOG, ENTRY, GUIDE, GIFT_INTRODUCTION, USAGE_GUIDE_TEXT
from refund_sop import SCRIPTS
from reply_guidance import (EXPRESSION_BOUNDARY_PROMPT, build_reply_guidance,
                            fixed_reply_body)
import test_negative_transition as negative_fixtures
from test_plaintext_reception import PublicRunner


def reply_data(sop, stage, *, target=None, body='这是普通节点的参考表达。', **projection):
    return dict(sop_id=sop, sop_version='1', catalog={}, analyses={},
                new_customer_message='请结合我刚才说的情况回复。', prior_messages=[],
                projection=dict(phase='awaiting', stage=stage, control='continue',
                                response_text=body, question_target=target, **projection))


class ReplyExpressionBoundaryTests(unittest.TestCase):
    def test_ordinary_nodes_are_not_locked_by_their_sop(self):
        cases = (
            ('consultation_negative_feedback', 'check_post_use_discomfort', 'safety_issue'),
            ('consultation_negative_feedback', 'inactive', None),
            ('repurchase_moderate_feedback', 'collect_duration', 'used_duration'),
            ('first_use_other_medication', 'clarify_use', 'medication_orthopedic'),
            ('first_consultation_purchase', 'answer_package_quantity', 'price_inquiry'),
            ('internet_hospital_referral', 'offer_referral', 'consultation_intent'),
            ('consultation_unknown_diagnosis', 'collect_archive', 'archive_complete'),
            ('preventive_care_consultation', 'explain_product', 'product_ack'),
            ('repurchase_positive_feedback', 'price_answer', None),
            ('repurchase_positive_feedback', 'send_general_entry', None),
            ('refund_after_sales', 'clarify_refund_received', 'refund_received'),
            ('refund_after_sales', 'withdrawn', None),
        )
        for sop, stage, target in cases:
            with self.subTest(sop=sop, stage=stage):
                data = reply_data(sop, stage, target=target)
                before = copy.deepcopy(data)
                guidance = build_reply_guidance(data)
                self.assertIsNone(guidance['fixed_body'])
                self.assertEqual(guidance['expression_mode'], 'natural')
                self.assertEqual(guidance['question_target'], target)
                self.assertEqual(data, before)

    def test_inactive_can_answer_a_concern_without_a_sales_hook(self):
        data = reply_data('consultation_negative_feedback', 'inactive',
                          body='好的，已了解您的情况。')
        guidance = build_reply_guidance(data)
        self.assertIsNone(guidance['fixed_body'])
        self.assertFalse(guidance['hook_required'])
        self.assertFalse(guidance['allow_suffix'])
        self.assertIn('回应本轮问题或顾虑', guidance['focus'])
        self.assertIn('必要澄清', guidance['focus'])

    def test_owner_text_and_control_keep_their_sources(self):
        cases = (
            reply_data('refund_after_sales', 'scene_1_v1', body=SCRIPTS['scene_1_v1']),
            reply_data('repurchase_positive_feedback', 'answer_gift_introduction',
                       body=GIFT_INTRODUCTION),
            reply_data('first_consultation_purchase', 'send_usage_guide',
                       body=GUIDE['intro'] + '\n\n' + USAGE_GUIDE_TEXT),
            reply_data('consultation_negative_feedback', 'send_doctor_intro',
                       body=DOCTOR_INTRODUCTION_MESSAGE),
            reply_data('internet_hospital_referral', 'send_booking', body='指定建档预约正文\n' + ENTRY),
            reply_data('repurchase_opening', 'collect_recovery', target='recovery_status',
                       body='您现在恢复得怎么样？'),
            reply_data('first_use_other_medication', 'introduce_orthopedic',
                       body=ORTHOPEDIC_TEXT + '\n\n' + SCOPE_TEXT),
        )
        for data in cases:
            with self.subTest(sop=data['sop_id'], stage=data['projection']['stage']):
                guidance = build_reply_guidance(data)
                self.assertEqual(guidance['fixed_body'], data['projection']['response_text'])
                self.assertEqual(guidance['expression_mode'], 'verbatim')
                self.assertTrue(guidance['verbatim_source'].startswith('owner_'))
        for control in ('pause', 'stop', 'handoff'):
            data = reply_data('first_consultation', control)
            data['projection']['control'] = control
            guidance = build_reply_guidance(data)
            self.assertEqual(guidance['fixed_body'], CONTROL_TEXTS[control])
            self.assertEqual(guidance['mode'], 'closed')
            self.assertFalse(guidance['allow_suffix'])

    def test_only_the_original_medication_question_is_verbatim(self):
        original = reply_data('first_use_other_medication', 'ask_medication',
                              target='medication_name', body=ASK_TEXT)
        derived = reply_data('first_use_other_medication', 'ask_medication',
                             target='medication_name', body='您贴的膏药具体叫什么名字呢？')
        self.assertEqual(fixed_reply_body(original), ASK_TEXT)
        self.assertIsNone(fixed_reply_body(derived))

    def test_moderate_feedback_example_does_not_lock_other_packages(self):
        for bottles, expected_fixed in ((12, True), (6, False)):
            data = reply_data('repurchase_moderate_feedback', 'quote_package',
                              package=next(p for p in CATALOG if p['bottles'] == bottles))
            self.assertEqual(fixed_reply_body(data) is not None, expected_fixed)

    def test_explicit_owner_response_is_preserved_even_on_an_editable_node(self):
        data = reply_data('consultation_negative_feedback', 'product_intro')
        data['specified_reply'] = dict(body=render_human_response('product_intro'),
                                       body_requests_response=True, allow_hook=False)
        guidance = build_reply_guidance(data)
        self.assertEqual(guidance['fixed_body'], data['specified_reply']['body'])
        self.assertEqual(guidance['verbatim_source'], 'owner_human_response')
        self.assertFalse(guidance['allow_suffix'])

    def test_prepared_reply_receives_advice_without_changing_its_facts_or_target(self):
        fixture = negative_fixtures.NegativeTransitionTests()
        prepared = fixture.call(updates=fixture.completed_updates() + fixture.negative_updates(),
                                action='prepare')
        payload = copy.deepcopy(fixture.payload)
        advice = '先回应此前没改善的顾虑，只确认上次用后是否有不适，不重复已知的腰痛情况。'
        payload['context']['analyses'] = {
            'concern': {'ai_action_suggestion': {'text': advice}},
            'emotion': {'response_guidance': '承接失望，不反驳客户体验。'},
        }
        before = copy.deepcopy(prepared)
        text = '之前用了没有改善，您的顾虑我理解。上次用后有没有出现其他不适？'
        runner = PublicRunner(text)
        result = asyncio.run(reception.handle(dict(payload, action='reply_prepared', prepared=prepared), runner))
        self.assertEqual([row[0] for row in runner.calls], ['reply'])
        _, prompt, data, _ = runner.calls[0]
        self.assertIn(EXPRESSION_BOUNDARY_PROMPT, prompt)
        self.assertEqual(data['analyses']['concern']['ai_action_suggestion']['text'], advice)
        self.assertIsNone(data['reply_guidance']['fixed_body'])
        self.assertEqual(data['reply_guidance']['question_target'], 'safety_issue')
        self.assertEqual(result['reply_text'], text)
        self.assertEqual(result['run_state'], before['run_state'])
        self.assertEqual(result['projection'], before['projection'])
        self.assertEqual(result['binding'], before['binding'])
        self.assertEqual(prepared, before)

    def test_native_runner_returns_protected_original_without_a_provider_call(self):
        data = reply_data('first_consultation_purchase', 'send_usage_guide',
                          body=GUIDE['intro'] + '\n\n' + USAGE_GUIDE_TEXT)
        data['reply_guidance'] = build_reply_guidance(data)
        with patch.object(reception, 'DeepSeekChatModel', side_effect=AssertionError('No model for fixed text')), \
                patch.object(reception, 'api_key', side_effect=AssertionError('No credential for fixed text')):
            result, _ = asyncio.run(reception.native_runner('reply', '纯文本', data, None))
        self.assertEqual(result.public_text, data['projection']['response_text'])

    def test_optional_review_can_improve_an_editable_reply(self):
        data = reply_data('consultation_negative_feedback', 'check_post_use_discomfort', target='safety_issue')
        data['reply_guidance'] = build_reply_guidance(data)
        calls = []
        async def reviewer(prompt, review_input):
            calls.append(review_input)
            return json.dumps(dict(decision='rewrite', reason='承接顾虑并保留问题目标',
                                   text='上次没有改善，您会担心再用的效果。服用后有没有其他不适？'), ensure_ascii=False)
        with patch.object(reply_review, 'load_settings', return_value=reply_review.Settings(True, 'test')):
            result = asyncio.run(reply_review.finalize_reply(
                '好的，已了解您的情况。', data, None, binding={'request_id': 'synthetic'},
                api_key=lambda: None, reviewer=reviewer))
        self.assertEqual(result.metadata['status'], 'rewritten')
        self.assertIsNone(calls[0]['protected_prefix'])
        self.assertIn('有没有其他不适', result.text)
        self.assertEqual(data['projection']['question_target'], 'safety_issue')


if __name__ == '__main__':
    unittest.main()

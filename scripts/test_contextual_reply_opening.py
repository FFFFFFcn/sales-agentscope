"""Offline coverage for contextual openings without model or delivery calls."""

import asyncio
import copy
import unittest
from unittest.mock import patch

import reception_agent as reception
from human_response_policy import apply_human_response, select_human_response
from human_response_templates import SOURCE_RESPONSES, render_human_response, scene_metadata
from reply_guidance import build_reply_guidance
from test_human_response_templates import catalog_fixture


def update(field, text, *, source='current', status='answered'):
    return dict(field=field, value=text, evidence=text, source=source, status=status)


def reply_data(text, updates=(), *, last=None, stage='offer_package', **projection):
    catalog = catalog_fixture()
    package = next(item for item in catalog['packages'] if item.get('courses') == 2)
    targets = {'offer_package': 'package_acceptance', 'quote_package': 'quote_confirmation'}
    data = dict(
        sop_id='first_consultation_purchase', sop_version='1', catalog=catalog,
        product_purchase_entry=catalog['entry'], new_customer_message=text,
        prior_messages=[], intake_analysis=dict(updates=list(updates)),
        projection=dict(stage=stage, control='continue', product_introduced=True,
                        question_target=targets.get(stage), package=copy.deepcopy(package),
                        purchase_package=copy.deepcopy(package), quoted_package=None),
    )
    data['projection'].update(projection)
    if last is not None:
        data['prior_messages'] = [dict(role='assistant', content=last)]
        data['delivered_advisor_messages'] = [dict(seq=10, content=last)]
    return data


class ContextualReplyOpeningTests(unittest.TestCase):
    def test_neutral_body_keeps_the_original_source_and_all_formula_facts(self):
        original = SOURCE_RESPONSES['product_intro'].splitlines()[3].removeprefix('顾问：')
        body = render_human_response('product_intro_confirmation')
        metadata = scene_metadata('product_intro_confirmation')
        self.assertTrue(original.startswith('是的哈，'))
        self.assertEqual(body, original.removeprefix('是的哈，'))
        self.assertEqual(metadata['source_text'], SOURCE_RESPONSES['product_intro'])
        self.assertEqual(metadata['source_turns'], (3,))
        self.assertTrue(metadata['contextual_opening'])
        for fact in ('三七', '红花', '人参', '黄芪', '杜仲', '鳖甲', '九味药材', '通补结合'):
            self.assertIn(fact, body)

    def test_acknowledging_the_introduction_uses_neutral_facts_without_an_opening(self):
        intro = render_human_response('product_intro')
        body = render_human_response('product_intro_confirmation')
        for text in ('好', '好的，了解了', '知道了'):
            with self.subTest(text=text):
                data = reply_data(text, [update('product_ack', text)], last=intro)
                original_projection = copy.deepcopy(data['projection'])
                selected = apply_human_response(data)
                self.assertEqual(selected['scene_ids'], ['product_intro_confirmation'])
                self.assertEqual(selected['body'], body)
                self.assertFalse(selected['contextual_opening'])
                self.assertIsNone(data['projection']['question_target'])
                self.assertEqual(data['projection']['quoted_package'], original_projection['quoted_package'])
                self.assertEqual(data['projection']['purchase_package'], original_projection['purchase_package'])

    def test_open_formula_question_only_enables_optional_tone_for_current_evidence(self):
        text = '这个药有哪些成分？'
        data = reply_data(text, [update('product_formula_inquiry', text)])
        selected = apply_human_response(data)
        self.assertTrue(selected['contextual_opening'])
        self.assertEqual(selected['body'], render_human_response('product_intro_confirmation'))
        guidance = build_reply_guidance(data)
        self.assertTrue(guidance['allow_suffix'])
        self.assertEqual(guidance['fixed_body'], selected['body'])
        self.assertFalse(guidance['fixed_body'].startswith(('是的，', '对的，', '是的哈，')))
        for source, status in (('prior:1', 'answered'), ('current', 'declined')):
            with self.subTest(source=source, status=status):
                historical = reply_data('继续了解', [update(
                    'product_formula_inquiry', text, source=source, status=status)], stage='inactive')
                self.assertIsNone(select_human_response(historical))

    def test_both_legacy_and_neutral_formula_replies_continue_with_the_explanation(self):
        body = render_human_response('product_intro_confirmation')
        for opening in ('', '是的哈，', '是的，', '对的，'):
            with self.subTest(opening=opening):
                data = reply_data('了解了', [update('product_ack', '了解了')],
                                  last=opening + body + '\n\n您想先了解一下服用安排吗？')
                selected = select_human_response(data)
                self.assertEqual(selected['scene_ids'], ['product_explanation'])
                self.assertEqual(selected['body'], render_human_response('product_explanation'))
                self.assertFalse(selected['contextual_opening'])

    def test_a_recent_affirmative_opening_keeps_the_next_formula_reply_neutral(self):
        question = '那里面也有黄芪，是吧？'
        body = render_human_response('product_intro_confirmation')
        for opening in ('是的，', '对的，', '是的哈，'):
            with self.subTest(opening=opening):
                data = reply_data(question, [update('product_formula_inquiry', question)],
                                  last=opening + body + '\n\n您想先了解一下服用安排吗？')
                selected = apply_human_response(data)
                self.assertEqual(selected['scene_ids'], ['product_intro_confirmation'])
                self.assertEqual(selected['body'], body)
                self.assertFalse(selected['contextual_opening'])
                data['reply_guidance'] = build_reply_guidance(data)
                self.assertTrue(data['reply_guidance']['allow_suffix'])
                self.assertEqual(data['reply_guidance']['fixed_body'], body)

    def test_product_ack_cannot_replace_an_explicit_current_question(self):
        intro = render_human_response('product_intro')
        cases = (
            ('suitability_inquiry', '我能吃这个药吗？', 'first_use_suitability', 'explain_product'),
            ('product_formula_inquiry', '里面有哪些成分？', 'product_intro_confirmation', 'offer_package'),
            ('price_inquiry', '2个疗程多少钱？', 'two_course_price', 'quote_package'),
        )
        for field, question, scene, stage in cases:
            with self.subTest(field=field):
                data = reply_data('了解了，' + question, [
                    update('product_ack', '了解了'), update(field, question)], last=intro, stage=stage)
                selected = select_human_response(data)
                self.assertEqual(selected['scene_ids'], [scene])
                self.assertEqual(selected['body'], render_human_response(
                    scene, package=data['projection']['package'], catalog=data['catalog']))
                self.assertEqual(bool(selected.get('contextual_opening')), field == 'product_formula_inquiry')

    def test_formula_and_purchase_keep_the_unquoted_price_and_full_entry_without_a_model_call(self):
        data = reply_data('成分是什么？我选2个疗程，发链接。', [
            update('product_formula_inquiry', '成分是什么？'),
            update('package_choice', '我选2个疗程'), update('request_link', '发链接')], stage='send_entry')
        selected = apply_human_response(data)
        scenes = ['product_intro_confirmation', 'two_course_price', 'purchase_entry']
        self.assertEqual(selected['scene_ids'], scenes)
        expected = '\n\n'.join(render_human_response(
            scene, package=data['projection']['package'], catalog=data['catalog'],
            entry=data['product_purchase_entry']) for scene in scenes)
        self.assertEqual(selected['body'], expected)
        self.assertEqual(expected.count(data['product_purchase_entry']), 1)
        self.assertIsNone(data['projection']['quoted_package'])
        data['reply_guidance'] = build_reply_guidance(data)
        self.assertFalse(data['reply_guidance']['allow_suffix'])
        with patch.object(reception, 'api_key', side_effect=AssertionError('No model call')), \
                patch.object(reception, 'Agent', side_effect=AssertionError('No model call')):
            raw, _ = asyncio.run(reception.native_runner('reply', 'unused', data, None))
        self.assertEqual(raw.public_text, expected)

if __name__ == '__main__':
    unittest.main()

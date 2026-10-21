from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target
"""Administration questions retain product facts and receipt-bound purchase state.

The model boundary and receipts are synthetic; no customer store or provider is used.
"""
import asyncio
import copy
import unittest

from reception_agent import schema_for
from reception_test_support import handle
import test_consultation_purchase_sop as consultation_fixtures
import test_first_use_sop as first_use_fixtures
import test_reply_guidance as guidance_fixtures
import test_repurchase_sop as repurchase_fixtures
from test_repurchase_sop import Runner, u
from human_response_templates import render_human_response


class DosageFormInquiryTests(unittest.TestCase):
    call = repurchase_fixtures.RepurchaseTests.call

    def seed(self, kind='consultation'):
        if kind == 'consultation':
            fixture = consultation_fixtures.ConsultationPurchaseTests()
            result = fixture.call(updates=fixture.unused_updates())
        elif kind == 'first_use':
            fixture = first_use_fixtures.FirstUseTests()
            result = fixture.enter()
        else:
            fixture = repurchase_fixtures.RepurchaseTests()
            result = fixture.enter()
        return fixture.call(result, action='delivered')

    def test_route_question_answers_oral_without_accepting_a_purchase(self):
        for kind in ('consultation', 'first_use', 'repurchase'):
            for action in ('reply', 'prepare'):
                with self.subTest(kind=kind, action=action):
                    saved = self.seed(kind)
                    original = copy.deepcopy(saved)
                    result = self.call(saved, updates=[u('dosage_form_inquiry', '是涂的吗还是吃的')],
                                       action=action)
                    if action == 'prepare':
                        runner = guidance_fixtures.GuidanceRunner()
                        result = asyncio.run(handle(dict(self.payload, action='reply_prepared',
                                                         prepared=result), runner))
                        self.assertEqual([call[0] for call in runner.calls], ['reply'])
                    projection = result['projection']
                    self.assertEqual(result['sop_id'], saved['sop_id'])
                    self.assertEqual(projection['stage'], 'answer_dosage_form')
                    self.assertIn('恒古骨伤愈合剂是口服的。', result['reply_text'])
                    self.assertNotIn('适合您', result['reply_text'])
                    self.assertIsNone(expected_target(result))
                    self.assertIsNone(projection['question_target'])
                    self.assertEqual(projection['slots'], saved['projection']['slots'])
                    for field in ('package', 'accepted_package', 'quoted_package', 'link_package',
                                  'product_introduced', 'product_explained'):
                        self.assertEqual(projection.get(field), saved['projection'].get(field), field)
                    for field in ('suitability_inquiry', 'package_choice', 'package_acceptance',
                                  'quote_confirmation', 'request_link'):
                        self.assertNotIn(field, projection['sales_facts'])
                    delivered = self.call(result, action='delivered')
                    for field in ('accepted_package', 'quoted_package', 'link_package'):
                        self.assertEqual(delivered['projection'][field], saved['projection'][field])
                    self.assertEqual(saved, original)

    def test_personal_suitability_answers_product_scope(self):
        saved = self.seed()
        result = self.call(saved, updates=[u('suitability_inquiry', '我腰突可以吃这个药吗')])
        self.assertEqual(result['projection']['stage'], 'explain_product')
        self.assertIn(render_human_response('first_use_suitability'), result['reply_text'])
        self.assertEqual(result['human_response']['scene_id'], 'first_use_suitability')
        self.assertIsNone(expected_target(result))
        self.assertEqual(result['projection']['package'], saved['projection']['package'])
        self.assertIsNone(result['projection']['accepted_package'])
        self.assertNotIn('dosage_form_inquiry', result['projection']['sales_facts'])

    def test_mixed_question_answers_route_without_accepting_package(self):
        saved = self.seed()
        result = self.call(saved, updates=[u('dosage_form_inquiry', '是口服的吗'),
                                          u('suitability_inquiry', '我这个病能吃吗')])
        self.assertEqual(result['projection']['stage'], 'answer_dosage_form')
        self.assertIn(render_human_response('first_use_suitability'), result['reply_text'])
        self.assertIn('口服中药', result['reply_text'])
        self.assertEqual(result['projection']['sales_facts']['suitability_inquiry']['status'], 'answered')
        self.assertIsNone(result['projection']['accepted_package'])

    def test_answer_acknowledgement_cannot_confirm_the_held_quote(self):
        fixture = guidance_fixtures.ReplyGuidanceTests()
        saved = self.seed()
        quote = self.call(saved, updates=[u('price_inquiry', '两个疗程多少钱')])
        quote = self.call(quote, action='delivered')
        reply = fixture.call(quote, updates=[u('dosage_form_inquiry', '这个药是喝的吗')])
        reply = fixture.delivered(reply)
        # A compliant native schema already forces a bare acknowledgement to
        # natural/empty updates. Also exercise final validation of a bad runner.
        acknowledgement = fixture.call(reply, text='好的', runner=guidance_fixtures.GuidanceRunner(
            [u('quote_confirmation', '好的')], validate_schema=False))
        self.assertEqual(acknowledgement['conversation_state']['mode'], 'natural')
        self.assertEqual(acknowledgement['analysis']['updates'], [])
        self.assertIsNone(acknowledgement['projection']['accepted_package'])
        self.assertIsNone(acknowledgement['projection']['link_package'])

    def test_safety_and_handoff_remain_before_dosage_form_answers(self):
        saved = self.seed()
        safety = self.call(saved, updates=[u('dosage_form_inquiry', '这个是喝的吗'),
                                          u('safety_issue', '喝完后全身过敏')])
        self.assertEqual(safety['projection']['stage'], 'safety')
        handoff = self.call(saved, updates=[u('dosage_form_inquiry', '这个是喝的吗')],
                            text='这个是喝的吗，我要人工', control='handoff')
        self.assertEqual(handoff['projection']['stage'], 'handoff')

    def test_historical_question_is_rejected_by_native_schema_and_final_validation(self):
        saved = self.seed()
        self.call(saved, updates=[u('dosage_form_inquiry', '这个是口服的吗')])
        command = copy.deepcopy(self.payload)
        command['context'] = dict(prior_messages=[dict(role='user', content='这个是口服的吗')],
                                  new_customer_message='我再了解一下', business_facts={}, analyses={})
        update = u('dosage_form_inquiry', '这个是口服的吗', source='prior:0')
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(command, Runner([update]))))
        data = dict(command['context'], allowed_fields=['dosage_form_inquiry'], optional_fields=[])
        with self.assertRaisesRegex(ValueError, 'request_requires_current_evidence'):
            schema_for('analysis', data).model_validate(dict(updates=[update], control='continue',
                control_evidence=None, optional_question=None, turn_mode='sop', turn_evidence='我再了解一下'))


if __name__ == '__main__':
    unittest.main()

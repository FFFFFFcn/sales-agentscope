"""Efficacy question contracts through native SOPEngine with injected inference.

All identities, customer messages and receipts are synthetic. These tests call
neither a model provider nor customer, order or production services.
"""
import asyncio
import copy
import unittest
from unittest.mock import patch

import test_consultation_purchase_sop as consultation_fixtures
import test_moderate_feedback_sop as moderate_fixtures
import test_natural_reception as natural_fixtures
import test_negative_transition as negative_fixtures
import test_other_medication_sop as medication_fixtures
import test_preventive_care_sop as preventive_fixtures
import test_purchase_questions as purchase_fixtures
import test_repurchase_opening_sop as opening_fixtures
import test_repurchase_sop as repurchase_fixtures
from efficacy_policy import EFFICACY_TIME_REPLY, SMALL_COURSE_EFFICACY_REPLY
from intake_sop import REGISTRY
from reception_agent import handle as native_handle, schema_for, validate_analysis
from reception_test_support import handle
from repurchase_sop import ENTRY
from test_reply_guidance import GuidanceRunner
from test_repurchase_sop import u


QUESTIONS = (
    ('efficacy_time_inquiry', '多久能看到效果', 'answer_efficacy_time', EFFICACY_TIME_REPLY),
    ('small_course_efficacy_concern', '先用一个疗程怕没用',
     'answer_small_course_efficacy', SMALL_COURSE_EFFICACY_REPLY),
)


def progress(result):
    """Read business milestones without answer metadata or receipt accounting."""
    outer = next(step for step in result['run_state']['steps'] if 'sales_facts' in step)
    purchase = outer.get('purchase_state') or outer
    names = ('package', 'offered_package', 'quoted_package', 'accepted_package',
             'link_package', 'general_entry_delivered', 'product_introduced',
             'product_explained', 'after_sales_started', 'guide_delivered',
             'shipping_answered', 'receipt_reminder_sent', 'receipt_reported',
             'usage_start_time', 'price_objection_delivered_step')
    return dict(purchase={name: copy.deepcopy(purchase.get(name)) for name in names},
                introduced_key=outer.get('introduced_key'),
                product_overview_delivered=outer.get('product_overview_delivered'),
                delivered_business_actions=[action for action in outer.get('delivered_stages', [])
                                            if action != 'topic_reply'],
                doctor_intro_delivered=outer.get('doctor_intro_delivered'),
                course_offer_delivered=outer.get('course_offer_delivered'),
                asked=copy.deepcopy(outer.get('asked', [])),
                optional_asked_count=outer.get('optional_asked_count'))


class EfficacyQuestionTests(unittest.TestCase):
    def command(self, saved, text, action='reply', **extra):
        old = (saved or {}).get('binding', {})
        self.seq = max(getattr(self, 'seq', 0), old.get('through_seq', 0) or 0)
        self.seq += action != 'delivered'
        binding = (copy.deepcopy(old) if action == 'delivered' else
                   dict(scope=old.get('scope', 'efficacy-synthetic'),
                        conversation_id=old.get('conversation_id', 'efficacy-c1'),
                        request_id=f'efficacy-{self.seq}', through_seq=self.seq))
        result = dict(action=action, binding=binding, saved=copy.deepcopy(saved),
                      sop_id=saved['sop_id'] if saved else 'first_consultation',
                      sop_version='1', has_customer_message=True,
                      context=dict(prior_messages=[], new_customer_message=text,
                                   business_facts={}, analyses={}))
        if action == 'delivered':
            result['delivery_receipt'] = dict(message_id=f'synthetic-{binding["request_id"]}',
                                              seq=binding['through_seq'])
        result.update(extra)
        return result

    def call(self, saved=None, updates=(), text=None, action='reply', control='continue',
             runner=None, observe=True, **extra):
        current = text if text is not None else '，'.join(item['value'] for item in updates)
        self.payload = self.command(saved, current or '继续了解一下', action, **extra)
        self.runner = runner or GuidanceRunner(updates, control=control)
        return asyncio.run((handle if observe else native_handle)(self.payload, self.runner))

    def delivered(self, saved, observe=True):
        async def forbidden(*args):
            raise AssertionError('Delivery must not invoke an analysis or reply model')
        return self.call(saved, action='delivered', runner=forbidden, observe=observe)

    def seeds(self):
        consultation = consultation_fixtures.ConsultationPurchaseTests()
        introduction = consultation.call(updates=consultation.unused_updates())
        introduced = consultation.call(introduction, action='delivered')
        quote = consultation.call(introduced, updates=[u('product_ack', '已经了解产品了')])
        quoted = consultation.call(quote, action='delivered')
        entry = consultation.call(quoted, updates=[u('quote_confirmation', '就按这个套餐买')])
        objection = consultation.call(quoted, updates=[u('price_objection', '还是很贵啊')])

        repurchase = repurchase_fixtures.RepurchaseTests()
        offer = repurchase.call(repurchase.enter(), action='delivered')
        repeat_quote = repurchase.call(offer, updates=[u('package_acceptance', '就按这个套餐')])

        moderate = moderate_fixtures.ModerateFeedbackTests()
        medication = medication_fixtures.OtherMedicationTests()
        medicine_question = medication.enter()
        medicine_intro = medication.enter('三七伤药片', True)
        medicine_introduced = medication.call(medicine_intro, action='delivered')
        medicine_quote = medication.call(medicine_introduced,
                                         updates=[u('package_choice', '我先买1个疗程')])
        legacy = purchase_fixtures.PurchaseQuestionTests()
        return {
            'introduction_pending': introduction,
            'introduction_delivered': introduced,
            'quote_pending': quote,
            'quote_delivered': quoted,
            'entry_pending': entry,
            'entry_delivered': consultation.call(entry, action='delivered'),
            'price_objection_delivered': consultation.call(objection, action='delivered'),
            'legacy_first_use': legacy.start('first_use_recommendation'),
            'repurchase_offer': offer,
            'repurchase_quote': repurchase.call(repeat_quote, action='delivered'),
            'moderate_offer': moderate.offer(),
            'moderate_quote': moderate.call(moderate.quote(), action='delivered'),
            'medication_question': medicine_question,
            'medication_introduction_pending': medicine_intro,
            'medication_introduction_delivered': medicine_introduced,
            'medication_quote': medication.call(medicine_quote, action='delivered'),
        }

    def assert_answer(self, answer, original, stage, body):
        self.assertEqual(answer['engine'], 'agentscope.sop.SOPEngine')
        self.assertEqual(answer['sop_id'], original['sop_id'])
        self.assertEqual(answer['sop_run_id'], original['sop_run_id'])
        self.assertEqual(answer['projection']['stage'], stage)
        self.assertEqual(answer['projection']['response_text'], body)
        self.assertTrue(answer['reply_text'] == body or answer['reply_text'].startswith(body + '\n\n'))
        self.assertEqual(answer['human_response']['body'], body)
        self.assertIsNone(answer['projection']['question_target'])
        self.assertEqual(answer['projection']['slots'], original['projection']['slots'])
        self.assertEqual(progress(answer), progress(original))
        self.assertNotIn(ENTRY, answer['reply_text'])
        for error in answer.get('metadata', {}).get('errors', []):
            self.assertNotIn(error.get('stage'), ('analysis_projection', 'sop_projection'), error)

    def test_specific_questions_keep_progress_before_and_after_purchase_actions(self):
        for name, saved in self.seeds().items():
            for field, text, stage, body in QUESTIONS:
                with self.subTest(path=name, question=field):
                    original = copy.deepcopy(saved)
                    answer = self.call(saved, updates=[u(field, text)])
                    self.assert_answer(answer, saved, stage, body)
                    for observe in (False, True):
                        sent = self.delivered(answer, observe=observe)
                        self.assertEqual(sent['sop_run_id'], saved['sop_run_id'])
                        self.assertEqual(progress(sent), progress(saved))
                        self.assertEqual(sent['projection']['stage'], stage)
                        self.assertEqual(self.delivered(sent, observe=observe)['run_state'],
                                         sent['run_state'])
                    self.assertEqual(saved, original)

    def test_first_consultation_holds_original_question_without_spending_optional_quota(self):
        fixture = natural_fixtures.NaturalReceptionTests()
        saved = fixture.waiting_duration()
        for field, text, stage, body in QUESTIONS:
            with self.subTest(question=field):
                answer = self.call(saved, updates=[u(field, text)])
                self.assert_answer(answer, saved, stage, body)
                self.assertEqual(answer['conversation_state']['held_question'], 'duration')
                delivered = self.delivered(answer)
                self.assertEqual(progress(delivered), progress(saved))
                resumed = self.call(delivered, updates=[u('duration', '已经疼了两个月')])
                self.assertEqual(resumed['sop_run_id'], saved['sop_run_id'])
                self.assertEqual(resumed['projection']['slots']['duration']['value'], '已经疼了两个月')
                self.assertEqual(resumed['projection']['question_target'], 'symptoms')
                self.assertNotIn(resumed['projection'].get('stage'),
                                 ('answer_efficacy_time', 'answer_small_course_efficacy'))

    def test_opening_answers_then_retains_the_missing_recovery_and_feedback(self):
        fixture = opening_fixtures.RepurchaseOpeningTests()
        saved = fixture.delivered(fixture.call())
        for field, text, stage, body in QUESTIONS:
            with self.subTest(question=field):
                answer = self.call(saved, updates=[u(field, text)])
                self.assert_answer(answer, saved, stage, body)
                answered = self.call(self.delivered(answer),
                                     updates=[u('recovery_status', '现在膝盖还是酸痛')])
                self.assertEqual(answered['sop_id'], 'repurchase_opening')
                self.assertEqual(answered['projection']['question_target'], 'usage_feedback')

    def test_prepare_and_reply_prepared_analyze_once_and_preserve_original_run(self):
        seeds = self.seeds()
        natural = natural_fixtures.NaturalReceptionTests()
        opening = opening_fixtures.RepurchaseOpeningTests()
        chosen = dict((name, seeds[name]) for name in (
            'introduction_pending', 'quote_delivered', 'repurchase_quote',
            'moderate_quote', 'medication_question', 'medication_quote'))
        chosen['intake'] = natural.waiting_duration()
        chosen['opening'] = opening.delivered(opening.call())
        for name, saved in chosen.items():
            for field, text, stage, body in QUESTIONS:
                with self.subTest(path=name, question=field):
                    prepared = self.call(saved, updates=[u(field, text)], action='prepare')
                    self.assertIsNone(prepared['reply_text'])
                    self.assertEqual([call[0] for call in self.runner.calls], ['analysis'])
                    command = dict(copy.deepcopy(self.payload), action='reply_prepared',
                                   prepared=copy.deepcopy(prepared))
                    runner = GuidanceRunner()
                    with patch('reception_agent.advance',
                               side_effect=AssertionError('Prepared reply advanced the SOP twice')):
                        answer = asyncio.run(handle(command, runner))
                    self.assertEqual([call[0] for call in runner.calls], ['reply'])
                    self.assertEqual(answer['binding'], prepared['binding'])
                    self.assert_answer(answer, saved, stage, body)

    def test_bare_acknowledgement_cannot_confirm_the_older_quote(self):
        seeds = self.seeds()
        for name in ('quote_delivered', 'repurchase_quote', 'moderate_quote', 'medication_quote'):
            for field, text, stage, body in QUESTIONS:
                answer = self.delivered(self.call(seeds[name], updates=[u(field, text)]))
                for acknowledgement in ('好', '知道了'):
                    with self.subTest(path=name, question=field, acknowledgement=acknowledgement):
                        runner = GuidanceRunner([
                            u('quote_confirmation', acknowledgement),
                            u('package_acceptance', acknowledgement)], validate_schema=False)
                        result = self.call(answer, text=acknowledgement, runner=runner)
                        self.assertEqual(result['analysis']['updates'], [])
                        self.assertEqual(result['conversation_state']['mode'], 'natural')
                        self.assertEqual(progress(result), progress(answer))
                        self.assertNotIn(ENTRY, result['reply_text'])
                        self.assertNotIn(body, result['reply_text'])

    def test_specific_questions_require_current_customer_evidence(self):
        saved = self.seeds()['quote_delivered']
        definition = REGISTRY[(saved['sop_id'], saved['sop_version'])]
        for field, text, stage, body in QUESTIONS:
            with self.subTest(question=field):
                context = dict(prior_messages=[dict(role='user', content=text)],
                               new_customer_message='最近工作比较忙')
                raw = dict(updates=[u(field, text, source='prior:0')], control='continue',
                           control_evidence=None, optional_question=None,
                           turn_mode='sop', turn_evidence=context['new_customer_message'])
                with self.assertRaisesRegex(ValueError, 'request_requires_current_evidence'):
                    validate_analysis(copy.deepcopy(raw), context, saved, definition)
                data = dict(context, allowed_fields=list(definition.fields), optional_fields=[],
                            intake_state=saved['projection'])
                with self.assertRaisesRegex(ValueError, 'request_requires_current_evidence'):
                    schema_for('analysis', data).model_validate(copy.deepcopy(raw))

    def test_a_saved_effect_question_does_not_override_a_new_current_question(self):
        seeds = self.seeds()
        for name in ('quote_delivered', 'repurchase_quote'):
            for field, text, stage, body in QUESTIONS:
                with self.subTest(path=name, question=field):
                    answered = self.delivered(self.call(seeds[name], updates=[u(field, text)]))
                    result = self.call(answered,
                                       updates=[u('dosage_form_inquiry', '这个药是口服的吗')])
                    self.assertEqual(result['projection']['stage'], 'answer_dosage_form')
                    self.assertEqual(progress(result), progress(answered))
                    self.assertNotIn(body, result['reply_text'])
                    self.assertEqual(result['projection']['sales_facts'][field]['request_id'],
                                     answered['binding']['request_id'])

    def test_pause_stop_and_human_requests_take_priority_over_effect_answers(self):
        seeds = self.seeds()
        opening = opening_fixtures.RepurchaseOpeningTests()
        chosen = dict((name, seeds[name]) for name in (
            'quote_delivered', 'repurchase_quote', 'moderate_quote', 'medication_question'))
        chosen['opening'] = opening.delivered(opening.call())
        chosen['intake'] = natural_fixtures.NaturalReceptionTests().waiting_duration()
        controls = (('pause', '先暂停'), ('stop', '别再说了'), ('handoff', '我要人工'))
        for name, saved in chosen.items():
            for field, text, stage, body in QUESTIONS:
                for control, instruction in controls:
                    with self.subTest(path=name, question=field, control=control):
                        result = self.call(saved, updates=[u(field, text)],
                                           text=text + '，' + instruction, control=control)
                        self.assertEqual(result['projection']['control'], control)
                        self.assertNotEqual(result['projection'].get('stage'), stage)
                        self.assertNotIn(body, result['reply_text'])
                        self.assertNotIn(ENTRY, result['reply_text'])
                        self.assertEqual(progress(result), progress(saved))

    def test_reported_post_use_adverse_effects_take_priority(self):
        seeds = self.seeds()
        opening = opening_fixtures.RepurchaseOpeningTests()
        chosen = dict((name, seeds[name]) for name in (
            'quote_delivered', 'repurchase_quote', 'moderate_quote', 'medication_question'))
        chosen['opening'] = opening.delivered(opening.call())
        for name, saved in chosen.items():
            for field, text, stage, body in QUESTIONS:
                with self.subTest(path=name, question=field):
                    result = self.call(saved, updates=[u(field, text),
                                                       u('safety_issue', '服用后全身过敏')])
                    self.assertEqual(result['projection']['stage'], 'safety')
                    self.assertNotIn(body, result['reply_text'])
                    self.assertNotIn(ENTRY, result['reply_text'])
                    self.assertEqual(progress(result), progress(saved))

    def test_generic_efficacy_question_keeps_its_existing_branch(self):
        saved = self.seeds()['repurchase_quote']
        result = self.call(saved, updates=[u('efficacy_inquiry', '能治好吗')])
        self.assertEqual(result['projection']['stage'], 'efficacy_answer')
        self.assertNotEqual(result['reply_text'], EFFICACY_TIME_REPLY)
        self.assertTrue(result['reply_text'].startswith(SMALL_COURSE_EFFICACY_REPLY))
        self.assertEqual(progress(result), progress(saved))
        self.assertIsNone(result['projection']['question_target'])

    def test_small_course_concern_takes_priority_when_both_effect_fields_are_present(self):
        for name in ('quote_delivered', 'repurchase_quote', 'medication_question'):
            with self.subTest(path=name):
                saved = self.seeds()[name]
                answer = self.call(saved, updates=[u('efficacy_time_inquiry', '多久能看到效果'),
                                                   u('small_course_efficacy_concern', '先用一个疗程怕没用')])
                self.assert_answer(answer, saved, 'answer_small_course_efficacy', SMALL_COURSE_EFFICACY_REPLY)

    def test_preventive_and_existing_negative_flows_answer_without_advancing_milestones(self):
        preventive = preventive_fixtures.PreventiveCareTests()
        negative = negative_fixtures.NegativeTransitionTests()
        seeds = dict(preventive=preventive.enter(),
                     negative=negative.call(updates=negative.completed_updates()
                                             + negative.negative_updates()))
        for name, saved in seeds.items():
            for field, text, stage, body in QUESTIONS:
                with self.subTest(path=name, question=field):
                    answer = self.call(saved, updates=[u(field, text)])
                    self.assert_answer(answer, saved, stage, body)
                    self.assertEqual(progress(self.delivered(answer)), progress(saved))

    def test_actual_negative_feedback_is_routed_before_purchase_effect_reassurance(self):
        saved = self.seeds()['repurchase_quote']
        for field, text, stage, body in QUESTIONS:
            with self.subTest(question=field):
                result = self.call(saved, updates=[u(field, text),
                                                   u('negative_feedback', '上次吃了没有改善')])
                self.assertEqual(result['sop_id'], 'consultation_negative_feedback')
                self.assertEqual(result['previous_sop_run']['sop_run_id'], saved['sop_run_id'])
                self.assertNotIn(result['projection']['stage'],
                                 ('answer_efficacy_time', 'answer_small_course_efficacy'))
                self.assertNotIn(body, result['reply_text'])
                self.assertNotIn(ENTRY, result['reply_text'])

    def test_prepared_effect_answer_cannot_be_reused_for_a_changed_customer_message(self):
        saved = self.seeds()['quote_delivered']
        for field, text, stage, body in QUESTIONS:
            with self.subTest(question=field):
                prepared = self.call(saved, updates=[u(field, text)], action='prepare')
                command = dict(copy.deepcopy(self.payload), action='reply_prepared', prepared=prepared)
                command['context']['new_customer_message'] = '我现在要买三个疗程'
                runner = GuidanceRunner()
                with self.assertRaisesRegex(ValueError, 'Prepared customer context mismatch'):
                    asyncio.run(handle(command, runner))
                self.assertEqual(runner.calls, [])


if __name__ == '__main__':
    unittest.main()

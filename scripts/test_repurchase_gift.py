from reception_test_support import public_fixture
from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target, legacy_quote
"""Gift-answer contracts with injected inference and synthetic delivery receipts.

This suite calls neither a real model nor any customer or business API.
"""
import asyncio
import copy
import json
import unittest

import intake_sop
import moderate_feedback_sop
import reception_agent
import repurchase_sop
import test_moderate_feedback_sop as moderate_helpers
import test_repurchase_opening_sop as opening_helpers
import test_repurchase_sop as helpers
from human_response_templates import render_human_response


u = helpers.u
EXPECTED_INTRODUCTION = (
    '田七镇痛膏是咱们2个疗程套餐里送的一盒赠品，价值48元。'
    '它的作用是活血化瘀、祛风除湿、温经通络，哪酸哪疼'
    '（比如腰腿、肩臂、跌打损伤、风湿关节痛）不舒服时贴一贴舒缓，'
    '日常养护也方便。外贴患处，24~48小时换一次，用的是四面弹新工艺，'
    '皮肤敏感也能放心。\n\n'
    '这个赠送是咱们会老客户复购的专享福利哈，骨伤愈合剂是内服，'
    '调理筋骨损伤；田七镇痛膏外用贴敷，缓解局部肿痛。\n'
    '内服调养、外用舒缓，内外搭配，双管齐下，比单用一种效果更理想，'
    '现在套餐组合更划算。'
)
GIFT_QUESTION = '田七镇痛膏是什么，多少钱？'
PROGRESS_FIELDS = (
    'package', 'offered_package', 'quoted_package', 'accepted_package', 'link_package',
    'after_sales_started', 'shipping_answered', 'receipt_reminder_sent', 'guide_delivered',
    'receipt_reported', 'usage_start_time', 'general_entry_delivered', 'followup_complete',
    'asked',
)


def expected_gift_introduction(result):
    """Use the current inquiry quantity without turning it into a purchase."""
    projection = result['projection']
    package = (projection.get('answer_package') or projection.get('purchase_package')
               or projection.get('package'))
    for item in (result.get('analysis') or {}).get('updates', []):
        if (item['field'] == 'price_inquiry' and item['status'] == 'answered'
                and item.get('source', 'current') == 'current'):
            package = repurchase_sop.package_from(item['value']) or package
            break
    if not package or not package.get('courses'):
        package = next(item for item in repurchase_sop.CATALOG if item['courses'] == 2)
    return render_human_response('gift_intro', package=package,
                                 catalog=repurchase_sop.CATALOG_FACTS)


class RepurchaseGiftTests(unittest.TestCase):
    def setUp(self):
        self.harness = helpers.RepurchaseTests()
        self.moderate = moderate_helpers.ModerateFeedbackTests()
        self.opening = opening_helpers.RepurchaseOpeningTests()

    def state(self, result):
        return next(step for step in result['run_state']['steps'] if 'sales_facts' in step)

    def progress(self, result):
        state = self.state(result)
        return {key: copy.deepcopy(state[key]) for key in PROGRESS_FIELDS if key in state}

    def ask_gift(self, harness, saved, **kwargs):
        return harness.call(saved, updates=[u('gift_inquiry', GIFT_QUESTION)], **kwargs)

    def assert_gift_answer(self, result):
        projection = result['projection']
        expected = expected_gift_introduction(result)
        self.assertEqual(projection['stage'], 'answer_gift_introduction')
        self.assertEqual(projection['response_text'], EXPECTED_INTRODUCTION)
        self.assertEqual(result['human_response']['body'], expected)
        self.assertTrue(result['reply_text'] == expected
                        or result['reply_text'].startswith(expected + '\n\n'))
        self.assertIsNone(projection['question_target'])
        self.assertIsNone(expected_target(result))
        self.assertNotIn(repurchase_sop.ENTRY, result['reply_text'])
        self.assertNotIn(repurchase_sop.ORDER_ENTRY, result['reply_text'])

    def test_catalog_preserves_complete_owner_supplied_text_and_gift_value(self):
        self.assertEqual(repurchase_sop.GIFT_INTRODUCTION, EXPECTED_INTRODUCTION)
        gift = repurchase_sop.CATALOG_FACTS['repurchase_gift']
        self.assertEqual(gift['name'], '田七镇痛膏')
        self.assertEqual(gift['value_yuan'], 48)
        self.assertEqual(gift['introduction'], EXPECTED_INTRODUCTION)
        self.assertIsInstance(gift['source'], str)
        self.assertTrue(gift['source'].strip())
        self.assertIn('gift_inquiry', intake_sop.SALES_FIELDS)

    def test_direct_reply_uses_full_introduction_without_changing_selected_package(self):
        source = self.harness.call(legacy_quote(self.harness.enter(choice='买4个疗程')), action='delivered')
        before = self.progress(source)
        answer = self.ask_gift(self.harness, source)
        self.assert_gift_answer(answer)
        self.assertEqual(answer['sop_run_id'], source['sop_run_id'])
        self.assertEqual(answer['projection']['resume_stage'], 'quote_package')
        self.assertEqual(self.progress(answer), before)
        self.assertEqual(answer['projection']['purchase_package'], source['projection']['purchase_package'])
        self.assertEqual(answer['projection']['sales_facts']['package_choice'],
                         source['projection']['sales_facts']['package_choice'])
        self.assertEqual(self.harness.runner.calls[-1][1]['catalog']['repurchase_gift']['introduction'],
                         EXPECTED_INTRODUCTION)

    def test_prepare_and_reply_prepared_reuse_analysis_and_complete_fixed_text(self):
        for name in ('repurchase', 'moderate', 'opening'):
            with self.subTest(sop=name):
                if name == 'repurchase':
                    harness, source = self.harness, self.harness.enter(choice='买2个疗程')
                elif name == 'moderate':
                    harness, source = self.moderate, self.moderate.offer()
                else:
                    harness, source = self.opening, self.opening.call()
                before = self.progress(source)
                prepared = self.ask_gift(harness, source, action='prepare')
                self.assertEqual([stage for stage, _ in harness.runner.calls], ['analysis'])
                self.assertEqual(prepared['projection']['stage'], 'answer_gift_introduction')
                self.assertEqual(prepared['projection']['response_text'], EXPECTED_INTRODUCTION)
                self.assertEqual(self.progress(prepared), before)
                payload = dict(copy.deepcopy(harness.payload), action='reply_prepared', prepared=prepared)
                runner = helpers.Runner()
                answer = asyncio.run(reception_agent.handle(payload, runner))
                self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
                self.assert_gift_answer(answer)
                self.assertEqual(answer['run_state'], prepared['run_state'])

    def test_receipts_do_not_deliver_interrupted_collection_offer_or_quote(self):
        for starting_stage in ('collect_courses', 'offer_package', 'quote_package'):
            with self.subTest(starting_stage=starting_stage):
                harness = helpers.RepurchaseTests()
                source = (harness.enter(courses=False) if starting_stage == 'collect_courses'
                          else legacy_quote(harness.enter(choice='买2个疗程')) if starting_stage == 'quote_package'
                          else harness.enter())
                self.assertEqual(source['projection']['stage'], starting_stage)
                before = self.progress(source)
                answer = self.ask_gift(harness, source)
                self.assert_gift_answer(answer)
                self.assertEqual(answer['projection']['resume_stage'], starting_stage)
                self.assertEqual(self.progress(answer), before)
                delivered = harness.call(answer, action='delivered')
                self.assertEqual(self.progress(delivered), before)
                self.assertEqual(delivered['projection']['stage'], 'answer_gift_introduction')
                again = harness.call(json.loads(json.dumps(delivered)), action='delivered')
                self.assertEqual(again['run_state'], delivered['run_state'])
                self.assertEqual(again['projection'], delivered['projection'])

    def test_gift_price_question_does_not_select_the_quantity_mentioned_in_the_question(self):
        source = self.harness.call(legacy_quote(self.harness.enter(choice='买4个疗程')), action='delivered')
        text = '田七镇痛膏多少钱，2个疗程送几盒？'
        answer = self.harness.call(source, updates=[u('gift_inquiry', text), u('price_inquiry', text)])
        self.assert_gift_answer(answer)
        self.assertEqual(self.progress(answer), self.progress(source))
        self.assertEqual(answer['projection']['purchase_package']['bottles'], 24)
        self.assertEqual(answer['projection']['sales_facts']['package_choice']['value'], '买4个疗程')
        unchosen = self.ask_gift(self.harness, self.harness.enter(courses=False))
        self.assertIsNone(unchosen['projection']['purchase_package'])
        self.assertNotIn('package_choice', unchosen['projection']['sales_facts'])

    def test_acknowledgement_after_answer_cannot_confirm_a_delivered_old_quote(self):
        source = self.harness.call(legacy_quote(self.harness.enter(choice='买2个疗程')), action='delivered')
        answer = self.harness.call(self.ask_gift(self.harness, source), action='delivered')
        ack = self.harness.call(answer, updates=[u('quote_confirmation', '好')])
        self.assertEqual(ack['conversation_state']['mode'], 'natural')
        self.assertEqual(self.progress(ack), self.progress(answer))
        self.assertNotIn(repurchase_sop.ENTRY, ack['reply_text'])
        resumed = self.harness.call(ack, text='继续刚才的报价', control='resume')
        self.assertEqual(resumed['projection']['stage'], 'quote_package')
        self.assertEqual(resumed['projection']['package']['bottles'], 12)
        self.assertNotIn(repurchase_sop.ENTRY, resumed['reply_text'])

    def test_explicit_purchase_after_gift_answer_selects_and_sends_entry(self):
        answer = self.harness.call(self.ask_gift(self.harness, self.harness.enter()), action='delivered')
        selected = self.harness.call(answer, updates=[u('package_choice', '我买1个疗程')])
        self.assertEqual(selected['projection']['stage'], 'send_entry')
        self.assertEqual(selected['projection']['purchase_package']['bottles'], 6)
        self.assertEqual(selected['projection']['accepted_package'], 'bottles_6')
        self.assertIn('456 元', selected['reply_text'])
        self.assertIn(repurchase_sop.ENTRY, selected['reply_text'])

    def test_same_turn_explicit_package_change_is_preserved_while_answering_gift_only(self):
        for name in ('repurchase', 'moderate'):
            with self.subTest(sop=name):
                if name == 'repurchase':
                    harness = self.harness
                    source = harness.call(legacy_quote(harness.enter(choice='买2个疗程')), action='delivered')
                else:
                    harness = self.moderate
                    source = harness.call(harness.quote(), action='delivered')
                self.assertEqual(source['projection']['quoted_package'], 'bottles_12')
                answer = harness.call(source, updates=[u('package_choice', '改成1个疗程'),
                                                       u('gift_inquiry', GIFT_QUESTION)])
                self.assert_gift_answer(answer)
                self.assertEqual(answer['projection']['resume_stage'], 'send_entry')
                self.assertEqual(answer['projection']['purchase_package']['bottles'], 6)
                self.assertEqual(answer['projection']['purchase_package']['total'], 456)
                self.assertEqual(answer['projection']['accepted_package'], 'bottles_6')
                self.assertIsNone(answer['projection']['offered_package'])
                self.assertIsNone(answer['projection']['quoted_package'])
                self.assertIsNone(answer['projection']['link_package'])
                self.assertEqual(answer['projection']['sales_facts']['package_choice']['value'], '改成1个疗程')
                delivered = harness.call(answer, action='delivered')
                self.assertIsNone(delivered['projection']['quoted_package'])
                self.assertEqual(delivered['projection']['accepted_package'], 'bottles_6')
                resumed = harness.call(delivered, text='继续刚才的报价', control='resume')
                self.assertEqual(resumed['projection']['stage'], 'quote_package')
                self.assertEqual(resumed['projection']['purchase_package']['bottles'], 6)
                self.assertIn('456', resumed['reply_text'])
                self.assertNotIn(repurchase_sop.ENTRY, resumed['reply_text'])
                self.assertIsNone(resumed['projection']['quoted_package'])

    def test_same_turn_order_report_sends_complete_guide_and_gift_answer(self):
        for name in ('repurchase', 'moderate'):
            with self.subTest(sop=name):
                if name == 'repurchase':
                    harness = self.harness
                    source = harness.call(legacy_quote(harness.enter(choice='买2个疗程')), action='delivered')
                else:
                    harness = self.moderate
                    source = harness.call(harness.quote(), action='delivered')
                answer = harness.call(source, updates=[u('order_reported', '买好了'),
                                                       u('gift_inquiry', GIFT_QUESTION)])
                self.assertEqual(answer['projection']['stage'], 'send_usage_guide')
                self.assertIn(repurchase_sop.USAGE_GUIDE_TEXT, answer['reply_text'])
                self.assertIn(expected_gift_introduction(answer), answer['reply_text'])
                self.assertEqual(answer['human_response']['body'], answer['reply_text'])
                self.assertEqual(answer['reply_text'].count('它的作用是活血化瘀、祛风除湿'), 1)
                self.assertEqual(answer['reply_text'].count(repurchase_sop.USAGE_GUIDE_TEXT), 1)
                self.assertIsNone(answer['projection']['question_target'])
                self.assertIsNone(expected_target(answer))
                self.assertNotIn(repurchase_sop.ENTRY, answer['reply_text'])
                self.assertNotIn(repurchase_sop.ORDER_ENTRY, answer['reply_text'])
                self.assertNotIn('？', answer['reply_text'])
                self.assertNotIn('?', answer['reply_text'])
                self.assertEqual(answer['sop_run_id'], source['sop_run_id'])
                self.assertTrue(answer['projection']['after_sales_started'])
                self.assertEqual(answer['projection']['sales_facts']['order_reported']['value'], '买好了')
                self.assertFalse(answer['projection']['shipping_answered'])
                self.assertFalse(self.state(answer)['guide_delivered'])
                expected = self.progress(answer)
                expected.update(receipt_reminder_sent=True, guide_delivered=True)
                delivered = harness.call(answer, action='delivered')
                self.assertEqual(self.progress(delivered), expected)
                self.assertEqual(delivered['projection']['stage'], 'wait_receipt_feedback')
                self.assertTrue(delivered['projection']['after_sales_started'])
                self.assertFalse(delivered['projection']['shipping_answered'])
                resumed = harness.call(delivered, updates=[u('shipping_inquiry', '什么时候发货')])
                self.assertEqual(resumed['projection']['stage'], 'shipping_info')
                self.assertIn(repurchase_sop.ORDER_ENTRY, resumed['reply_text'])
                self.assertNotIn(repurchase_sop.ENTRY, resumed['reply_text'])
                self.assertFalse(resumed['projection']['shipping_answered'])

    def test_gift_answer_keeps_a_purchase_entry_that_was_already_delivered(self):
        quote = self.harness.call(legacy_quote(self.harness.enter(choice='买2个疗程')), action='delivered')
        entry = self.harness.call(quote, updates=[u('quote_confirmation', '好')])
        source = self.harness.call(entry, action='delivered')
        self.assertEqual(source['projection']['stage'], 'wait_order')
        self.assertEqual(source['projection']['link_package'], 'bottles_12')
        answer = self.ask_gift(self.harness, source)
        self.assert_gift_answer(answer)
        self.assertEqual(answer['projection']['resume_stage'], 'wait_order')
        delivered = self.harness.call(answer, action='delivered')
        self.assertEqual(self.progress(delivered), self.progress(source))
        self.assertEqual(delivered['projection']['order_status'], 'unverified')
        self.assertEqual(delivered['projection']['payment_status'], 'unverified')

    def test_gift_answer_and_receipt_keep_after_sales_delivery_state(self):
        source = self.harness.enter(choice='买2个疗程')
        shipping = self.harness.call(source, updates=[u('order_reported', '我买好了')])
        self.assertEqual(shipping['projection']['stage'], 'send_usage_guide')
        before = self.progress(shipping)
        answer = self.ask_gift(self.harness, shipping)
        self.assert_gift_answer(answer)
        self.assertEqual(answer['projection']['resume_stage'], 'send_usage_guide')
        delivered = self.harness.call(answer, action='delivered')
        self.assertEqual(self.progress(delivered), before)
        self.assertFalse(delivered['projection']['shipping_answered'])
        resumed = self.harness.call(delivered, updates=[u('shipping_inquiry', '什么时候发货')])
        self.assertEqual(resumed['projection']['stage'], 'shipping_info')
        self.assertIn(repurchase_sop.ORDER_ENTRY, resumed['reply_text'])

    def test_gift_answer_keeps_delivered_guide_and_usage_records(self):
        source = self.harness.enter(choice='买2个疗程')
        guide = self.harness.call(source, updates=[u('order_reported', '我买好了')])
        guide = self.harness.call(guide, action='delivered')
        received = self.harness.call(guide, updates=[u('receipt_reported', '收到货了'),
                                                    u('usage_started', '开始吃了'),
                                                    u('usage_start_time', '今天开始吃的')])
        before = self.progress(received)
        answer = self.harness.call(self.ask_gift(self.harness, received), action='delivered')
        self.assertEqual(self.progress(answer), before)
        self.assertEqual(answer['projection']['usage_guide_status'], received['projection']['usage_guide_status'])
        self.assertEqual(answer['projection']['usage_start_time']['value'], '今天开始吃的')

    def test_opening_gift_answer_waits_without_filling_or_asking_the_two_targets(self):
        result = self.opening.call(updates=[u('gift_inquiry', GIFT_QUESTION)])
        self.assertEqual(result['sop_id'], 'repurchase_opening')
        self.assert_gift_answer(result)
        self.assertEqual(result['projection']['outcome'], 'waiting')
        for field in opening_helpers.TARGETS:
            self.assertNotIn(field, result['projection']['sales_facts'])
        for question in opening_helpers.QUESTIONS:
            self.assertNotIn(question, result['reply_text'])
        delivered = self.opening.delivered(result)
        self.assertEqual(delivered['projection']['asked'], [])
        self.assertEqual(delivered['projection']['outcome'], 'waiting')
        self.assertEqual(delivered['run_state'], self.opening.delivered(delivered)['run_state'])
        resumed = self.opening.call(delivered, text='继续刚才的问题', control='resume')
        self.assertEqual(resumed['projection']['question_target'], 'recovery_status')
        self.assertEqual(resumed['reply_text'], opening_helpers.QUESTIONS[0])

    def test_opening_gift_answer_keeps_existing_recovery_and_pending_feedback(self):
        source = self.opening.call(updates=[u('recovery_status', '现在走路还是会酸痛')])
        fact = copy.deepcopy(source['projection']['sales_facts']['recovery_status'])
        answer = self.ask_gift(self.opening, source)
        self.assert_gift_answer(answer)
        delivered = self.opening.delivered(answer)
        self.assertEqual(delivered['projection']['sales_facts']['recovery_status'], fact)
        self.assertNotIn('usage_feedback', delivered['projection']['sales_facts'])
        self.assertNotIn('usage_feedback', delivered['projection']['asked'])

    def test_moderate_gift_answer_does_not_send_pending_acknowledgement(self):
        source = self.moderate.enter()
        before = self.progress(source)
        answer = self.ask_gift(self.moderate, source)
        self.assert_gift_answer(answer)
        self.assertEqual(answer['sop_id'], moderate_feedback_sop.SOP_ID)
        self.assertEqual(answer['projection']['resume_stage'], 'acknowledge_feedback')
        delivered = self.moderate.call(answer, action='delivered')
        self.assertEqual(self.progress(delivered), before)
        self.assertFalse(delivered['projection']['acknowledgement_delivered'])
        resumed = self.moderate.call(delivered, text='继续刚才的问题', control='resume')
        self.assertEqual(resumed['projection']['stage'], 'acknowledge_feedback')
        self.assertEqual(resumed['projection']['question_target'], 'current_discomfort')

    def test_moderate_gift_answer_keeps_quote_and_protects_its_following_acknowledgement(self):
        source = self.moderate.call(self.moderate.quote(), action='delivered')
        before = self.progress(source)
        answer = self.ask_gift(self.moderate, source)
        self.assert_gift_answer(answer)
        self.assertEqual(self.progress(answer), before)
        delivered = self.moderate.call(answer, action='delivered')
        ack = self.moderate.call(delivered, updates=[u('quote_confirmation', '好')])
        self.assertEqual(ack['conversation_state']['mode'], 'natural')
        self.assertEqual(self.progress(ack), before)
        self.assertNotIn(repurchase_sop.ENTRY, ack['reply_text'])
        selected = self.moderate.call(ack, updates=[u('package_choice', '改买1个疗程')])
        self.assertEqual(selected['projection']['stage'], 'send_entry')
        self.assertEqual(selected['projection']['purchase_package']['bottles'], 6)

    def test_controls_and_adverse_reaction_take_priority_over_gift_question(self):
        for name in ('repurchase', 'moderate', 'opening'):
            for control in ('pause', 'stop', 'handoff', 'safety'):
                with self.subTest(sop=name, control=control):
                    if name == 'repurchase':
                        harness = helpers.RepurchaseTests()
                        source = harness.enter()
                    elif name == 'moderate':
                        harness = moderate_helpers.ModerateFeedbackTests()
                        source = harness.offer()
                    else:
                        harness = opening_helpers.RepurchaseOpeningTests()
                        source = harness.call()
                    updates = [u('gift_inquiry', GIFT_QUESTION)]
                    actual_control = control
                    if control == 'safety':
                        updates.append(u('safety_issue', '使用后皮肤过敏'))
                        actual_control = 'continue'
                    result = harness.call(source, updates=updates, control=actual_control,
                                          text=GIFT_QUESTION + '，使用后皮肤过敏，先暂停并找人工')
                    self.assertEqual(result['projection']['stage'], control)
                    self.assertNotIn(EXPECTED_INTRODUCTION, result['reply_text'])
                    self.assertNotIn(repurchase_sop.ENTRY, result['reply_text'])

    def test_gift_request_requires_current_source_in_final_and_native_analysis_validation(self):
        for sop_id in ('first_consultation', repurchase_sop.SOP_ID,
                       moderate_feedback_sop.SOP_ID, 'repurchase_opening'):
            with self.subTest(sop_id=sop_id):
                definition = intake_sop.REGISTRY[(sop_id, '1')]
                context = dict(prior_messages=[dict(role='user', content=GIFT_QUESTION)],
                               new_customer_message='我回来了')
                raw = dict(updates=[u('gift_inquiry', GIFT_QUESTION, source='prior:0')],
                           control='continue', control_evidence=None, optional_question=None,
                           turn_mode='sop', turn_evidence='我回来了')
                with self.assertRaises(ValueError):
                    reception_agent.validate_analysis(raw, context, None, definition)
                data = dict(context, allowed_fields=list(definition.fields),
                            optional_fields=list(definition.optional_fields))
                with self.assertRaises(ValueError):
                    reception_agent.schema_for('analysis', data).model_validate(raw)
                current = dict(context, new_customer_message=GIFT_QUESTION)
                raw['updates'][0]['source'] = 'current'
                raw['turn_evidence'] = GIFT_QUESTION
                validated = reception_agent.validate_analysis(raw, current, None, definition)
                self.assertEqual(validated['updates'][0]['field'], 'gift_inquiry')
                validated = reception_agent.schema_for('analysis', dict(data, **current)).model_validate(raw)
                self.assertEqual(validated.updates[0].source, 'current')

    def test_native_reply_schema_requires_full_gift_text_and_no_question(self):
        for name in ('repurchase', 'moderate', 'opening'):
            with self.subTest(sop=name):
                if name == 'repurchase':
                    harness, source = self.harness, self.harness.enter()
                elif name == 'moderate':
                    harness, source = self.moderate, self.moderate.offer()
                else:
                    harness, source = self.opening, None
                self.ask_gift(harness, source)
                data = harness.runner.calls[-1][1]
                schema = reception_agent.schema_for('reply', data)
                validated = public_fixture(dict(text=EXPECTED_INTRODUCTION, asked_target=None))
                self.assertEqual(validated.text, EXPECTED_INTRODUCTION)
                for changed in (EXPECTED_INTRODUCTION.replace('48元', '49元'),
                                EXPECTED_INTRODUCTION.split('\n\n')[0],
                                EXPECTED_INTRODUCTION + '您现在恢复得怎么样？'):
                    with self.subTest(changed=changed[-30:]):
                        self.assertIsNone(schema)
                        self.assertEqual(public_fixture(dict(text=changed, asked_target=None)).text, (dict(text=changed, asked_target=None))["text"])
                self.assertIsNone(schema)
                self.assertEqual(public_fixture(dict(text=EXPECTED_INTRODUCTION, asked_target='quote_confirmation')).text, (dict(text=EXPECTED_INTRODUCTION, asked_target='quote_confirmation'))["text"])

    def test_gift_value_in_public_text_is_not_an_output_admission_rule(self):
        source = self.harness.enter(choice='买2个疗程')
        payload = copy.deepcopy(self.harness.payload)
        text = source['reply_text'] + '田七镇痛膏价值48元。'
        runner = helpers.Runner(self.harness.runner.updates, text=text)
        result = asyncio.run(reception_agent.handle(payload, runner))
        self.assertEqual(result['reply_text'], text)
        self.assertEqual(result['projection']['quoted_package'], source['projection']['quoted_package'])

    def test_final_reply_validation_rejects_altered_gift_text(self):
        source = self.harness.enter()
        prepared = self.ask_gift(self.harness, source, action='prepare')
        payload = dict(copy.deepcopy(self.harness.payload), action='reply_prepared', prepared=prepared)
        generated = assert_public_or_identity(self, lambda: asyncio.run(reception_agent.handle(payload, helpers.Runner(text='田七镇痛膏价值48元。'))))


if __name__ == '__main__':
    unittest.main()

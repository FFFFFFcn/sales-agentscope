from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import QUESTIONS, expected_target
"""Conversation guidance through native schemas and the real SOP engine.

All identities, customer statements and delivery receipts are synthetic. Runners
are injected, so these tests neither call a provider nor read a customer store.
The 465/469 cases reproduce the reported conversation shapes with local fixtures.
"""
import asyncio
import copy
import unittest
from unittest.mock import patch

from agentscope.state import AgentState

import test_consultation_purchase_sop as purchase_fixtures
import test_natural_reception as natural_fixtures
import test_negative_transition as negative_fixtures
import test_refund_reception as refund_fixtures
import test_repurchase_sop as repurchase_fixtures
from intake_sop import OPTIONAL, REGISTRY, CONTROL_TEXTS
from reception_test_support import advance
from reception_agent import ENTRY, ORDER_ENTRY, VERSION, schema_for
from reception_test_support import handle
from reply_guidance import GUIDANCE_PROMPT, contract_reply_text, has_question
from human_response_policy import HUMAN_RESPONSE_REPLY_PROMPT
from human_response_templates import render_human_response
from internet_hospital_sop import ENTRY_HELP
from test_repurchase_sop import u


FOLLOW_PROJECTION = object()
TOPIC_QUESTION = '您想先了解费用包含什么，还是下单页面怎么操作？'
NATURAL_REPLY = '好的，您先忙。'
TARGET_QUESTIONS = {
    **QUESTIONS,
    'product_ack': '这些产品信息您了解了吗？',
}


def approved_followup(data):
    candidates = data['reply_guidance']['allowed_followups']
    if not candidates:
        raise AssertionError('An appendable fixed SOP body needs an approved follow-up')
    return candidates[0]


class GuidanceRunner:
    """Return public text; explicit legacy targets exercise ignored metadata."""

    def __init__(self, updates=(), control='continue', mode='sop', text=None,
                 asked_target=FOLLOW_PROJECTION, validate_schema=True):
        self.updates = copy.deepcopy(list(updates))
        self.control, self.mode = control, mode
        self.text, self.asked_target = text, asked_target
        self.validate_schema = validate_schema
        self.calls = []

    async def __call__(self, stage, prompt, data, saved):
        self.calls.append((stage, prompt, copy.deepcopy(data)))
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            result = dict(updates=self.updates, control=self.control,
                          control_evidence=(data['new_customer_message']
                                            if self.control != 'continue' else None),
                          optional_question=None, turn_mode=self.mode,
                          turn_evidence=data['new_customer_message'])
        else:
            guidance = data['reply_guidance']
            projection = data['projection']
            target = projection.get('question_target')
            text = self.text
            if text is None:
                if data.get('conversation_mode') == 'natural':
                    text = '好的，先聊到这里。' if guidance['mode'] == 'closed' else NATURAL_REPLY
                else:
                    body = guidance['fixed_body']
                    text = body if body is not None else projection.get('response_text')
                    if not text:
                        text = ('好的，收到。' if guidance['mode'] == 'closed'
                                else TARGET_QUESTIONS.get(target, '了解了。'))
                    candidates = guidance.get('allowed_followups') or ()
                    question = (candidates[0] if candidates
                                else TARGET_QUESTIONS.get(target, TOPIC_QUESTION))
                    if guidance['allow_suffix']:
                        text += '\n\n' + question
                    elif (body is None and guidance['mode'] == 'sop_target'
                          and guidance['hook_required'] and not has_question(text)):
                        text += '\n\n' + question
            result = (text if self.asked_target is FOLLOW_PROJECTION
                      else dict(text=text, asked_target=self.asked_target))

        return result, state.model_dump(mode='json')


class ReplyGuidanceTests(unittest.TestCase):
    def command(self, saved=None, text='继续了解一下', updates=(), action='reply',
                sop_id='first_consultation'):
        self.seq = max(getattr(self, 'seq', 0),
                       (saved or {}).get('binding', {}).get('through_seq', 0) or 0)
        self.seq += action != 'delivered'
        if action == 'delivered':
            binding = copy.deepcopy(saved['binding'])
        else:
            old = (saved or {}).get('binding', {})
            binding = dict(scope=old.get('scope', 'reply-guidance-synthetic'),
                           conversation_id=old.get('conversation_id', 'guidance-c1'),
                           request_id=f'guidance-{self.seq}', through_seq=self.seq)
        payload = dict(action=action, binding=binding, saved=copy.deepcopy(saved),
                       sop_id=saved['sop_id'] if saved else sop_id, sop_version='1',
                       has_customer_message=True,
                       context=dict(prior_messages=[], new_customer_message=text,
                                    business_facts={}, analyses={}))
        if action == 'delivered':
            payload['delivery_receipt'] = dict(message_id=f'synthetic-{binding["request_id"]}',
                                               seq=binding['through_seq'])
        return payload

    def call(self, saved=None, text=None, updates=(), action='reply', runner=None,
             control='continue', mode='sop', sop_id='first_consultation'):
        current = text if text is not None else '，'.join(item['value'] for item in updates) or '继续了解一下'
        self.payload = self.command(saved, current, updates, action, sop_id)
        self.runner = runner or GuidanceRunner(updates, control, mode)
        return asyncio.run(handle(self.payload, self.runner))

    def delivered(self, saved):
        async def forbidden(*args):
            raise AssertionError('Synthetic delivery must not call a model')
        return self.call(saved, action='delivered', runner=forbidden)

    def finish_prepared(self, payload, prepared, runner=None):
        command = dict(copy.deepcopy(payload), action='reply_prepared', prepared=copy.deepcopy(prepared))
        runner = runner or GuidanceRunner()
        with patch('reception_agent.advance', side_effect=AssertionError('Prepared reply advanced the SOP twice')):
            result = asyncio.run(handle(command, runner))
        self.assertEqual([call[0] for call in runner.calls], ['reply'])
        self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
        self.assertEqual(result['binding'], prepared['binding'])
        return result, runner

    def price_prepared(self):
        fixture = purchase_fixtures.ConsultationPurchaseTests()
        prepared = fixture.enter(action='prepare')
        self.assertEqual(prepared['projection']['stage'], 'price_answer')
        self.assertIsNone(prepared['projection']['question_target'])
        return prepared, copy.deepcopy(fixture.payload)

    def reply_data(self, runner):
        calls = [call for call in runner.calls if call[0] == 'reply']
        self.assertEqual(len(calls), 1)
        _, prompt, data = calls[0]
        self.assertEqual(prompt.count(GUIDANCE_PROMPT), 1)
        if data.get('specified_reply'):
            self.assertTrue(prompt.endswith(HUMAN_RESPONSE_REPLY_PROMPT))
            self.assertLess(prompt.index(GUIDANCE_PROMPT), prompt.index(HUMAN_RESPONSE_REPLY_PROMPT))
            self.assertEqual(data['reply_guidance']['fixed_body'], data['specified_reply']['body'])
            self.assertEqual(data['projection']['response_text'], data['specified_reply']['body'])
        return data

    def assert_single_contextual_hook(self, result, data):
        body, guidance = data['reply_guidance']['fixed_body'], data['reply_guidance']
        self.assertIsInstance(body, str)
        if guidance['allow_suffix']:
            hook = approved_followup(data)
            self.assertEqual(result['reply_text'], body + '\n\n' + hook)
            self.assertEqual(result['reply_text'][len(body):].count('\n\n'), 1)
        else:
            self.assertEqual(result['reply_text'], body)
        self.assertEqual(contract_reply_text(result['reply_text'], data), body)
        return body

    def seed_registered_state(self, sop_id, version='1'):
        # Low-level synthetic registry setup, as in the existing refund tests.
        # Customer-evidence routing is covered separately by the 465/469 cases.
        command = dict(action='advance', sop_id=sop_id, sop_version=version,
                       binding=dict(scope='reply-guidance-registry-synthetic',
                                    conversation_id='registry-c1', request_id='seed', through_seq=0),
                       has_customer_message=True, entry_scenario='repurchase',
                       analysis=dict(updates=[], control='continue', control_evidence=None,
                                     optional_question=None))
        result = asyncio.run(advance(command))
        result.update(version=VERSION, agent_state={}, reply_text=None,
                      analysis=command['analysis'],
                      conversation_state=dict(mode='sop', held_question=None))
        return result

    def test_null_price_answer_keeps_fixed_price_and_unselected_state(self):
        prepared, payload = self.price_prepared()
        original = copy.deepcopy(prepared)
        result, runner = self.finish_prepared(payload, prepared)
        data = self.reply_data(runner)
        body = result['human_response']['body']
        self.assertEqual(result['human_response']['scene_id'], 'two_course_price')
        self.assertEqual(data['specified_reply']['body'], body)
        self.assertEqual(data['reply_guidance']['mode'], 'respond')
        self.assertTrue(data['reply_guidance']['hook_required'])
        self.assertTrue(data['reply_guidance']['allow_suffix'])
        self.assertEqual(self.assert_single_contextual_hook(result, data), body)
        self.assertIsNone(data['reply_guidance']['question_target'])
        self.assertTrue(all('确认选择' not in question for question in data['reply_guidance']['allowed_followups']))
        self.assertIsNone(expected_target(result))
        for token in ('12瓶', '852元'):
            self.assertIn(token, ''.join(result['reply_text'].split()))
        self.assertEqual(result['run_state'], prepared['run_state'])
        self.assertEqual(result['projection']['sales_facts'], prepared['projection']['sales_facts'])
        for field in ('purchase_package', 'accepted_package', 'quoted_package', 'link_package'):
            self.assertIsNone(result['projection'].get(field), field)
        self.assertIsNone(result['run_state']['steps'][0]['package'])
        self.assertEqual(prepared, original)
        received = self.delivered(result)
        for field in ('accepted_package', 'quoted_package', 'link_package'):
            self.assertIsNone(received['projection'][field])
        self.assertEqual(received['run_state'], self.delivered(received)['run_state'])

    def test_referral_followup_matches_the_held_target_and_answers_entry_usage(self):
        for updates in ([u('diagnosis', '医院说是胃炎'), u('disease_referral', '医院说是胃炎')],
                        [u('diagnosis', '我不知道是什么病', 'unknown'),
                         u('diagnosis_unknown', '我不知道是什么病')]):
            with self.subTest(updates=updates):
                offer = self.delivered(self.call(updates=updates))
                intro = self.call(offer, updates=[u('consultation_intent', '好的，帮我转医助预约。')])
                self.assertEqual(intro['reply_text'], '好的，我先把曹医生的介绍发您，您可以了解一下。')
                self.assertFalse(self.reply_data(self.runner)['reply_guidance']['allow_suffix'])
                self.assertEqual(expected_target(intro), 'referral_intro_ack')
                intro = self.delivered(intro)
                prepared = self.call(intro, action='prepare', updates=[
                    u('consultation_entry_request', '我想先了解问诊入口怎么用。')])
                payload = copy.deepcopy(self.payload)
                reply, runner = self.finish_prepared(payload, prepared)
                self.assertEqual(reply['projection']['stage'], 'explain_consultation_entry')
                self.assertEqual(reply['reply_text'], ENTRY_HELP)
                self.assertNotIn('我先把曹医生的介绍发您', reply['reply_text'])
                guidance = self.reply_data(runner)['reply_guidance']
                self.assertFalse(guidance['allow_suffix'])
                self.assertFalse(guidance['hook_required'])
                self.assertFalse(guidance['body_requests_response'])
                self.assertIsNone(guidance['body_question_target'])
                self.assertEqual(reply['projection']['pending_question']['target'], 'referral_intro_ack')
                self.assertEqual(guidance['mode'], 'sop_target')
                # A receipt for ENTRY_HELP records the actual operation text;
                # it must not assert that the still-pending intro question was
                # asked again by this message.
                from reception_agent import handle as production_handle
                async def no_model(*args):
                    raise AssertionError('An operation receipt must not call a model')
                receipt = self.command(reply, action='delivered')
                receipt['delivery_text'] = reply['reply_text']
                received = asyncio.run(production_handle(receipt, no_model))
                self.assertEqual(received['projection']['pending_question']['target'], 'referral_intro_ack')
                for state in received['run_state']['steps']:
                    self.assertFalse(any(
                        observation.get('action') == 'question'
                        and observation.get('source', {}).get('request_id') == reply['binding']['request_id']
                        for observation in state.get('delivery_observations', {}).values()))
                archive = self.call(received, updates=[u('referral_intro_ack', '介绍了解了')])
                self.assertEqual(expected_target(archive), 'archive_complete')
                self.assertEqual(archive['reply_text'], archive['projection']['response_text'])
                self.assertTrue(self.reply_data(self.runner)['reply_guidance']['body_requests_response'])

    def test_rewritten_reply_text_is_public_without_committing_price_facts(self):
        prepared, payload = self.price_prepared()
        _, runner = self.finish_prepared(payload, prepared)
        data = self.reply_data(runner)
        body = prepared['projection']['response_text']
        self.assertIn('852', body)
        for bad_body in ('这是修改过的介绍。' + body, body.replace('852', '1', 1)):
            with self.subTest(body=bad_body):
                text = bad_body
                self.assertIsNone(schema_for('reply', data))
                result, _ = self.finish_prepared(payload, prepared, GuidanceRunner(text=text))
                assert_public_outcome(self, result)
                self.assertEqual(result['reply_text'], text)
                self.assertEqual(result['run_state'], prepared['run_state'])
                self.assertEqual(result['projection'], prepared['projection'])
                self.assertIsNone(result['projection']['quoted_package'])
                self.assertIsNone(result['projection']['accepted_package'])

    def test_topic_question_cannot_claim_a_business_target(self):
        prepared, payload = self.price_prepared()
        _, runner = self.finish_prepared(payload, prepared)
        data = self.reply_data(runner)
        text = prepared['projection']['response_text']
        self.assertIsNone(schema_for('reply', data))
        result, _ = self.finish_prepared(payload, prepared,
                                          GuidanceRunner(text=text, asked_target='package_acceptance'))
        assert_public_outcome(self, result)
        self.assertEqual(result['reply_text'], text)
        self.assertNotIn('asked_target', result)
        self.assertEqual(result['run_state'], prepared['run_state'])
        self.assertIsNone(result['projection']['accepted_package'])

    def test_selected_package_entry_uses_existing_operation_without_an_extra_question(self):
        fixture = purchase_fixtures.ConsultationPurchaseTests()
        prepared = fixture.enter('package_choice', action='prepare')
        payload = copy.deepcopy(fixture.payload)
        result, runner = self.finish_prepared(payload, prepared)
        data = self.reply_data(runner)
        body = result['human_response']['body']
        self.assertEqual(data['reply_guidance']['mode'], 'respond')
        self.assertFalse(data['reply_guidance']['allow_suffix'])
        self.assertIsNone(data['reply_guidance']['question_target'])
        self.assertEqual(data['reply_guidance']['allowed_followups'], [])
        self.assertEqual(result['reply_text'], body)
        self.assertIsNone(expected_target(result))
        self.assertEqual(result['reply_text'].count('？'), 0)
        self.assertIsNone(schema_for('reply', data))
        self.assertIsNone(result['projection']['quoted_package'])
        self.assertIsNone(result['projection']['link_package'])

    def test_multiline_fixed_body_is_complete_and_uses_its_declared_question_once(self):
        fixture = negative_fixtures.NegativeTransitionTests()
        source = fixture.call(updates=fixture.completed_updates() + fixture.negative_updates())
        prepared = fixture.call(source, updates=[u('product_intro_request', '介绍一下这个药')], action='prepare')
        self.assertEqual(prepared['sop_id'], 'consultation_negative_feedback')
        self.assertEqual(prepared['projection']['stage'], 'product_intro')
        before = copy.deepcopy(prepared)
        result, runner = self.finish_prepared(fixture.payload, prepared)
        data = self.reply_data(runner)
        body = render_human_response('product_intro')
        self.assertIn('\n', body)
        self.assertEqual(result['human_response']['scene_id'], 'product_intro')
        self.assertEqual(result['human_response']['body'], body)
        self.assertEqual(data['reply_guidance']['fixed_body'], body)
        self.assertEqual(self.assert_single_contextual_hook(result, data), body)
        self.assertTrue(data['reply_guidance']['body_requests_response'])
        self.assertEqual(data['reply_guidance']['question_target'], 'product_ack')
        self.assertFalse(data['reply_guidance']['hook_required'])
        self.assertFalse(data['reply_guidance']['allow_suffix'])
        self.assertEqual(result['run_state'], before['run_state'])
        self.assertEqual(result['projection']['sales_facts'], before['projection']['sales_facts'])
        for field in ('purchase_package', 'accepted_package', 'quoted_package', 'link_package'):
            self.assertEqual(result['projection'].get(field), before['projection'].get(field), field)
        self.assertEqual(prepared, before)
        self.assertIsNone(schema_for('reply', data))
        self.assertEqual(public_fixture(dict(text=result['reply_text'].replace('\n\n', '\n', 1), asked_target=None)).text, (dict(text=result['reply_text'].replace('\n\n', '\n', 1), asked_target=None))["text"])

    def test_pause_stop_and_handoff_do_not_continue_the_conversation(self):
        prepared, _ = self.price_prepared()
        for control, text in (('pause', '先暂停'), ('stop', '停止回复'), ('handoff', '我要人工')):
            with self.subTest(control=control):
                result = self.call(prepared, text=text, control=control)
                data = self.reply_data(self.runner)
                self.assertEqual(data['reply_guidance']['mode'], 'closed')
                self.assertFalse(data['reply_guidance']['allow_suffix'])
                self.assertEqual(result['projection']['control'], control)
                self.assertIsNone(expected_target(result))
                self.assertFalse(has_question(result['reply_text']))
                self.assertIsNone(result['projection']['pending_action'])
                self.assertIsNone(schema_for('reply', data))
                self.assertEqual(public_fixture(dict(text=result['reply_text'] + '\n\n' + TOPIC_QUESTION, asked_target=None)).text, (dict(text=result['reply_text'] + '\n\n' + TOPIC_QUESTION, asked_target=None))["text"])

    def test_explicit_goodbye_closes_a_natural_turn_and_keeps_held_question(self):
        fixture = natural_fixtures.NaturalReceptionTests()
        saved = fixture.waiting_duration()
        for text in ('先这样吧', '今天先聊到这里，谢谢', '好的，再见'):
            with self.subTest(text=text):
                result = self.call(saved, text=text, mode='natural')
                data = self.reply_data(self.runner)
                self.assertEqual(data['reply_guidance']['mode'], 'closed')
                self.assertFalse(has_question(result['reply_text']))
                self.assertIsNone(expected_target(result))
                self.assertEqual(result['conversation_state']['held_question'], 'duration')
                self.assertEqual(result['projection']['asked'], saved['projection']['asked'])
                self.assertEqual(result['projection']['slots'], saved['projection']['slots'])

    def test_natural_question_and_short_ack_do_not_consume_a_held_target_or_quote(self):
        natural = natural_fixtures.NaturalReceptionTests()
        purchase = purchase_fixtures.ConsultationPurchaseTests()
        sources = (natural.waiting_duration(), purchase.enter('package_choice'))
        for saved in sources:
            with self.subTest(sop_id=saved['sop_id']):
                target = expected_target(saved)
                before = copy.deepcopy(saved['projection'])
                detour = self.call(saved, text='最近工作很忙', mode='natural')
                data = self.reply_data(self.runner)
                self.assertEqual(data['reply_guidance']['mode'], 'respond')
                self.assertEqual(detour['reply_text'], NATURAL_REPLY)
                self.assertIsNone(expected_target(detour))
                self.assertEqual(detour['conversation_state']['held_question'], target)
                detour = self.delivered(detour)
                ack = self.call(detour, text='可以', mode='natural')
                analysis_data = next(call[2] for call in self.runner.calls if call[0] == 'analysis')
                with self.assertRaises(ValueError):
                    schema_for('analysis', analysis_data).model_validate(dict(
                        updates=[u('quote_confirmation', '可以')], control='continue',
                        control_evidence=None, optional_question=None,
                        turn_mode='sop', turn_evidence='可以'))
                self.assertEqual(ack['conversation_state']['held_question'], target)
                self.assertEqual(ack['projection']['asked'], before['asked'])
                self.assertEqual(ack['projection']['slots'], before['slots'])
                self.assertEqual(ack['projection']['sales_facts'], before['sales_facts'])
                for field in ('accepted_package', 'quoted_package', 'link_package'):
                    self.assertEqual(ack['projection'].get(field), before.get(field), field)
                self.assertIsNone(ack['projection'].get('pending_action'))

    def test_guidance_keeps_price_and_entry_context_without_vetoing_text(self):
        sources = (self.seed_registered_state('first_use_recommendation'),
                   repurchase_fixtures.RepurchaseTests().enter())
        for source in sources:
            with self.subTest(sop_id=source['sop_id']):
                prepared = self.call(source, text='田七镇痛膏是什么？', action='prepare',
                                     updates=[u('gift_inquiry', '田七镇痛膏是什么？')])
                payload = copy.deepcopy(self.payload)
                result, runner = self.finish_prepared(payload, prepared)
                data = self.reply_data(runner)
                body = result['human_response']['body']
                self.assertEqual(prepared['projection']['stage'], 'answer_gift_introduction')
                self.assertEqual(result['human_response']['scene_id'], 'gift_intro')
                self.assertEqual(self.assert_single_contextual_hook(result, data), body)
                for suffix in ('还要支付999元，您想了解吗？',
                               '您要通过这个入口操作吗？\n' + ENTRY,
                               '您要通过这个入口查订单吗？\n' + ORDER_ENTRY):
                    with self.subTest(suffix=suffix):
                        bad = body + '\n\n' + suffix
                        self.assertIsNone(schema_for('reply', data))
                        generated, _ = self.finish_prepared(payload, prepared, GuidanceRunner(text=bad))
                        assert_public_outcome(self, generated)
                        self.assertEqual(generated['reply_text'], bad)
                        self.assertEqual(generated['projection'], prepared['projection'])
                        self.assertEqual(generated['run_state'], prepared['run_state'])

    def test_reply_claim_cannot_commit_refund_business_state(self):
        fixture = refund_fixtures.RefundReceptionTests()
        prepared = fixture.enter(action='prepare', insists=True)
        payload, before = copy.deepcopy(fixture.payload), copy.deepcopy(prepared)
        result, runner = self.finish_prepared(payload, prepared)
        data = self.reply_data(runner)
        body = prepared['projection']['response_text']
        self.assertEqual(prepared['sop_id'], 'refund_after_sales')
        self.assertIsNone(prepared['projection']['question_target'])
        self.assertEqual(contract_reply_text(result['reply_text'], data), body)
        bad = body + '\n\n这笔退款已经到账，您收到了吗？'
        self.assertIsNone(schema_for('reply', data))
        self.assertEqual(contract_reply_text(bad, data), bad)
        generated, _ = self.finish_prepared(payload, prepared, GuidanceRunner(text=bad))
        assert_public_outcome(self, generated)
        self.assertEqual(generated['reply_text'], bad)
        self.assertEqual(generated['projection'], prepared['projection'])
        self.assertEqual(generated['run_state'], prepared['run_state'])
        self.assertEqual(prepared, before)

    def example_before_history_answer(self, example):
        optional = [item for item in purchase_fixtures.ConsultationPurchaseTests().unused_updates()
                    if item['field'] in OPTIONAL]
        if example == '465':
            updates = [u('location', '腿痛'), u('duration', '一个星期了'), u('symptoms', '酸痛'),
                       u('diagnosis', '没有', 'declined'), u('medication', '没有')]
        else:
            updates = [u('location', '腰有点不舒服'), u('duration', '差不多三个月'),
                       u('symptoms', '主要是酸痛'), u('diagnosis', '医院说是腰椎间盘突出')]
        pending = self.call(updates=updates + optional)
        if example == '469':
            self.assertEqual(expected_target(pending), 'medication')
            pending = self.delivered(pending)
            pending = self.call(pending, text='一个疗程多少天？',
                                updates=[u('package_duration_inquiry', '一个疗程多少天？')])
            self.assertNotEqual(pending['projection']['slots']['medication']['status'], 'answered')
            self.assertIsNone(expected_target(pending))
            self.assertEqual(pending['conversation_state']['held_question'], 'medication')
            pending = self.delivered(pending)
            pending = self.call(pending, text='现在没有用药', updates=[u('medication', '现在没有用药')])
        self.assertEqual(expected_target(pending), 'product_history')
        return self.delivered(pending)

    def test_intake_catalog_answer_preserves_unanswered_question_until_customer_returns(self):
        source = self.delivered(self.call(updates=[u('location', '膝盖')]))
        before = copy.deepcopy(source['projection'])
        question = '这个药是吃的还是外用的？'
        answer = '这个药是口服的。'
        prepared = self.call(source, text=question, action='prepare',
                             updates=[u('dosage_form_inquiry', question)])
        payload = copy.deepcopy(self.payload)
        result, runner = self.finish_prepared(payload, prepared, GuidanceRunner(text=answer))
        self.assertEqual(result['reply_text'], answer)
        self.assertEqual(self.reply_data(runner)['conversation_mode'], 'answer')
        self.assertIsNone(expected_target(result))
        self.assertIsNone(result['projection']['pending_question'])
        self.assertEqual(result['conversation_state']['held_question'], 'duration')
        self.assertEqual(result['projection']['asked'], before['asked'])
        sent = self.delivered(result)
        self.assertEqual(sent['projection']['asked'], before['asked'])
        self.assertEqual(sent['projection']['optional_asked_count'], before['optional_asked_count'])
        self.assertEqual(self.delivered(sent)['run_state'], sent['run_state'])
        resumed = self.call(sent, text='继续刚才的问题', control='resume')
        self.assertEqual(expected_target(resumed), 'duration')
        self.assertEqual(resumed['sop_run_id'], source['sop_run_id'])
        answered = self.call(sent, text='差不多两个月', updates=[u('duration', '差不多两个月')])
        self.assertEqual(answered['projection']['slots']['duration']['value'], '差不多两个月')
        self.assertEqual(expected_target(answered), 'symptoms')

    def test_prepared_catalog_answer_keeps_business_state_when_held_metadata_changes(self):
        source = self.delivered(self.call(updates=[u('location', '膝盖')]))
        question = '一个疗程能用多少天？'
        prepared = self.call(source, text=question, action='prepare',
                             updates=[u('package_duration_inquiry', question)])
        payload = copy.deepcopy(self.payload)
        original, _ = self.finish_prepared(payload, prepared, GuidanceRunner(text='一个疗程为12天。'))
        prepared['conversation_state']['held_question'] = 'diagnosis'
        generated, _ = self.finish_prepared(payload, prepared, GuidanceRunner(text='一个疗程为12天。'))
        assert_public_outcome(self, generated)
        self.assertEqual(generated['reply_text'], '一个疗程为12天。')
        self.assertEqual(generated['run_state'], original['run_state'])
        self.assertEqual(generated['projection'], original['projection'])

    def test_catalog_answer_does_not_restore_a_goal_declined_in_the_same_turn(self):
        pending = self.call(text='没有不舒服', updates=[
            u('symptoms', '没有不舒服'), u('current_discomfort', '没有不舒服', 'declined')])
        self.assertIn(QUESTIONS['preventive_care_intent'], pending['reply_text'])
        source = self.delivered(pending)
        self.assertEqual(expected_target(source), 'preventive_care_intent')
        text = '不是想保健，我就想问问是吃的还是贴的'
        answer = self.call(source, text=text, updates=[
            u('preventive_care_intent', '不是想保健', 'declined'),
            u('dosage_form_inquiry', '是吃的还是贴的')],
            runner=GuidanceRunner(updates=[
                u('preventive_care_intent', '不是想保健', 'declined'),
                u('dosage_form_inquiry', '是吃的还是贴的')], text='这个药是口服的。'))
        self.assertIsNone(expected_target(answer))
        self.assertNotEqual(answer['conversation_state']['held_question'], 'preventive_care_intent')
        restored = self.call(self.delivered(answer), text='继续刚才的问题', control='resume')
        self.assertNotEqual(expected_target(restored), 'preventive_care_intent')
        self.assertEqual(restored['projection']['sales_facts']['preventive_care_intent']['status'], 'declined')

    def test_catalog_answer_does_not_record_an_unasked_business_target(self):
        source = self.delivered(self.call(updates=[u('location', '膝盖')]))
        question = '这个药是口服的吗？'
        prepared = self.call(source, text=question, action='prepare',
                             updates=[u('dosage_form_inquiry', question)])
        payload = copy.deepcopy(self.payload)
        generated, _ = self.finish_prepared(payload, prepared, GuidanceRunner(
            text='这个药是口服的。', asked_target=prepared['projection']['question_target']))
        assert_public_outcome(self, generated)
        self.assertNotIn('asked_target', generated)
        self.assertIsNone(expected_target(generated))
        sent = self.delivered(generated)
        self.assertEqual(sent['projection']['asked'], source['projection']['asked'])
        self.assertEqual(sent['projection']['optional_asked_count'], source['projection']['optional_asked_count'])

    def test_reported_examples_prepare_then_reply_enter_introduction_without_customer_intent(self):
        for example, answer in (('465', '没有'), ('469', '以前没有用过')):
            with self.subTest(example=example):
                pending = self.example_before_history_answer(example)
                prepared = self.call(pending, text=answer, action='prepare', updates=[
                    u('product_history', answer), u('used_before', answer, 'declined')])
                payload, snapshot = copy.deepcopy(self.payload), copy.deepcopy(prepared)
                self.assertEqual([call[0] for call in self.runner.calls], ['analysis'])
                self.assertIsNone(prepared['reply_text'])
                self.assertEqual(prepared['sop_id'], 'first_consultation_purchase')
                self.assertEqual(prepared['transition']['reason'], 'first_use_introduction')
                self.assertEqual(prepared['previous_sop_run']['projection']['outcome'],
                                 'incomplete' if example == '465' else 'complete')
                result, runner = self.finish_prepared(payload, prepared)
                data = self.reply_data(runner)
                self.assertEqual(result['projection']['stage'], 'introduce_product')
                self.assertEqual(expected_target(result), 'product_ack')
                self.assertEqual(data['reply_guidance']['question_target'], 'product_ack')
                self.assertTrue(data['reply_guidance']['body_requests_response'])
                self.assertFalse(data['reply_guidance']['allow_suffix'])
                self.assertIn('口服处方药', result['reply_text'])
                self.assertEqual(result['reply_text'], render_human_response('product_intro'))
                self.assertEqual(result['reply_text'], result['human_response']['body'])
                self.assertEqual(result['projection']['slots'],
                                 result['previous_sop_run']['projection']['slots'])
                self.assertEqual(data['reply_guidance']['mode'], 'sop_target')
                self.assertEqual(prepared, snapshot)
                for field in ('recommendation_intent', 'package_choice', 'package_acceptance',
                              'quote_confirmation', 'request_link', 'consultation_intent',
                              'order_reported', 'receipt_reported', 'usage_started'):
                    self.assertNotIn(field, result['projection']['sales_facts'], field)
                self.assertFalse(result['projection']['product_introduced'])
                for field in ('accepted_package', 'quoted_package', 'link_package'):
                    self.assertIsNone(result['projection'][field], field)
                received = self.delivered(result)
                self.assertTrue(received['projection']['product_introduced'])
                self.assertEqual(received['run_state'], self.delivered(received)['run_state'])

    def test_guidance_reaches_each_registered_reply_runner_with_native_schema(self):
        for sop_id, version in sorted(REGISTRY):
            for control, text in (('pause', '先暂停'), ('stop', '不要再联系我'), ('handoff', '我要人工')):
                for action in ('reply', 'prepare'):
                    with self.subTest(sop_id=sop_id, control=control, action=action):
                        result = self.call(self.seed_registered_state(sop_id, version),
                                           text=text, control=control, action=action)
                        runner = self.runner
                        if action == 'prepare':
                            result, runner = self.finish_prepared(self.payload, result)
                        data = self.reply_data(runner)
                        self.assertEqual(data['sop_id'], sop_id)
                        self.assertEqual(result['sop_id'], sop_id)
                        self.assertEqual(result['projection']['control'], control)
                        self.assertEqual(data['reply_guidance']['mode'], 'closed')
                        self.assertFalse(data['reply_guidance']['allow_suffix'])
                        self.assertIsNone(expected_target(result))
                        self.assertEqual(result['reply_text'], CONTROL_TEXTS[control])
                        self.assertIsNone(schema_for('reply', data))


if __name__ == '__main__':
    unittest.main()

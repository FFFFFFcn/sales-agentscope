"""Offline native SDK boundaries and source-backed receipt accounting.

No provider requests, secrets, customer writes, fallback text or timers are used.
"""
import asyncio
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agentscope.message import AssistantMsg, TextBlock, ThinkingBlock
from agentscope.sop import SOPPhase
from agentscope.state import AgentState

import reception_agent as reception
from delivery_observations import (DeliveryTrackedState, apply_observations,
                                   record_delivery, validate_observations)
from intake_sop import REGISTRY, IntakeState, OPTIONAL, advance
from repurchase_sop import CATALOG, ENTRY, RepurchaseState, RepurchaseStep
from first_use_sop import FirstUseState, FirstUseStep
from consultation_purchase_sop import PurchaseState, PurchaseStep
from moderate_feedback_sop import ModerateFeedbackState, ModerateFeedbackStep
from negative_feedback_sop import ConsultationState, ConsultationStep
from other_medication_sop import MedicationState, MedicationStep
from internet_hospital_sop import ReferralState, ReferralStep
from refund_sop import RefundState, RefundStep


GOOD_ANALYSIS = dict(updates=[], control='continue', control_evidence=None, optional_question=None)


def binding(request='r1', seq=1):
    return dict(scope='offline', conversation_id='c1', request_id=request, through_seq=seq,
                input_revision=seq, covered_customer_message_ids=[f'u{seq}'])


def command(action='reply', **overrides):
    value = dict(action=action, binding=binding(), saved=None, sop_id='first_consultation',
                 sop_version='1', has_customer_message=True,
                 context=dict(new_customer_message='请回答我的问题', prior_messages=[],
                              business_facts={}, analyses={}))
    value.update(overrides)
    return value


class PublicRunner:
    def __init__(self, text='这是模型自由生成的正文', analysis=None, state=None):
        self.text = text
        self.analysis = copy.deepcopy(GOOD_ANALYSIS) if analysis is None else analysis
        self.state = AgentState().model_dump(mode='json') if state is None else state
        self.calls = []

    async def __call__(self, stage, prompt, data, saved):
        self.calls.append((stage, prompt, copy.deepcopy(data), copy.deepcopy(saved)))
        return (self.analysis if stage == 'analysis' else self.text), copy.deepcopy(self.state)


class PlaintextReceptionTests(unittest.TestCase):
    def run_reply(self, runner, **overrides):
        return asyncio.run(reception.handle(command(**overrides), runner))

    def test_plaintext_reply_has_no_asked_target_or_structured_admission(self):
        runner = PublicRunner('没有问号，也不匹配固定话术')
        result = self.run_reply(runner)
        self.assertEqual(result['reply_text'], runner.text)
        self.assertEqual(result['reply_result_version'], 'plaintext-v1')
        self.assertNotIn('asked_target', result)
        self.assertEqual([call[0] for call in runner.calls], ['analysis', 'reply'])
        self.assertIsNone(reception.schema_for('reply', runner.calls[-1][2]))

    def test_4097_and_8001_unicode_characters_preserve_full_body(self):
        for size in (4097, 8001, 16002):
            with self.subTest(size=size):
                text = '答' * size + '🪷'
                self.assertEqual(self.run_reply(PublicRunner(text))['reply_text'], text)

    def test_unreliable_legacy_target_does_not_admit_or_reject_public_text(self):
        text = '真实公开正文'
        raw = dict(text=text, asked_target='an-unrelated-target', extra='ignored metadata')
        result = self.run_reply(PublicRunner(raw))
        self.assertEqual(result['reply_text'], text)
        self.assertEqual(result['projection']['asked'], [])
        self.assertNotIn('asked_target', result)

    def test_empty_public_output_stays_empty_without_template(self):
        for text in (None, '', '  '):
            runner = PublicRunner('unused')
            runner.text = text
            result = self.run_reply(runner)
            self.assertEqual(result['reply_text'], text)
            self.assertNotIn('fallback', result)

    def test_whole_internal_field_names_are_not_public_replies(self):
        for text in ('_text', 'response_text', 'reply_text', 'asked_target'):
            for raw in (text, reception.ModelOutput(text)):
                with self.subTest(text=text, source=type(raw).__name__):
                    result = self.run_reply(PublicRunner(raw))
                    self.assertIsNone(result['reply_text'])
                    self.assertEqual(result['reply_result_version'], 'plaintext-v1')
                    self.assertNotIn('asked_target', result)
                    error = next(e for e in result['metadata']['errors']
                                 if e['stage'] == 'reply_public_text')
                    self.assertEqual(error['code'], 'internal_field_placeholder')
                    self.assertEqual(error['field'], text)

    def test_internal_field_quotes_and_code_wrappers_are_not_public_replies(self):
        for text in (' \n_text\t', '`_text`', '```_text```', '"response_text"',
                     "'reply_text'", '“asked_target”', '‘_text’',
                     '```text\n_text\n```', '```plaintext\r\n "reply_text" \r\n```',
                     '~~~text\n`response_text`\n~~~'):
            with self.subTest(text=text):
                result = self.run_reply(PublicRunner(text))
                self.assertIsNone(result['reply_text'])
                self.assertTrue(any(e['stage'] == 'reply_public_text'
                                    and e['code'] == 'internal_field_placeholder'
                                    for e in result['metadata']['errors']))

    def test_normal_replies_mentioning_internal_fields_remain_exact(self):
        for text in ('上一条“_text”是异常内容，我重新回答您的问题。',
                     ' \n`response_text` 是内部字段名。\n ',
                     '请忽略 asked_target，恒古骨伤愈合剂是口服的。',
                     '```text\n_text 是内部字段名\n```',
                     '{"text":"客户可见正文","asked_target":null}'):
            with self.subTest(text=text):
                result = self.run_reply(PublicRunner(reception.ModelOutput(text)))
                self.assertEqual(result['reply_text'], text)
                self.assertFalse(any(e['stage'] == 'reply_public_text'
                                     for e in result['metadata']['errors']))

    def test_placeholder_preserves_raw_agent_state_and_model_errors(self):
        state = AgentState(context=[AssistantMsg('reception_reply', '_text')]).model_dump(mode='json')
        model_error = dict(stage='reply_state_save', code='synthetic_warning', message='fixture warning')
        runner = PublicRunner(reception.ModelOutput('_text', errors=[model_error]), state=state)
        result = self.run_reply(runner)
        self.assertIsNone(result['reply_text'])
        self.assertEqual(result['agent_state']['reply'], state)
        self.assertEqual(result['metadata']['agent_state']['reply'], state)
        self.assertIn(model_error, result['metadata']['errors'])
        self.assertNotIn('fallback', result)
        self.assertEqual([call[0] for call in runner.calls], ['analysis', 'reply'])

    def test_prepare_does_not_generate_and_reply_prepared_filters_only_placeholder(self):
        payload = command(action='prepare')
        prepare_runner = PublicRunner('_text')
        prepared = asyncio.run(reception.handle(payload, prepare_runner))
        self.assertEqual([call[0] for call in prepare_runner.calls], ['analysis'])
        self.assertIsNone(prepared['reply_text'])
        self.assertFalse(any(e['stage'] == 'reply_public_text' for e in prepared['metadata']['errors']))
        for text, expected in (('```text\n"_text"\n```', None),
                               ('上一条“_text”是异常内容，现已重新回复。',
                                '上一条“_text”是异常内容，现已重新回复。')):
            with self.subTest(text=text):
                runner = PublicRunner(reception.ModelOutput(text))
                result = asyncio.run(reception.handle(
                    {**payload, 'action': 'reply_prepared', 'prepared': prepared}, runner))
                self.assertEqual([call[0] for call in runner.calls], ['reply'])
                self.assertEqual(result['reply_text'], expected)
                self.assertEqual(result['reply_result_version'], 'plaintext-v1')
                self.assertEqual(result['binding'], prepared['binding'])
                self.assertNotIn('asked_target', result)

    def test_real_model_failure_is_not_replaced_by_a_reply(self):
        async def failing(stage, prompt, data, saved):
            if stage == 'reply':
                raise ConnectionError('synthetic model failure')
            return copy.deepcopy(GOOD_ANALYSIS), AgentState().model_dump(mode='json')
        with self.assertRaises(ConnectionError):
            self.run_reply(failing)

    def test_all_current_factors_and_merged_original_messages_reach_reply(self):
        data = command()['context']
        data.update(analyses={key: dict(raw_text=f'{key}本轮公开分析', value={'tag': key},
                                       projection_status='projected') for key in
                               ('basic_info', 'emotion', 'purchase_intent', 'concern', 'round_score')},
                    profile_snapshot={'location': '客户已有画像'},
                    business_facts={'trusted_price': 89},
                    unanswered_customer_messages=[dict(message_id='u1', seq=1, content='一个疗程多少钱'),
                                                  dict(message_id='u2', seq=2, content='改成两个，是给父亲用')],
                    customer_message=dict(message_id='u2', seq=2, content='改成两个，是给父亲用'))
        runner = PublicRunner()
        self.run_reply(runner, context=data)
        supplied = runner.calls[-1][2]
        for key in ('analyses', 'profile_snapshot', 'unanswered_customer_messages', 'customer_message'):
            self.assertEqual(supplied[key], data[key])
        self.assertEqual(supplied['business_facts'], data['business_facts'])
        self.assertIn('catalog', supplied)
        self.assertIn('intake_analysis', supplied)

    def test_invalid_json_analysis_is_kept_as_raw_public_fact_input(self):
        raw = '客户可能只想了解价格。{invalid-json'
        runner = PublicRunner('正常答复', analysis=raw)
        result = self.run_reply(runner)
        self.assertEqual(result['reply_text'], '正常答复')
        self.assertEqual(result['analysis_result']['raw_text'], raw)
        self.assertIsNone(result['analysis_result']['value'])
        self.assertEqual(result['analysis_result']['projection_status'], 'failed')
        self.assertEqual(runner.calls[-1][2]['intake_analysis_result']['raw_text'], raw)
        self.assertEqual(result['projection']['slots']['diagnosis']['status'], 'missing')

    def test_customer_evidence_projection_error_is_not_reclassified_as_model_failure(self):
        bad = {**GOOD_ANALYSIS, 'updates': [dict(field='diagnosis', status='answered',
                    value='确诊腰突', evidence='确诊腰突', source='current')]}
        result = self.run_reply(PublicRunner(analysis=bad))
        self.assertEqual(result['analysis_result']['projection_status'], 'failed')
        self.assertEqual(result['reply_text'], '这是模型自由生成的正文')
        self.assertEqual(result['projection']['slots']['diagnosis']['status'], 'missing')
        self.assertTrue(any(e['stage'] == 'analysis_projection' for e in result['metadata']['errors']))

    def test_bad_agent_state_is_auxiliary_for_prepare_and_reply(self):
        runner = PublicRunner(state={'context': 'corrupt-memory'})
        result = self.run_reply(runner)
        self.assertEqual(result['reply_text'], runner.text)
        self.assertTrue(any(e['stage'] in ('analysis_state', 'reply_state') for e in result['metadata']['errors']))
        self.assertEqual(result['agent_state'], {})

    def test_bad_sop_state_does_not_erase_public_body(self):
        first = self.run_reply(PublicRunner())
        first['run_state'] = {'corrupt': True}
        result = self.run_reply(PublicRunner(), saved=first, binding=binding('r2', 2))
        self.assertEqual(result['reply_text'], '这是模型自由生成的正文')
        self.assertTrue(any(e['stage'] == 'sop_projection' for e in result['metadata']['errors']))

    def test_malformed_optional_projection_and_memory_do_not_block_body(self):
        first = self.run_reply(PublicRunner())
        first.update(projection='invalid projection', agent_state=['not memory'],
                     conversation_state='invalid conversation metadata', deferred_facts='invalid queue')
        result = self.run_reply(PublicRunner('本轮继续答复'), saved=first, binding=binding('r2', 2))
        self.assertEqual(result['reply_text'], '本轮继续答复')
        self.assertTrue(result['metadata']['errors'])

    def test_prepared_source_binding_remains_mandatory(self):
        payload = command(action='prepare')
        prepared = asyncio.run(reception.handle(payload, PublicRunner()))
        prepared['prepared_binding']['conversation_id'] = 'other'
        with self.assertRaisesRegex(ValueError, 'binding mismatch'):
            asyncio.run(reception.handle({**payload, 'action': 'reply_prepared', 'prepared': prepared}, PublicRunner()))

    def test_prepared_optional_state_absent_still_generates_body(self):
        payload = command(action='prepare')
        prepared = asyncio.run(reception.handle(payload, PublicRunner(analysis='非结构化但可用公开结果')))
        prepared.pop('agent_state', None)
        result = asyncio.run(reception.handle({**payload, 'action': 'reply_prepared', 'prepared': prepared}, PublicRunner()))
        self.assertEqual(result['reply_text'], '这是模型自由生成的正文')
        self.assertEqual(result['analysis_result']['projection_status'], 'failed')

    def test_all_registered_reply_prompts_are_plaintext(self):
        for key, definition in REGISTRY.items():
            with self.subTest(sop=key):
                prompt = definition.reply_prompt or reception.REPLY_PROMPT
                self.assertNotIn('提交{text,asked_target}', prompt)
                self.assertNotIn('结构化工具', prompt)
                self.assertIn('纯文本', prompt)

    def test_native_sdk_reply_receives_no_structured_schema_and_reads_only_textblocks(self):
        supplied = []
        message = AssistantMsg('reception_reply', [ThinkingBlock(thinking='内部分析不对外'),
                                                    TextBlock(text='客户可见正文')])
        class Agent:
            def __init__(self, **kwargs):
                self.state = kwargs['state']
            async def reply(self, *args, **kwargs):
                supplied.append(kwargs)
                return message
        with patch.object(reception, 'Agent', Agent), patch.object(reception, 'api_key', return_value='synthetic-offline-key'), \
                patch.object(reception, 'DeepSeekCredential'), patch.object(reception, 'DeepSeekChatModel'):
            raw, state = asyncio.run(reception.native_runner('reply', '纯文本指令', {}, None))
        self.assertEqual(supplied, [{}])
        self.assertEqual(raw.public_text, '客户可见正文')
        self.assertNotIn('内部分析', raw.public_text)
        AgentState.model_validate(state)

    def test_native_analysis_without_structured_output_preserves_public_text(self):
        message = AssistantMsg('reception_analysis', '已生成但JSON解析失败的公开分析')
        class Agent:
            def __init__(self, **kwargs): self.state = kwargs['state']
            async def reply(self, *args, **kwargs): return message
        with patch.object(reception, 'Agent', Agent), patch.object(reception, 'api_key', return_value='synthetic-offline-key'), \
                patch.object(reception, 'DeepSeekCredential'), patch.object(reception, 'DeepSeekChatModel'):
            raw, state = asyncio.run(reception.native_runner('analysis', '分析指令',
                    dict(allowed_fields=['location'], optional_fields=[]), None))
        self.assertEqual(raw.public_text, message.get_text_content())
        self.assertIsNone(raw.value)


class ActualDeliveryTests(unittest.TestCase):
    def source(self, body, request='r1', run_id='native-run'):
        return dict(message_id='formal-m1', seq=2, content=body, request_id=request, sop_run_id=run_id,
                    binding=binding(request), delivery_receipt=dict(message_id='formal-m1', seq=2,
                                                  conversation_id='c1', scope='offline'))

    def observation(self, action='question', **kwargs):
        return dict(message_id='formal-m1', seq=2, action=action,
                    evidence=kwargs.pop('evidence', '哪里不舒服'),
                    question_target=kwargs.pop('question_target', 'location'), package_id=None, **kwargs)

    def projected(self, source, *observations):
        return validate_observations(list(observations), dict(delivered_advisor_messages=[source]), binding())

    def test_receipt_alone_never_consumes_planned_question_or_price(self):
        states = [(RepurchaseState, RepurchaseStep), (FirstUseState, FirstUseStep),
                  (PurchaseState, PurchaseStep), (ModerateFeedbackState, ModerateFeedbackStep)]
        for state_type, step_type in states:
            with self.subTest(state=state_type.__name__):
                state = state_type(pending_action=dict(stage='quote_package', package_id=CATALOG[0]['id'], request_id='r1'),
                                   pending_question=dict(target='quote_confirmation', request_id='r1'))
                payload = command(action='delivered', saved=dict(binding=binding()),
                    delivery_text='正文没有报价', delivery_receipt=dict(message_id='formal-m1'))
                step_type(payload).apply(state)
                self.assertIsNone(state.quoted_package)
                self.assertEqual(state.asked, [])
                self.assertFalse(getattr(state, 'product_introduced', False))
                self.assertIn('r1', state.deliveries)

    def test_all_native_delivery_handlers_record_actual_body_without_planned_flags(self):
        for state_type, step_type, stage, flag in (
                (ConsultationState, ConsultationStep, 'send_doctor_intro', 'doctor_intro_delivered'),
                (MedicationState, MedicationStep, 'introduce_orthopedic', 'product_overview_delivered'),
                (ReferralState, ReferralStep, 'send_booking', None),
                (RefundState, RefundStep, 'scene_1_v2', None)):
            with self.subTest(state=state_type.__name__):
                state = state_type(pending_action=dict(stage=stage, request_id='r1'))
                step_type(command(action='delivered', saved=dict(binding=binding()),
                        delivery_text='自由生成正文', delivery_receipt=dict(message_id='formal-m1'))).apply(state)
                if flag: self.assertFalse(getattr(state, flag))
                if isinstance(state, ReferralState): self.assertEqual(state.delivered_stages, [])
                if isinstance(state, RefundState): self.assertEqual(state.completed_nodes, [])
                self.assertEqual(state.delivered_texts['r1'], '自由生成正文')

    def test_actual_observation_advances_question_budget_once(self):
        source = self.source('请问活动是否受影响？')
        observations, errors = self.projected(source, self.observation(evidence='活动是否受影响', question_target='mobility'))
        self.assertEqual(errors, [])
        state = IntakeState(pending_question=dict(target='mobility', request_id='r1'))
        apply_observations(state, observations, 'native-run', OPTIONAL)
        apply_observations(state, observations, 'native-run', OPTIONAL)
        self.assertEqual(state.asked, ['mobility'])
        self.assertEqual(state.optional_asked_count, 1)
        self.assertIsNone(state.pending_question)
        self.assertEqual(len(state.delivery_observations), 1)

    def test_no_receipt_draft_or_cross_conversation_cannot_advance(self):
        for change in ('no-receipt', 'suggested', 'wrong-conversation', 'foreign-message', 'wrong-evidence'):
            source = self.source('哪里不舒服？')
            observation = self.observation()
            if change == 'no-receipt': source.pop('delivery_receipt')
            elif change == 'suggested': source['status'] = 'suggested'
            elif change == 'wrong-conversation': source['delivery_receipt']['conversation_id'] = 'other'
            elif change == 'foreign-message': observation['message_id'] = 'not-formal'
            elif change == 'wrong-evidence': observation['evidence'] = '不在正文的内容'
            observations, errors = self.projected(source, observation)
            state = IntakeState()
            apply_observations(state, observations, 'native-run', OPTIONAL)
            self.assertEqual(state.asked, [], change)
            self.assertTrue(errors, change)

    def test_previous_sop_receipt_cannot_advance_current_sop(self):
        source = self.source('哪里不舒服？', run_id='old-run')
        observations, errors = self.projected(source, self.observation())
        state = IntakeState()
        apply_observations(state, observations, 'new-run', OPTIONAL)
        self.assertEqual(state.asked, [])
        self.assertEqual(state.delivery_observations, {})

    def test_advisor_words_cannot_become_customer_diagnosis(self):
        source = self.source('医生说腰突？')
        analysis = {**GOOD_ANALYSIS, 'updates': [dict(field='diagnosis', status='answered',
                    value='腰突', evidence='腰突', source='advisor:formal-m1')],
                    'delivery_observations': [self.observation(evidence='医生说腰突', question_target='diagnosis')]}
        runner = PublicRunner(analysis=analysis)
        result = asyncio.run(reception.handle(command(context=dict(new_customer_message='我不清楚',
                    prior_messages=[], delivered_advisor_messages=[source], analyses={})), runner))
        self.assertEqual(result['projection']['slots']['diagnosis']['status'], 'missing')
        self.assertEqual(result['reply_text'], runner.text)
        self.assertEqual(result['analysis_result']['projection_status'], 'failed')

    def test_native_following_round_applies_receipt_observation_before_current_projection(self):
        first = asyncio.run(reception.handle(command(), PublicRunner('哪里不舒服？')))
        delivered = asyncio.run(reception.handle(command(action='delivered', saved=first,
                delivery_text=first['reply_text'], delivery_receipt=dict(message_id='formal-m1', seq=2)), PublicRunner()))
        self.assertEqual(delivered['projection']['asked'], [])
        source = self.source(first['reply_text'], run_id=first['sop_run_id'])
        analysis = {**GOOD_ANALYSIS, 'delivery_observations': [self.observation()]}
        second = asyncio.run(reception.handle(command(saved=delivered, binding=binding('r2', 3),
                    context=dict(new_customer_message='先聊别的', prior_messages=[],
                                 delivered_advisor_messages=[source], analyses={})), PublicRunner(analysis=analysis)))
        self.assertEqual(second['sop_run_id'], first['sop_run_id'])
        self.assertEqual(second['projection']['asked'], ['location'])
        self.assertEqual(second['projection']['question_target'], 'duration')

    def test_actual_quote_observation_confirms_only_delivered_package(self):
        package = CATALOG[0]
        body = f"{package['bottles']}瓶，套餐价{package['total']}元。"
        source = self.source(body)
        observation = dict(message_id=source['message_id'], seq=2, action='quote_package',
                           evidence=body, question_target=None, package_id=package['id'])
        observations, errors = self.projected(source, observation)
        self.assertEqual(errors, [])
        state = RepurchaseState(package=copy.deepcopy(package))
        apply_observations(state, observations, 'native-run')
        self.assertEqual(state.quoted_package, package['id'])
        self.assertIsNone(state.accepted_package)
        self.assertIsNone(state.link_package)

    def test_actual_topic_scope_is_cleared_by_a_new_formal_question(self):
        from reception_agent import observed_reply_guidance
        source = self.source('费用可以按页面了解。')
        topic = dict(message_id=source['message_id'], seq=2, action='topic_reply', evidence=source['content'])
        observations, errors = self.projected(source, topic)
        self.assertEqual(errors, [])
        guidance = observed_reply_guidance(dict(delivered_advisor_messages=[source]), observations)
        self.assertEqual(guidance['basis'], 'formal_delivery_observation')
        next_source = dict(source, message_id='formal-m2', seq=3, content='请问哪里不舒服？',
                           delivery_receipt=dict(message_id='formal-m2', seq=3))
        current, errors = validate_observations([dict(message_id='formal-m2', seq=3, action='question',
                        question_target='location', evidence='哪里不舒服')],
                        dict(delivered_advisor_messages=[source, next_source]), binding('r2', 4))
        self.assertEqual(errors, [])
        current_guidance = observed_reply_guidance(
            dict(delivered_advisor_messages=[source, next_source]), current,
            dict(reply_guidance=guidance))
        self.assertEqual(current_guidance['mode'], 'sop_target')
        self.assertEqual(current_guidance['asked_target'], 'location')
        self.assertEqual(current_guidance['delivery_receipt'], next_source['delivery_receipt'])
        self.assertEqual(current_guidance['question_text'], next_source['content'])
        self.assertNotEqual(current_guidance, guidance)

    def test_invalid_delivery_observation_does_not_discard_customer_facts_or_reply(self):
        analysis = {**GOOD_ANALYSIS, 'updates': [dict(field='location', status='answered',
                        value='膝盖', evidence='膝盖', source='current')],
                    'delivery_observations': [{**self.observation(), 'message_id': 'missing'}]}
        # Explicit construction avoids accidental overriding of source message identity.
        analysis['delivery_observations'] = [{**self.observation(), 'message_id': 'missing'}]
        result = asyncio.run(reception.handle(command(context=dict(new_customer_message='膝盖疼',
                    prior_messages=[], analyses={})), PublicRunner(analysis=analysis)))
        self.assertEqual(result['projection']['slots']['location']['value'], '膝盖')
        self.assertEqual(result['reply_text'], '这是模型自由生成的正文')
        self.assertTrue(any(e['stage'] == 'delivery_observations' for e in result['metadata']['errors']))


if __name__ == '__main__':
    unittest.main()

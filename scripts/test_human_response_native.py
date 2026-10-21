"""Exercise the production renderer boundary without a model or customer API."""
import asyncio
import copy
import unittest
from unittest.mock import patch

from agentscope.message import AssistantMsg
from agentscope.state import AgentState

import reception_agent as reception
from conversation_policy import bind_short_confirmation, observed_question_target
from human_response_templates import render_human_response


class NativeHumanResponseTests(unittest.TestCase):
    def test_source_question_is_returned_exactly_without_calling_model(self):
        body = render_human_response('explore_needs')
        data = dict(specified_reply=dict(body=body), reply_guidance=dict(allow_suffix=False))
        with patch.object(reception, 'api_key', side_effect=AssertionError('No model required')), \
                patch.object(reception, 'Agent', side_effect=AssertionError('No model required')):
            raw, state = asyncio.run(reception.native_runner('reply', 'unused', data, None))
        self.assertEqual(raw.public_text, body)
        AgentState.model_validate(state)

    def test_model_only_writes_hook_and_source_body_is_preserved(self):
        body = render_human_response('efficacy_answer')
        hook = '这个药的服用安排，您了解过吗？'
        supplied = []

        class HookAgent:
            def __init__(self, **kwargs):
                self.state = kwargs['state']
                supplied.append(kwargs['system_prompt'])

            async def reply(self, *args, **kwargs):
                return AssistantMsg('reception_reply', hook)

        data = dict(specified_reply=dict(body=body), reply_guidance=dict(allow_suffix=True))
        with patch.object(reception, 'Agent', HookAgent), \
                patch.object(reception, 'api_key', return_value='synthetic-offline-key'), \
                patch.object(reception, 'DeepSeekCredential'), patch.object(reception, 'DeepSeekChatModel'):
            raw, state = asyncio.run(reception.native_runner('reply', 'old reply prompt', data, None))
        self.assertEqual(raw.public_text, body + '\n\n' + hook)
        self.assertEqual(raw.public_text.count(body), 1)
        self.assertIn('只输出一句钩子', supplied[0])
        self.assertNotIn('old reply prompt', supplied[0])
        AgentState.model_validate(state)

    def test_empty_hook_cannot_remove_the_supplied_body(self):
        body = render_human_response('efficacy_answer')

        class EmptyHookAgent:
            def __init__(self, **kwargs):
                self.state = kwargs['state']

            async def reply(self, *args, **kwargs):
                return AssistantMsg('reception_reply', '')

        data = dict(specified_reply=dict(body=body), reply_guidance=dict(allow_suffix=True))
        with patch.object(reception, 'Agent', EmptyHookAgent), \
                patch.object(reception, 'api_key', return_value='synthetic-offline-key'), \
                patch.object(reception, 'DeepSeekCredential'), patch.object(reception, 'DeepSeekChatModel'):
            raw, _ = asyncio.run(reception.native_runner('reply', 'old reply prompt', data, None))
        self.assertEqual(raw.public_text, body)

    def contextual_reply(self, candidate):
        body = render_human_response('product_intro_confirmation')
        captured = []

        class ContextAgent:
            def __init__(self, **kwargs):
                self.state = kwargs['state']
                captured.append(kwargs['system_prompt'])

            async def reply(self, *args, **kwargs):
                return AssistantMsg('reception_reply', candidate)

        data = dict(new_customer_message='里面有人参吗？',
                    specified_reply=dict(body=body, contextual_opening=True),
                    reply_guidance=dict(fixed_body=body, allow_suffix=True))
        with patch.object(reception, 'Agent', ContextAgent), \
                patch.object(reception, 'api_key', return_value='synthetic-offline-key'), \
                patch.object(reception, 'DeepSeekCredential'), patch.object(reception, 'DeepSeekChatModel'):
            raw, state = asyncio.run(reception.native_runner('reply', 'unused', data, None))
        AgentState.model_validate(state)
        return raw.public_text, body, captured[0]

    def test_context_can_answer_directly_without_an_affirmative_opening(self):
        body = render_human_response('product_intro_confirmation')
        hook = '您还想了解这个药的哪些信息？'
        actual, _, prompt = self.contextual_reply(body + '\n\n' + hook)
        self.assertEqual(actual, body + '\n\n' + hook)
        self.assertIn('直接从正文开始', prompt)
        self.assertIn('不随机轮换', prompt)

    def test_grounded_confirmation_can_keep_a_brief_natural_opening(self):
        body = render_human_response('product_intro_confirmation')
        for opening in ('是的，', '对的，', '是的哈，'):
            with self.subTest(opening=opening):
                actual, _, _ = self.contextual_reply(opening + body)
                self.assertEqual(actual, opening + body)

    def test_contextual_opening_cannot_add_personal_medical_claims(self):
        body = render_human_response('product_intro_confirmation')
        actual, _, _ = self.contextual_reply('您肯定能吃，也肯定有效。' + body)
        self.assertEqual(actual, body)

    def test_missing_or_rewritten_facts_fall_back_to_the_complete_body(self):
        actual, body, _ = self.contextual_reply('是的哈，这个药只由三七组成。')
        self.assertEqual(actual, body)
        self.assertNotIn('是的哈', actual)

    def test_contextual_hook_cannot_repeat_the_complete_formula_body(self):
        body = render_human_response('product_intro_confirmation')
        hook = '您还想了解什么？'
        actual, _, _ = self.contextual_reply(body + '\n\n' + body + hook)
        self.assertEqual(actual, body + '\n\n' + hook)

    def test_self_contained_formula_answer_needs_no_extra_model_call(self):
        body = render_human_response('product_intro_confirmation')
        data = dict(specified_reply=dict(body=body, contextual_opening=True),
                    reply_guidance=dict(fixed_body=body, allow_suffix=False))
        with patch.object(reception, 'Agent', side_effect=AssertionError('No model required')):
            raw, _ = asyncio.run(reception.native_runner('reply', 'unused', data, None))
        self.assertEqual(raw.public_text, body)

    def test_required_hook_uses_an_existing_allowed_followup_when_model_only_echoes_body(self):
        body = render_human_response('product_intro_confirmation')
        hook = '您想先了解一下这个药的服用安排吗？'

        class EchoAgent:
            def __init__(self, **kwargs):
                self.state = kwargs['state']

            async def reply(self, *args, **kwargs):
                return AssistantMsg('reception_reply', body)

        data = dict(specified_reply=dict(body=body, contextual_opening=False),
                    reply_guidance=dict(fixed_body=body, allow_suffix=True,
                                        hook_required=True, allowed_followups=[hook]))
        with patch.object(reception, 'Agent', EchoAgent), \
                patch.object(reception, 'api_key', return_value='synthetic-offline-key'), \
                patch.object(reception, 'DeepSeekCredential'), patch.object(reception, 'DeepSeekChatModel'):
            raw, _ = asyncio.run(reception.native_runner('reply', 'unused', data, None))
        self.assertEqual(raw.public_text, body + '\n\n' + hook)

    def saved(self, target='quote_confirmation'):
        return dict(binding=dict(request_id='new-unsent-draft'), run_state=dict(steps=[dict(
            delivery_observations={'q': dict(message_id='sent-1', seq=2, action='question',
                question_target=target, delivery_receipt=dict(message_id='sent-1', seq=2))})]))

    def test_unsent_draft_keeps_last_actual_question(self):
        self.assertEqual(observed_question_target(self.saved()), 'quote_confirmation')

    def test_later_actual_topic_supersedes_an_old_question(self):
        saved = self.saved()
        saved['run_state']['steps'][0]['delivery_observations']['topic'] = dict(
            message_id='sent-2', seq=4, action='topic_reply',
            delivery_receipt=dict(message_id='sent-2', seq=4))
        self.assertIsNone(observed_question_target(saved))

    def test_short_yes_cannot_become_acceptance_of_an_older_package(self):
        analysis = dict(control='continue', updates=[dict(field='package_acceptance',
            status='answered', value='好', evidence='好', source='current')])
        bind_short_confirmation(analysis, dict(new_customer_message='好'), self.saved('product_ack'))
        self.assertEqual([u['field'] for u in analysis['updates']], ['product_ack'])
        self.assertEqual(analysis['updates'][0]['evidence'], '好')

    def test_non_confirmation_answers_are_not_invented(self):
        for text in ('不知道', '不想说', '谢谢'):
            with self.subTest(text=text):
                analysis = dict(control='continue', updates=[])
                before = copy.deepcopy(analysis)
                bind_short_confirmation(analysis, dict(new_customer_message=text), self.saved())
                self.assertEqual(analysis, before)


if __name__ == '__main__':
    unittest.main()

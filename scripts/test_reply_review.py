"""Offline review decisions, lifecycle boundaries and the optional integration."""
import asyncio
import copy
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agentscope.message import AssistantMsg, TextBlock, ThinkingBlock, UserMsg
from agentscope.model import DeepSeekChatModel
from agentscope.state import AgentState

import reception_agent as reception
import reply_review as review
from test_plaintext_reception import PublicRunner, command
from reception_diagnostics import Trace


def natural_command(action='reply'):
    return command(action=action, context=dict(new_customer_message='今天挺累的', prior_messages=[],
                                               business_facts={}, analyses={}))


def natural_runner(text='原始正文', state=None):
    return PublicRunner(text, state=state, analysis=dict(updates=[], control='continue',
                        control_evidence=None, optional_question=None,
                        turn_mode='natural', turn_evidence='今天挺累的'))


class ReviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.config = patch.object(review, 'load_settings', return_value=review.Settings(True, 'test'))
        self.config.start()
        self.addCleanup(self.config.stop)
        self.calls = []
        self.response = dict(decision='pass', reason='已经回应本轮问题', text=None)

    async def reviewer(self, prompt, data):
        self.calls.append((prompt, copy.deepcopy(data)))
        return json.dumps(self.response, ensure_ascii=False)

    async def run_review(self, text='原始正文', data=None, state=None, **overrides):
        return await review.finalize_reply(text, data or {}, state, binding={'request_id': 'r1'},
                                           api_key=lambda: self.fail('offline tests must not load credentials'),
                                           reviewer=overrides.pop('reviewer', self.reviewer), **overrides)

    async def test_disabled_means_no_review_call_and_exact_original_state(self):
        with patch.object(review, 'load_settings', return_value=review.Settings(False, 'config')):
            state = {'original': True}
            result = await self.run_review(' 原文\n\n🪷 ', state=state)
        self.assertEqual(result.text, ' 原文\n\n🪷 ')
        self.assertIs(result.state, state)
        self.assertEqual(result.metadata['status'], 'disabled')
        self.assertEqual(self.calls, [])

    async def test_pass_uses_exact_original_even_if_model_echoes_different_text(self):
        self.response['text'] = '模型误改的回显'
        original = ' 原样放行\n\nhttps://example.test/?x=1&m=\n🪷 '
        result = await self.run_review(original)
        self.assertEqual(result.text, original)
        self.assertEqual(result.metadata['status'], 'passed')
        self.assertNotIn('original_text', result.metadata)

    async def test_rewrite_is_the_final_text_and_original_is_available_for_comparison(self):
        self.response = dict(decision='rewrite', reason='删除重复提问', text='膝盖疼多久了？')
        result = await self.run_review('膝盖疼是吗？您哪里不舒服？')
        self.assertEqual(result.text, self.response['text'])
        self.assertEqual(result.metadata['original_text'], '膝盖疼是吗？您哪里不舒服？')
        self.assertEqual(result.metadata['status'], 'rewritten')
        self.assertEqual(result.metadata['model'], 'deepseek-flash')
        self.assertEqual(result.metadata['temperature'], 1.0)

    async def test_full_current_context_and_binding_are_isolated_copies(self):
        context = dict(new_customer_message='更正，是右膝',
                       prior_messages=[dict(role='user', content='左膝疼')],
                       unanswered_customer_messages=[dict(message_id='u2', content='还有多久发货？')],
                       interrupted_customer_messages=[dict(message_id='u1', content='膝盖疼')],
                       profile_snapshot={'age': 60}, analyses={'emotion': {'value': '焦虑'}},
                       reply_guidance={'question_target': None}, catalog={'test': '原有商品资料'})
        original = copy.deepcopy(context)
        await self.run_review(data=context, style_prompt='表达规则')
        prompt, data = self.calls[0]
        self.assertEqual(data['context'], original)
        self.assertEqual(data['binding'], {'request_id': 'r1'})
        self.assertEqual(data['candidate_reply'], '原始正文')
        self.assertIn('表达规则', prompt)
        data['context']['prior_messages'].clear()
        self.assertEqual(context, original)

    async def test_empty_original_is_not_replaced_by_review(self):
        for text in (None, '', ' \n '):
            with self.subTest(text=text):
                result = await self.run_review(text)
                self.assertEqual(result.text, text)
                self.assertEqual(result.metadata['status'], 'skipped_empty')
        self.assertEqual(self.calls, [])

    async def test_fixed_body_only_has_no_editable_suffix(self):
        result = await self.run_review('指定全文\n第二行', data={'specified_reply': {'body': '指定全文\n第二行'}})
        self.assertEqual(result.text, '指定全文\n第二行')
        self.assertEqual(result.metadata['status'], 'skipped_fixed_body')
        self.assertEqual(self.calls, [])

    async def test_fixed_prefix_is_preserved_while_suffix_can_be_rewritten(self):
        prefix = '指定正文\nhttps://example.test/?p=1&m='
        self.response = dict(decision='rewrite', text=prefix + '\n\n现在方便提供手机号吗？')
        result = await self.run_review(prefix + '\n\n您的手机号码是多少，手机号呢？',
                                       data={'specified_reply': {'body': prefix}})
        self.assertEqual(result.text, self.response['text'])
        self.assertEqual(self.calls[0][1]['protected_prefix'], prefix)
        self.response['text'] = '误改指定正文'
        result = await self.run_review(prefix + '\n\n原引导',
                                       data={'specified_reply': {'body': prefix}})
        self.assertEqual(result.text, prefix + '\n\n原引导')
        self.assertEqual(result.metadata['status'], 'fallback')

    async def test_guidance_fixed_body_covers_refund_control_and_usage_guide(self):
        for scene in ('refund_after_sales', 'pause', 'stop', 'handoff', 'usage_guide'):
            for candidate in ('固定全文', '前缀说明\n固定全文', '固定全文\n\n额外一句'):
                with self.subTest(scene=scene, candidate=candidate):
                    result = await self.run_review(candidate, data={
                        'sop_id': scene, 'reply_guidance': {'fixed_body': '固定全文', 'allow_suffix': False}})
                    self.assertEqual(result.text, candidate)
                    self.assertEqual(result.metadata['status'], 'skipped_fixed_body')
        self.assertEqual(self.calls, [])
        self.response = dict(decision='rewrite', text='固定全文\n\n调整后的引导')
        result = await self.run_review('固定全文\n\n重复提问', data={
            'reply_guidance': {'fixed_body': '固定全文', 'allow_suffix': True}})
        self.assertEqual(result.text, self.response['text'])
        self.assertEqual(self.calls[-1][1]['protected_prefix'], '固定全文')

    async def test_contextual_opening_keeps_suffix_review_and_protects_formula_facts(self):
        from human_response_templates import render_human_response
        from reply_guidance import contract_reply_text
        body = render_human_response('product_intro_confirmation')
        prefix = '是的，' + body
        data = dict(specified_reply=dict(body=body, contextual_opening=True),
                    reply_guidance=dict(fixed_body=body, allow_suffix=True))
        original = prefix + '\n\n您哪里不舒服？'
        self.response = dict(decision='rewrite', text=prefix + '\n\n您还想了解什么？')
        result = await self.run_review(original, data=data)
        self.assertEqual(result.metadata['status'], 'rewritten')
        self.assertEqual(self.calls[-1][1]['protected_prefix'], prefix)
        self.assertEqual(result.text, self.response['text'])
        self.assertEqual(contract_reply_text(result.text, data), body)
        self.response['text'] = '是的，这个药只有三七。\n\n您还想了解什么？'
        result = await self.run_review(original, data=data)
        self.assertEqual(result.text, original)
        self.assertEqual(result.metadata['status'], 'fallback')

    async def test_invalid_or_empty_rewrite_retains_original(self):
        invalid = [None, '', 'review prose', '[]', '{}',
                   '{"decision":"reject"}', '{"decision":"rewrite","text":"  "}',
                   '{"decision":"rewrite","text":"_text"}',
                   '{"decision":"rewrite","text":null}']
        for raw in invalid:
            async def invalid_reviewer(prompt, data, value=raw):
                return value
            with self.subTest(raw=raw):
                result = await self.run_review(reviewer=invalid_reviewer)
                self.assertEqual(result.text, '原始正文')
                self.assertEqual(result.metadata['status'], 'fallback')

    async def test_provider_exception_retains_original_without_retry(self):
        calls = []
        async def failing(prompt, data):
            calls.append(True)
            raise ConnectionError('synthetic error')
        result = await self.run_review(reviewer=failing)
        self.assertEqual(result.text, '原始正文')
        self.assertEqual(result.metadata['error_type'], 'ConnectionError')
        self.assertEqual(len(calls), 1)

    async def test_timeout_cancels_review_and_preserves_original(self):
        cleaned = asyncio.Event()
        async def slow(prompt, data):
            try:
                await asyncio.Event().wait()
            finally:
                cleaned.set()
        with patch.object(review, 'TIMEOUT_SECONDS', 0.01):
            result = await self.run_review(reviewer=slow)
        self.assertEqual(result.text, '原始正文')
        self.assertEqual(result.metadata['status'], 'fallback')
        self.assertEqual(result.metadata['error_type'], 'TimeoutError')
        self.assertTrue(cleaned.is_set())

    async def test_customer_interrupt_propagates_instead_of_releasing_old_reply(self):
        started, cleaned = asyncio.Event(), asyncio.Event()
        async def slow(prompt, data):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaned.set()
        task = asyncio.create_task(self.run_review(reviewer=slow))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(cleaned.is_set())

    async def test_rewrite_updates_current_assistant_memory_only(self):
        state = AgentState(context=[UserMsg('customer', '原始问题'),
                                    AssistantMsg('reception_reply', '早先的正式回复'),
                                    UserMsg('customer', '本轮问题'),
                                    AssistantMsg('reception_reply', [ThinkingBlock(thinking='私有推理'),
                                                                   TextBlock(text='原始正文')])])
        original = state.model_dump(mode='json')
        self.response = dict(decision='rewrite', text='修改后的正文')
        result = await self.run_review(state=original)
        restored = AgentState.model_validate(result.state)
        self.assertEqual(restored.context[-1].get_text_content(), '修改后的正文')
        self.assertEqual(restored.context[1].get_text_content(), '早先的正式回复')
        self.assertEqual(original, state.model_dump(mode='json'))
        self.assertEqual(restored.context[-1].content[0].type, 'thinking')

    async def test_suffix_memory_becomes_complete_final_reply(self):
        state = AgentState(context=[AssistantMsg('reception_reply', '重复的引导')]).model_dump(mode='json')
        self.response = dict(decision='rewrite', text='固定全文\n\n调整后的引导')
        result = await self.run_review('固定全文\n\n重复的引导',
                                       data={'specified_reply': {'body': '固定全文'}}, state=state)
        restored = AgentState.model_validate(result.state)
        self.assertEqual(restored.context[-1].get_text_content(), self.response['text'])

    async def test_invalid_optional_state_does_not_undo_rewrite(self):
        self.response = dict(decision='rewrite', text='最终正文')
        result = await self.run_review(state={'context': 'invalid'})
        self.assertEqual(result.text, '最终正文')
        self.assertEqual(result.metadata['status'], 'rewritten')
        self.assertIn('state_error', result.metadata)

    async def test_handle_reply_and_reply_prepared_return_final_text_without_state_mutation(self):
        self.response = dict(decision='rewrite', text='按本轮上下文调整的最终正文')
        payload = natural_command()
        runner = natural_runner()
        original = await reception.handle(payload, runner)
        result = await reception.handle(payload, natural_runner(), reviewer=self.reviewer)
        self.assertEqual(result['reply_text'], self.response['text'])
        for key in ('binding', 'projection', 'run_state', 'analysis', 'conversation_state'):
            if key in original:
                # Native run identifiers are generated per invocation.
                if key == 'run_state':
                    continue
                self.assertEqual(result[key], original[key], key)
        self.assertEqual(result['metadata']['reply_review']['status'], 'rewritten')
        prepared = await reception.handle(natural_command(action='prepare'), natural_runner())
        calls_before = len(self.calls)
        result = await reception.handle({**payload, 'action': 'reply_prepared', 'prepared': prepared},
                                        natural_runner(), reviewer=self.reviewer)
        self.assertEqual(len(self.calls), calls_before + 1)
        self.assertEqual(result['reply_text'], self.response['text'])
        self.assertEqual(result['binding'], prepared['binding'])
        self.assertEqual(result['run_state'], prepared['run_state'])
        self.assertNotIn('reply_review', prepared['metadata'])

    async def test_handle_disabled_and_failed_review_remain_plaintext(self):
        payload = natural_command()
        with patch.object(review, 'load_settings', return_value=review.Settings(False, 'config')):
            result = await reception.handle(payload, natural_runner(), reviewer=self.reviewer)
        self.assertEqual(result['reply_text'], '原始正文')
        self.assertEqual(self.calls, [])
        self.response = {'decision': 'rewrite', 'text': ''}
        result = await reception.handle(payload, natural_runner(), reviewer=self.reviewer)
        self.assertEqual(result['reply_text'], '原始正文')
        self.assertEqual(result['metadata']['reply_review']['status'], 'fallback')
        self.assertEqual(result['reply_result_version'], 'plaintext-v1')

    async def test_production_runner_uses_review_automatically(self):
        runner = natural_runner()
        with patch.object(reception, 'native_runner', runner), \
                patch.object(review, 'native_review', return_value=json.dumps(
                    dict(decision='rewrite', text='自动接入后的最终正文'))) as native:
            result = await reception.handle(natural_command())
        self.assertEqual(result['reply_text'], '自动接入后的最终正文')
        self.assertEqual(result['metadata']['reply_review']['status'], 'rewritten')
        self.assertEqual(native.await_count, 1)
        self.assertEqual([call[0] for call in runner.calls], ['analysis', 'reply'])

    async def test_rewrite_cannot_release_a_wrapped_internal_placeholder(self):
        for value in ('`_text`', '"reply_text"', '```json\n"response_text"\n```'):
            self.response = dict(decision='rewrite', text=value)
            runner = natural_runner(state=AgentState(context=[
                AssistantMsg('reception_reply', '原始正文')]).model_dump(mode='json'))
            result = await reception.handle(natural_command(), runner, reviewer=self.reviewer)
            self.assertEqual(result['reply_text'], '原始正文')
            self.assertEqual(result['agent_state']['natural_reply'], runner.state)
            self.assertEqual(result['metadata']['reply_review']['status'], 'fallback')

    async def test_returned_model_error_has_failed_model_lifecycle(self):
        supplied = SimpleNamespace(error=object(), finished_reason='error')
        class Agent:
            def __init__(self, **kwargs): pass
            async def reply(self, *args, **kwargs): return supplied
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'events.jsonl'
            with patch('agentscope.agent.Agent', Agent), patch('agentscope.credential.DeepSeekCredential'), \
                    patch('agentscope.model.DeepSeekChatModel'):
                with self.assertRaises(RuntimeError):
                    await review.native_review('指令', {}, api_key=lambda: 'offline-key', trace=Trace(path))
            events = [json.loads(line)['event'] for line in path.read_text().splitlines()]
        self.assertEqual(events, ['stage_started', 'stage_failed'])

    async def test_native_model_is_flash_temperature_one_without_thinking_or_history(self):
        supplied = []
        states = []
        response = AssistantMsg('reception_reply_review', [ThinkingBlock(thinking='私有推理'),
                                TextBlock(text='{"decision":"pass","text":null}')],
                                finished_reason='completed')
        class Agent:
            def __init__(self, **kwargs):
                states.append(kwargs['state'])
                self.state = kwargs['state']
            async def reply(self, message, **kwargs):
                supplied.append(kwargs)
                return response
        parameters = DeepSeekChatModel.Parameters
        with patch('agentscope.agent.Agent', Agent), patch('agentscope.credential.DeepSeekCredential'), \
                patch('agentscope.model.DeepSeekChatModel') as model:
            model.Parameters = parameters
            for _ in range(2):
                raw = await review.native_review('指令', {}, api_key=lambda: 'offline-key')
                self.assertEqual(raw, '{"decision":"pass","text":null}')
            kwargs = model.call_args.kwargs
        self.assertEqual(kwargs['model'], 'deepseek-flash')
        self.assertEqual(kwargs['parameters'].temperature, 1.0)
        self.assertFalse(kwargs['parameters'].thinking_enable)
        self.assertEqual(kwargs['max_retries'], 0)
        self.assertEqual(supplied, [{}, {}])
        self.assertIsNot(states[0], states[1])
        self.assertEqual(states[0].context, [])


class SettingsTests(unittest.TestCase):
    def test_cli_can_disable_enable_and_read_back_status(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict('os.environ', {}, clear=True):
            with patch.object(review, 'CONFIG_PATH', Path(folder) / 'review.json'):
                for flag, expected in (('--disable', False), ('--enable', True), ('--status', True)):
                    output = io.StringIO()
                    with patch('sys.argv', ['reply_review.py', flag]), patch('sys.stdout', output):
                        review.main()
                    self.assertEqual(json.loads(output.getvalue())['enabled'], expected)
                    self.assertEqual(review.load_settings().enabled, expected)

    def test_file_switch_is_read_live_and_removal_disables(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'reply-review.json'
            self.assertFalse(review.load_settings(path, {}).enabled)
            review.set_enabled(True, path)
            self.assertTrue(review.load_settings(path, {}).enabled)
            review.set_enabled(False, path)
            self.assertFalse(review.load_settings(path, {}).enabled)
            path.unlink()
            self.assertEqual(review.load_settings(path, {}).source, 'missing_config')

    def test_environment_override_and_invalid_config_are_explicit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'reply-review.json'
            review.set_enabled(True, path)
            self.assertFalse(review.load_settings(path, {review.ENABLED_ENV: '0'}).enabled)
            review.set_enabled(False, path)
            self.assertTrue(review.load_settings(path, {review.ENABLED_ENV: '1'}).enabled)
            self.assertEqual(review.load_settings(path, {review.ENABLED_ENV: 'typo'}).source,
                             'invalid_environment')
            for content in ('{', '[]', '{"enabled":"true"}', '{"enabled":1}'):
                path.write_text(content)
                self.assertEqual(review.load_settings(path, {}).source, 'invalid_config')


if __name__ == '__main__':
    unittest.main()

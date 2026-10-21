"""Native refund reducer contracts, with customer-only evidence and no business IO."""
import asyncio
import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest
from unittest.mock import Mock, patch

from agentscope.sop import SOPRunState
from agentscope.state import AgentState
from intake_sop import REGISTRY, advance
from reception_agent import handle
from reception_test_support import observed_delivery
from refund_sop import (SOP_ID, SCRIPTS, QUESTIONS, eligible, is_refund_request,
                        actual_question, project, validate_reply)


def u(field, value, status='answered', source='current'):
    return dict(field=field, value=value, evidence=value, status=status, source=source)


class RefundTests(unittest.TestCase):
    def call(self, saved=None, updates=(), control='continue', inherited=None,
             action='advance', output=True, **kwargs):
        self.seq = getattr(self, 'seq', 0) + (action != 'delivered')
        binding = (copy.deepcopy(saved['binding']) if action == 'delivered' else
                   dict(scope='synthetic-refund', conversation_id='refund-1',
                        request_id=f'refund-{self.seq}', through_seq=self.seq))
        payload = dict(action=action, sop_id=SOP_ID, sop_version='1',
                       binding=binding, saved=copy.deepcopy(saved), has_customer_message=True,
                       analysis=dict(updates=list(updates), control=control))
        if inherited is not None:
            payload['inherited_projection'] = copy.deepcopy(inherited)
        if action == 'delivered':
            payload['delivery_receipt'] = dict(message_id=f'm-{self.seq}', seq=self.seq)
        payload.update(kwargs)
        result = asyncio.run(advance(payload))
        if action == 'advance' and output:
            # This fixture explicitly delivers approved text and then performs
            # the independent text-grounded observation. Generation alone does
            # not mean a question or refund script reached the customer.
            source = copy.deepcopy(result)
            body = source['projection']['response_text']
            receipt = dict(message_id=f'm-{self.seq}', seq=self.seq)
            delivered = dict(action='delivered', sop_id=SOP_ID, sop_version='1',
                             binding=copy.deepcopy(binding), saved=source,
                             delivery_receipt=receipt, delivery_text=body)
            result = asyncio.run(advance(delivered))
            result = observed_delivery(source, result, receipt, body)
        self.payload = payload
        return result

    def enter(self, *facts, **kwargs):
        return self.call(updates=[u('refund_request', '我要退款'), *facts], **kwargs)

    def test_fourteen_complete_scripts_match_approved_design_character_for_character(self):
        design = (Path(__file__).resolve().parents[1] / 'deliverables' /
                  'refund-sop-design-20261018' / '退款意图SOP设计.md').read_text()
        blocks = re.findall(r'(?:^>[^\n]*(?:\n|$))+', design, re.M)
        original = ['\n'.join(line[2:] for line in block.rstrip('\n').splitlines()) for block in blocks]
        self.assertEqual(len(original), 14)
        self.assertEqual(list(SCRIPTS.values()), original)

    def test_registered_fields_prompts_and_customer_only_projection(self):
        definition = REGISTRY[(SOP_ID, '1')]
        self.assertIn('refund_used', definition.fields)
        self.assertIn('refund_request', definition.fields)
        self.assertIn('客户当前消息', definition.analysis_prompt)
        result = self.enter()
        self.assertEqual(result['projection']['completion_basis'], 'conversation_only')
        self.assertEqual(result['projection']['fact_basis'], 'customer_messages')
        self.assertEqual(result['projection']['phase'], 'awaiting')

    def test_all_six_scenes_and_all_configured_variants(self):
        cases = {
            'scene_1_v1': [u('refund_prescription', '还没开处方', 'declined'), u('refund_shipped', '没发货', 'declined')],
            'scene_1_v2': [u('refund_prescription', '还没开处方', 'declined'), u('refund_shipped', '没发货', 'declined'), u('refund_insists', '别劝了直接退')],
            'scene_2_v1': [u('refund_prescription', '处方开好了'), u('refund_shipped', '没发货', 'declined')],
            'scene_2_v2': [u('refund_prescription', '处方开好了'), u('refund_shipped', '没发货', 'declined'), u('refund_insists', '我坚决要退')],
            'scene_3_v1': [u('refund_received', '已经收到了'), u('refund_opened', '没拆封', 'declined')],
            'scene_3_v2': [u('refund_received', '已经收到了'), u('refund_opened', '没拆封', 'declined'), u('refund_angry', '我非常不满你们太过分了')],
            'scene_4_no_effect': [u('refund_used', '吃了三天'), u('refund_no_effect', '吃了没效果')],
            'scene_4_discomfort': [u('refund_used', '吃了三天'), u('refund_discomfort', '吃完有点胃不舒服')],
            'scene_4_price': [u('refund_used', '吃了三天'), u('refund_price', '别处更便宜')],
            'scene_4_regret': [u('refund_used', '吃了三天'), u('refund_regret', '单纯后悔不想吃了'), u('refund_discomfort', '没有任何不适', 'declined')],
            'scene_5': [u('refund_contraindication', '我怀孕了下单时不知道不能用')],
            'scene_6_v1': [u('refund_reason', '药品漏发了两瓶')],
            'scene_6_v2': [u('refund_reason', '收到两瓶破的'), u('refund_insists', '不要补发我要退款')],
        }
        for stage, facts in cases.items():
            with self.subTest(stage=stage):
                result = self.enter(*facts)
                self.assertEqual(result['projection']['stage'], stage)
                prefix = SCRIPTS['calm'] + '\n\n' if any(f['field'] == 'refund_angry' for f in facts) else ''
                self.assertEqual(result['projection']['response_text'], prefix + SCRIPTS[stage])
                self.assertIn(stage, result['projection']['completed_nodes'])
                self.assertEqual(result['run_state']['phase'], 'awaiting')

    def test_unknown_missing_facts_ask_one_key_question_without_guessing(self):
        result = self.enter()
        self.assertEqual(result['_observed_question_this_delivery'], 'refund_received')
        self.assertIn('refund_received', result['projection']['asked'])
        self.assertEqual(result['projection']['response_text'], QUESTIONS['refund_received'])
        self.assertIsNone(result['projection']['refund_status']['prescription'])
        unknown = self.call(result, [u('refund_received', '我不知道有没有收到', 'unknown')])
        self.assertEqual(unknown['_observed_question_this_delivery'], 'refund_shipped')
        self.assertIsNone(unknown['projection']['refund_status']['received'])
        unshipped = self.call(unknown, [u('refund_shipped', '还没发', 'declined')])
        self.assertEqual(unshipped['_observed_question_this_delivery'], 'refund_prescription')
        routed = self.call(unshipped, [u('refund_prescription', '处方还没开', 'declined')])
        self.assertEqual(routed['projection']['stage'], 'scene_1_v1')

    def test_used_fact_is_sufficient_and_does_not_require_order_or_opening(self):
        result = self.enter(u('refund_used', '吃了三天'), u('refund_discomfort', '吃完胃不舒服'))
        self.assertEqual(result['projection']['response_text'], SCRIPTS['scene_4_discomfort'])
        self.assertNotIn('refund_opened', result['projection']['sales_facts'])
        self.assertTrue(result['projection']['refund_status']['opened'])
        implied = self.enter(u('refund_reason', '吃了三天，吃完有点胃不舒服'), u('refund_discomfort', '吃完有点胃不舒服'))
        self.assertEqual(implied['projection']['stage'], 'scene_4_discomfort')
        self.assertNotIn('refund_used', implied['projection']['sales_facts'])

    def test_used_requires_a_reason_and_regret_requires_no_discomfort(self):
        result = self.enter(u('refund_used', '吃了三天'))
        self.assertEqual(result['_observed_question_this_delivery'], 'refund_reason')
        regret = self.call(result, [u('refund_regret', '单纯后悔不想吃了')])
        self.assertEqual(regret['_observed_question_this_delivery'], 'refund_discomfort')
        known = self.call(regret, [u('refund_discomfort', '没有任何不适', 'declined')])
        self.assertEqual(known['projection']['stage'], 'scene_4_regret')

    def test_source_evidence_and_old_corrections_are_preserved(self):
        inherited = dict(slots={'location': u('location', '腰疼')}, sales_facts={
            'refund_prescription': {**u('refund_prescription', '处方还没有开', 'declined', 'prior:0'), 'request_id': 'old', 'through_seq': 0},
            'refund_shipped': {**u('refund_shipped', '还没发货', 'declined', 'prior:1'), 'request_id': 'old', 'through_seq': 0},
            'used_before': {**u('used_before', '以前吃过'), 'request_id': 'old', 'through_seq': 0}})
        result = self.enter(inherited=inherited)
        self.assertEqual(result['projection']['stage'], 'scene_1_v1')
        self.assertEqual(result['projection']['slots'], inherited['slots'])
        self.assertEqual(result['projection']['sales_facts']['used_before'], inherited['sales_facts']['used_before'])
        corrected = self.call(result, [u('refund_prescription', '刚才说错了医生已经开好处方了')])
        fact = corrected['projection']['sales_facts']['refund_prescription']
        self.assertEqual(corrected['projection']['stage'], 'scene_2_v1')
        self.assertEqual(fact['value'], '刚才说错了医生已经开好处方了')
        self.assertEqual(fact['evidence'], fact['value'])
        self.assertEqual(fact['source'], 'current')
        self.assertEqual(fact['request_id'], corrected['binding']['request_id'])
        self.assertEqual(fact['history'][0], inherited['sales_facts']['refund_prescription'])
        stale = self.call(corrected, [u('refund_prescription', '还没有开', 'declined', 'prior:0')])
        self.assertEqual(stale['projection']['sales_facts']['refund_prescription'], fact)

    def test_later_explicit_correction_overrides_earlier_used_inference(self):
        used = self.enter(u('refund_used', '吃过三天'), u('refund_no_effect', '吃了没效果'))
        corrected = self.call(used, [u('refund_opened', '刚才说错了其实没拆封', 'declined'), u('refund_received', '药收到了')])
        self.assertEqual(corrected['projection']['stage'], 'scene_3_v1')
        self.assertEqual(corrected['projection']['sales_facts']['refund_used']['value'], '吃过三天')
        self.assertFalse(corrected['projection']['refund_status']['used'])
        newly_used = self.call(corrected, [u('refund_used', '后来确实吃了三天')])
        self.assertEqual(newly_used['projection']['stage'], 'scene_4_no_effect')

    def test_new_contraindication_or_damage_takes_priority(self):
        result = self.enter(u('refund_used', '吃过三天'), u('refund_no_effect', '吃了没效果'))
        damage = self.call(result, [u('refund_reason', '后来发现收到两瓶破的')])
        self.assertEqual(damage['projection']['stage'], 'scene_6_v1')
        contraindication = self.call(damage, [u('refund_contraindication', '我是青光眼患者当时不知道不能吃')])
        self.assertEqual(contraindication['projection']['stage'], 'scene_5')
        revised = self.call(contraindication, [u('refund_contraindication', '没有青光眼之前说错了', 'declined')])
        self.assertEqual(revised['projection']['stage'], 'scene_6_v1')

    def test_angry_prefix_precedes_full_script_and_is_not_automatically_repeated(self):
        result = self.enter(u('refund_received', '收到了'), u('refund_opened', '没拆封', 'declined'), u('refund_angry', '我非常生气你们太过分了'))
        self.assertEqual(result['projection']['response_text'], SCRIPTS['calm'] + '\n\n' + SCRIPTS['scene_3_v2'])
        self.assertIn('calm', result['projection']['completed_nodes'])
        again = self.call(result, [u('refund_insists', '就是要退')])
        self.assertEqual(again['projection']['response_text'], SCRIPTS['scene_3_v2'])

    def test_anger_does_not_imply_insistence_in_scenes_one_two_and_six(self):
        cases = [
            ('scene_1_v1', [u('refund_prescription', '还没开处方', 'declined'), u('refund_shipped', '没发货', 'declined')]),
            ('scene_2_v1', [u('refund_prescription', '处方开好了'), u('refund_shipped', '没发货', 'declined')]),
            ('scene_6_v1', [u('refund_reason', '收到两瓶破的')]),
        ]
        for stage, facts in cases:
            with self.subTest(stage=stage):
                result = self.enter(*facts, u('refund_angry', '我非常生气你们太过分了'))
                self.assertEqual(result['projection']['stage'], stage)
                self.assertEqual(result['projection']['response_text'], SCRIPTS['calm'] + '\n\n' + SCRIPTS[stage])
        result = self.enter(u('refund_received', '收到了'), u('refund_opened', '没拆封', 'declined'), u('refund_insists', '就是要退'))
        self.assertEqual(result['projection']['response_text'], SCRIPTS['scene_3_v1'])

    def test_explicit_withdrawal_stops_old_reply_and_new_request_resumes(self):
        result = self.enter(u('refund_prescription', '还没开处方', 'declined'), u('refund_shipped', '没发货', 'declined'))
        withdrawn = self.call(result, [u('refund_request', '我不退了不用退款了', 'declined')])
        self.assertEqual(withdrawn['projection']['stage'], 'withdrawn')
        self.assertEqual(withdrawn['projection']['response_text'], '好的，收到。')
        self.assertIsNone(withdrawn['projection']['pending_action'])
        still = self.call(withdrawn)
        self.assertEqual(still['projection']['stage'], 'withdrawn')
        resumed = self.call(still, [u('refund_request', '我又想退款了'), u('refund_insists', '这次直接退吧')])
        self.assertEqual(resumed['projection']['stage'], 'scene_1_v2')
        self.assertEqual(resumed['projection']['response_text'], SCRIPTS['scene_1_v2'])

    def test_known_receipt_and_unknown_opening_do_not_reask_shipping_or_prescription(self):
        result = self.enter(u('refund_received', '药收到了'), u('refund_opened', '不清楚有没有拆', 'unknown'))
        self.assertEqual(result['_observed_question_this_delivery'], 'refund_used')
        unknown = self.call(result, [u('refund_used', '不知道有没有吃过', 'unknown')])
        self.assertEqual(unknown['projection']['stage'], 'need_customer_confirmation')
        self.assertIsNone(unknown['projection']['question_target'])
        used = self.enter(u('refund_used', '吃了三天'), u('refund_reason', '不想说原因', 'declined'))
        self.assertEqual(used['projection']['stage'], 'need_customer_confirmation')
        self.assertIsNone(used['projection']['question_target'])

    def test_insistence_does_not_change_refusal_to_review(self):
        result = self.enter(u('refund_prescription', '处方开好了'), u('refund_shipped', '还没发货', 'declined'))
        for _ in range(3):
            result = self.call(result, [u('refund_insists', '别劝了我坚决要退')])
            self.assertEqual(result['projection']['response_text'], SCRIPTS['scene_2_v2'])
            self.assertNotIn('复核', result['projection']['response_text'])

    def test_no_hard_retention_limit_is_added(self):
        result = self.enter(u('refund_prescription', '还没开方', 'declined'), u('refund_shipped', '没发货', 'declined'))
        repeated = self.call(result, [u('refund_reason', '我还是担心效果')])
        self.assertEqual(repeated['projection']['stage'], 'scene_1_v1')
        self.assertEqual(repeated['projection']['response_text'], SCRIPTS['scene_1_v1'])

    def test_generation_and_receipt_require_actual_body_observation_to_complete_node(self):
        with patch('socket.create_connection', side_effect=AssertionError('no business network calls')):
            result = self.enter(u('refund_prescription', '还没开方', 'declined'),
                                u('refund_shipped', '没发货', 'declined'),
                                u('refund_insists', '直接退'), output=False)
            self.assertEqual(result['projection']['completed_nodes'], [])
            self.assertEqual(result['projection']['deliveries'], {})
            self.assertFalse(result['projection']['pending_action'].get('output_completed', False))
            body = result['projection']['response_text']
            delivered = self.call(result, action='delivered', delivery_text=body)
            self.assertEqual(delivered['projection']['completed_nodes'], [])
            receipt = self.payload['delivery_receipt']
            unrelated = observed_delivery(result, copy.deepcopy(delivered), receipt, '我收到您的消息了。')
            self.assertEqual(unrelated['projection']['completed_nodes'], [])
            observed = observed_delivery(result, copy.deepcopy(delivered), receipt, body)
            self.assertIn('scene_1_v2', observed['projection']['completed_nodes'])
            repeated = observed_delivery(observed, copy.deepcopy(observed), receipt, body)
            self.assertEqual(repeated['run_state'], observed['run_state'])
        self.assertEqual(observed['projection']['phase'], 'awaiting')
        changed = self.call(json.loads(json.dumps(observed)), [u('refund_prescription', '处方实际已经开好了')])
        self.assertEqual(changed['sop_run_id'], result['sop_run_id'])
        self.assertEqual(changed['projection']['stage'], 'scene_2_v2')

    def test_delivery_is_optional_transport_only_idempotent_and_bound(self):
        result = self.enter(u('refund_reason', '收到两瓶破的'), u('refund_insists', '不要补发我要退款'))
        before = copy.deepcopy(result['projection']['completed_nodes'])
        delivered = self.call(result, action='delivered')
        self.assertEqual(delivered['projection']['completed_nodes'], before)
        self.assertEqual(delivered['projection']['response_text'], SCRIPTS['scene_6_v2'])
        repeated = self.call(delivered, action='delivered')
        self.assertEqual(repeated['run_state'], delivered['run_state'])
        with self.assertRaisesRegex(ValueError, 'receipt|request_id'):
            self.call(result, action='delivered', delivery_receipt=None)
        binding = {**result['binding'], 'request_id': 'different'}
        with self.assertRaisesRegex(ValueError, 'receipt|request_id'):
            self.call(result, action='delivered', binding=binding)
        binding = {**result['binding'], 'conversation_id': 'other'}
        with self.assertRaisesRegex(ValueError, 'another conversation_id'):
            self.call(result, action='delivered', binding=binding)

    def test_offline_approved_script_validation_preserves_exact_configured_text(self):
        result = self.enter(u('refund_received', '收到了'), u('refund_opened', '没拆', 'declined'), output=False)
        self.assertEqual(result['projection']['completed_nodes'], [])
        run = SOPRunState.model_validate(result['run_state'])
        self.assertEqual(project(run)['response_text'], result['projection']['response_text'])
        validate_reply(SCRIPTS['scene_3_v1'], project(run))
        for bad in ('售后复核一下', SCRIPTS['scene_3_v1'] + ' ', SCRIPTS['scene_3_v1'].replace('\n', '')):
            with self.assertRaisesRegex(ValueError, 'configured text'):
                validate_reply(bad, project(run))
        with self.assertRaisesRegex(ValueError, 'target'):
            actual_question(run, 'refund_reason')

    def test_runtime_reply_does_not_call_offline_validator_or_generated_completion_callback(self):
        text = '我要退款，药收到了，还没拆封'
        body = '您说药收到了、还没拆封，我了解了。'
        updates = [u('refund_request', '我要退款'), u('refund_received', '药收到了'),
                   u('refund_opened', '还没拆封', 'declined')]
        calls = []

        async def runner(stage, prompt, data, state):
            calls.append(stage)
            value = (dict(updates=updates, control='continue', control_evidence=None,
                          optional_question=None, turn_mode='sop', turn_evidence=text)
                     if stage == 'analysis' else body)
            return value, AgentState().model_dump(mode='json')

        payload = dict(action='reply', sop_id='first_consultation', sop_version='1',
                       binding=dict(scope='synthetic-refund', conversation_id='refund-runtime',
                                    request_id='refund-runtime-1', through_seq=1),
                       has_customer_message=True,
                       context=dict(prior_messages=[], new_customer_message=text,
                                    business_facts={}, analyses={}))
        definition = REGISTRY[(SOP_ID, '1')]
        callback = Mock(side_effect=AssertionError('generated completion called'))
        definition = replace(definition, set_actual_question=callback)
        with patch('refund_sop.validate_reply', side_effect=AssertionError('offline validator called')) as validator, \
             patch.dict(REGISTRY, {(SOP_ID, '1'): definition}):
            result = asyncio.run(handle(payload, runner))
        validator.assert_not_called()
        callback.assert_not_called()
        self.assertEqual(calls, ['analysis', 'reply'])
        self.assertEqual(result['reply_text'], body)
        self.assertEqual(result['reply_result_version'], 'plaintext-v1')
        self.assertNotIn('asked_target', result)
        self.assertEqual(result['binding'], payload['binding'])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['completed_nodes'], [])
        self.assertEqual(result['projection']['deliveries'], {})

    def test_controls_pause_stop_handoff_and_explicit_resume(self):
        result = self.enter(u('refund_reason', '收到两瓶破的'))
        for control in ('pause', 'stop', 'handoff'):
            stopped = self.call(result, control=control)
            self.assertEqual(stopped['projection']['stage'], control)
            self.assertNotIn('复核', stopped['projection']['response_text'])
            blocked = self.call(stopped, [u('refund_insists', '直接退款')])
            self.assertEqual(blocked['projection']['stage'], control)
            resumed = self.call(blocked, [u('refund_insists', '继续处理我要退款')], control='resume')
            self.assertEqual(resumed['projection']['stage'], 'scene_6_v2')

    def test_unknown_or_uncovered_states_do_not_invent_used_or_refund_rules(self):
        result = self.enter(u('refund_received', '收到了'), u('refund_opened', '拆过了'), u('refund_used', '还没吃过', 'declined'))
        self.assertNotIn('scene_4_', result['projection']['stage'])
        self.assertFalse(result['projection']['refund_status']['used'])
        hypothetical = self.enter(u('refund_reason', '我担心吃完胃不舒服'))
        self.assertIsNone(hypothetical['projection']['refund_status']['used'])
        negated_damage = self.enter(u('refund_reason', '没有破损只是觉得贵'), u('refund_received', '收到了'), u('refund_opened', '没拆', 'declined'))
        self.assertEqual(negated_damage['projection']['stage'], 'scene_3_v1')


class RefundEntryTests(unittest.TestCase):
    def test_current_grounded_request_required_and_history_cannot_retrigger(self):
        fact = u('refund_request', '我要退款')
        projection = dict(control='continue', sales_facts={'refund_request': fact})
        self.assertTrue(eligible(projection, dict(control='continue', updates=[fact])))
        self.assertFalse(eligible(projection, dict(control='continue', updates=[])))
        self.assertFalse(eligible(projection, dict(updates=[{**fact, 'source': 'prior:0'}])))
        self.assertFalse(eligible(projection, dict(updates=[{**fact, 'status': 'unknown'}])))
        self.assertFalse(eligible(projection, dict(updates=[{**fact, 'evidence': '收到'}])))
        for control in ('pause', 'stop', 'handoff'):
            self.assertFalse(eligible({**projection, 'control': control}, dict(updates=[fact])))
            self.assertFalse(eligible(projection, dict(control=control, updates=[fact])))
        self.assertFalse(eligible(projection, dict(updates=[fact, u('complaint_request', '我要投诉')], control='continue')))

    def test_request_semantics_exclude_negation_quotes_hypotheses_and_progress(self):
        positive = ['我要退款', '想退货', '给我退了吧', '别劝了直接退', '怎么退款', '可以退款吗',
                    '取消订单', '收到两瓶破的，不要补发，我要退款', '你们说不能退，我现在就是要退', '退一下', '如果方便的话，帮我退款']
        negative = ['不想退款', '不要退货', '不退了', '不用退款', '担心吃完没效果', '他要退款',
                    '如果我要退款怎么办', '假设我想退款', '他说我要退款', '客户说我要退款',
                    '“我要退款”这句话怎么回答', '退款多久能到账', '退款进度怎么样',
                    '已经申请退款了，什么时候到账', '我已经申请退款了', '之前退款了谢谢']
        for text in positive:
            with self.subTest(text=text):
                self.assertTrue(is_refund_request(text))
        for text in negative:
            with self.subTest(text=text):
                self.assertFalse(is_refund_request(text))


if __name__ == '__main__':
    unittest.main()

"""Offline contracts for the returning-customer opening and its native SOP routes.

Every identity, message and delivery receipt is synthetic. Analysis and replies
use an injected AgentState runner; this suite calls no model or business API.
"""
import asyncio
import copy
import json
import unittest
from unittest.mock import patch

from agentscope.sop import SOPRunState
from agentscope.state import AgentState

import repurchase_opening_sop
from intake_sop import FIELDS, REGISTRY
from reception_test_support import advance, handle, expected_target, semantic_state


SOP_ID = 'repurchase_opening'
TARGETS = ('recovery_status', 'usage_feedback')
QUESTIONS = ('您现在恢复得怎么样？', '之前服用的感觉效果如何？')
FOLLOW_PROJECTION = object()


def update(field, value, status='answered', source='current', evidence=None):
    return dict(field=field, value=value, status=status,
                evidence=value if evidence is None else evidence, source=source)


class OpeningRunner:
    def __init__(self, updates=(), control='continue', mode='sop',
                 reply_text=None, asked_target=FOLLOW_PROJECTION):
        self.updates = copy.deepcopy(list(updates))
        self.control, self.mode = control, mode
        self.reply_text, self.asked_target = reply_text, asked_target
        self.calls = []

    async def __call__(self, stage, prompt, data, saved):
        self.calls.append((stage, copy.deepcopy(data)))
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            result = dict(updates=self.updates, control=self.control,
                          control_evidence=(data['new_customer_message']
                                            if self.control != 'continue' else None),
                          optional_question=None, turn_mode=self.mode,
                          turn_evidence=data['new_customer_message'])
        else:
            natural = data.get('conversation_mode') == 'natural'
            projection = data['projection']
            text = self.reply_text
            if text is None:
                text = ('最近工作确实忙。' if natural
                        else projection.get('response_text') or '收到。')
            # Normal replies use the public plain-text protocol. Explicit legacy
            # metadata below exists only to prove it cannot admit or veto text.
            result = (text if self.asked_target is FOLLOW_PROJECTION else
                      dict(text=text, asked_target=self.asked_target))
        return result, state.model_dump(mode='json')


class RepurchaseOpeningTests(unittest.TestCase):
    def command(self, saved=None, updates=(), text=None, action='reply',
                scene='repurchase', **extra):
        self.seq = getattr(self, 'seq', 0) + (action != 'delivered')
        current = text if text is not None else '，'.join(u['value'] for u in updates) or '收到'
        binding = (copy.deepcopy(saved['binding']) if action == 'delivered' else
                   dict(scope='opening-synthetic', conversation_id='opening-c1',
                        request_id=f'opening-r{self.seq}', through_seq=self.seq))
        payload = dict(action=action, binding=binding, saved=copy.deepcopy(saved),
                       sop_id=saved['sop_id'] if saved else SOP_ID, sop_version='1',
                       has_customer_message=True,
                       context=dict(prior_messages=[], new_customer_message=current,
                                    business_facts={}, analyses={}))
        if not saved and scene is not None:
            payload['entry_scenario'] = scene
        if action == 'delivered':
            payload['delivery_receipt'] = dict(message_id=f'synthetic-{binding["request_id"]}',
                                               seq=self.seq + 100)
        payload.update(extra)
        return payload

    def call(self, saved=None, updates=(), text=None, action='reply', control='continue',
             mode='sop', reply_text=None, asked_target=FOLLOW_PROJECTION, runner=None, **extra):
        self.payload = self.command(saved, updates, text, action, **extra)
        self.runner = runner or OpeningRunner(updates, control, mode, reply_text, asked_target)
        return asyncio.run(handle(self.payload, self.runner))

    def delivered(self, saved, **extra):
        async def forbidden(*args):
            raise AssertionError('A delivery action must not call a model')
        return self.call(saved, action='delivered', runner=forbidden, **extra)

    def facts(self, recovery='现在膝盖还是有点酸', feedback='之前吃了感觉变化不大'):
        return [update('recovery_status', recovery), update('usage_feedback', feedback)]

    def assert_not_promoting(self, result):
        self.assertNotIn('套餐', result['reply_text'])
        self.assertNotIn('http', result['reply_text'])
        self.assertNotIn('小程序', result['reply_text'])

    def reproject(self, envelope):
        definition = REGISTRY[(envelope['sop_id'], envelope['sop_version'])]
        envelope['projection'] = definition.project(SOPRunState.model_validate(envelope['run_state']))

    def business_step(self, envelope):
        return next(step for step in envelope['run_state']['steps'] if 'sales_facts' in step)

    def test_registered_native_sop_starts_with_the_fixed_recovery_question(self):
        self.assertEqual(repurchase_opening_sop.SOP_ID, SOP_ID)
        inspected = asyncio.run(handle(dict(action='inspect')))
        self.assertIn(dict(sop_id=SOP_ID, sop_version='1'), inspected['registry'])
        for scene in ('repurchase', 'outside_cycle'):
            with self.subTest(scene=scene):
                result = self.call(scene=scene)
                self.assertEqual(result['sop_id'], SOP_ID)
                self.assertEqual(result['engine'], 'agentscope.sop.SOPEngine')
                self.assertEqual(result['projection']['question_target'], TARGETS[0])
                self.assertEqual(expected_target(result), TARGETS[0])
                self.assertEqual(result['reply_text'], QUESTIONS[0])
                self.assertEqual(result['projection']['asked'], [])
                self.assert_not_promoting(result)

    def test_new_opening_requires_a_matching_top_level_entry_scenario(self):
        for scene in (None, '', 'first_consultation', 'first_use'):
            with self.subTest(scene=scene):
                with self.assertRaisesRegex(ValueError, 'requires a configured entry scenario'):
                    self.call(scene=scene)
                self.assertEqual(self.runner.calls, [])
        with self.assertRaisesRegex(ValueError, 'requires a configured entry scenario'):
            self.call(scene=None, context=dict(prior_messages=[], new_customer_message='收到',
                      entry_scenario='repurchase', business_facts=dict(entry_scenario='repurchase')))
        self.assertEqual(self.runner.calls, [])

    def test_saved_opening_restores_without_entry_scenario(self):
        first = self.delivered(self.call(scene='outside_cycle'))
        restored = self.call(json.loads(json.dumps(first)),
                             updates=[update('recovery_status', '现在走路比之前轻松了')])
        self.assertNotIn('entry_scenario', self.payload)
        self.assertEqual(restored['sop_run_id'], first['sop_run_id'])
        self.assertEqual(restored['projection']['question_target'], TARGETS[1])
        self.assertEqual(restored['reply_text'], QUESTIONS[1])

    def test_recovery_then_usage_feedback_are_sales_facts_not_intake_slots(self):
        first = self.delivered(self.call())
        second = self.call(first, updates=[update('recovery_status', '现在还有点腰痛')])
        self.assertEqual(second['projection']['question_target'], TARGETS[1])
        self.assertEqual(second['reply_text'], QUESTIONS[1])
        fact = second['projection']['sales_facts'][TARGETS[0]]
        self.assertEqual(fact['value'], '现在还有点腰痛')
        self.assertEqual(fact['evidence'], '现在还有点腰痛')
        self.assertEqual(fact['request_id'], second['binding']['request_id'])
        self.assertEqual(fact['through_seq'], second['binding']['through_seq'])
        for target in TARGETS:
            self.assertNotIn(target, second['projection'].get('slots', {}))
        self.assertFalse(any(v.get('status') == 'answered'
                             for v in second['projection'].get('slots', {}).values()))

    def test_known_recovery_skips_directly_to_usage_feedback(self):
        prior = [dict(role='user', content='现在走路恢复得不错')]
        result = self.call(updates=[update('recovery_status', '现在走路恢复得不错', source='prior:0')],
                           context=dict(prior_messages=prior, new_customer_message='我回来了'))
        self.assertEqual(result['projection']['question_target'], TARGETS[1])
        self.assertEqual(result['reply_text'], QUESTIONS[1])

    def test_known_feedback_does_not_skip_missing_recovery(self):
        result = self.call(updates=[update('usage_feedback', '之前服用感觉没有变化')])
        self.assertEqual(result['projection']['question_target'], TARGETS[0])
        self.assertEqual(result['reply_text'], QUESTIONS[0])

    def test_one_message_can_complete_both_without_an_extra_question(self):
        result = self.call(updates=self.facts())
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['phase'], 'completed')
        self.assertEqual(result['projection']['outcome'], 'complete')
        self.assertIsNone(result['projection']['question_target'])
        self.assertIsNone(expected_target(result))
        self.assertEqual(set(TARGETS) & result['projection']['sales_facts'].keys(), set(TARGETS))
        self.assertEqual(result['projection']['asked'], [])
        self.assert_not_promoting(result)

    def test_existing_facts_keep_source_and_are_not_reasked_after_restart(self):
        first = self.call(updates=[update('recovery_status', '现在能正常走路')])
        original_fact = copy.deepcopy(first['projection']['sales_facts']['recovery_status'])
        first = self.delivered(first)
        completed = self.call(json.loads(json.dumps(first)),
                              updates=[update('usage_feedback', '之前服用的感觉一般')])
        self.assertEqual(completed['projection']['sales_facts']['recovery_status'], original_fact)
        self.assertEqual(completed['projection']['outcome'], 'complete')
        self.assertIsNone(expected_target(completed))

    def test_question_is_asked_only_after_a_formal_matching_delivery_receipt(self):
        first = self.call()
        self.assertEqual(first['projection']['asked'], [])
        with self.assertRaises(ValueError):
            self.delivered(first, delivery_receipt=None)
        self.assertEqual(first['projection']['asked'], [])
        confirmed = self.delivered(first)
        self.assertEqual(confirmed['projection']['asked'], [TARGETS[0]])
        again = self.delivered(json.loads(json.dumps(confirmed)))
        self.assertEqual(again['run_state'], confirmed['run_state'])
        self.assertEqual(again['projection'], confirmed['projection'])

    def test_delivery_rejects_another_request_or_conversation_owner(self):
        first = self.call()
        for key, value in (('request_id', 'another-request'), ('conversation_id', 'another-conversation'),
                           ('scope', 'another-scope')):
            with self.subTest(key=key):
                binding = dict(first['binding'], **{key: value})
                with self.assertRaises(ValueError):
                    self.delivered(first, binding=binding)

    def test_delivered_unanswered_questions_do_not_complete_collection(self):
        first = self.delivered(self.call())
        unrelated = self.call(first, text='收到', mode='natural')
        self.assertEqual(unrelated['sop_id'], SOP_ID)
        self.assertNotEqual(unrelated['projection']['phase'], 'completed')
        self.assertNotIn(unrelated['projection']['outcome'], ('complete', 'incomplete'))
        self.assertEqual(unrelated['projection']['sales_facts'], first['projection']['sales_facts'])
        self.assertEqual(unrelated['projection']['asked'], [TARGETS[0]])
        self.assertIsNone(expected_target(unrelated))
        resumed = self.call(self.delivered(unrelated), text='继续刚才的问题', control='resume')
        self.assertEqual(resumed['projection']['question_target'], TARGETS[0])
        self.assertEqual(resumed['reply_text'], QUESTIONS[0])

    def test_silence_cannot_become_an_answer(self):
        first = self.delivered(self.call())
        snapshot = copy.deepcopy(first)
        with self.assertRaises(ValueError):
            self.call(first, text='')
        self.assertEqual(first, snapshot)
        command = self.command(first, action='reply', text='')
        command['action'] = 'advance'
        command['has_customer_message'] = False
        command['saved']['version'] = 'intake-sop-v1'
        command['analysis'] = dict(updates=[], control='continue')
        silent = asyncio.run(advance(command))
        self.assertNotIn(silent['projection']['outcome'], ('complete', 'incomplete'))
        self.assertFalse(any(field in silent['projection']['sales_facts'] for field in TARGETS))

    def test_explicit_unknown_and_refused_are_processed_without_reasking(self):
        first = self.delivered(self.call())
        second = self.call(first, updates=[update('recovery_status', '不知道', 'unknown')])
        self.assertEqual(second['projection']['sales_facts']['recovery_status']['status'], 'unknown')
        self.assertEqual(second['projection']['question_target'], TARGETS[1])
        second = self.delivered(second)
        final = self.call(second, updates=[update('usage_feedback', '不想说', 'refused')])
        self.assertEqual(final['projection']['sales_facts']['usage_feedback']['status'], 'refused')
        self.assertEqual(final['projection']['phase'], 'completed')
        self.assertEqual(final['projection']['outcome'], 'incomplete')
        self.assertIsNone(expected_target(final))
        restored = self.call(json.loads(json.dumps(final)), text='收到', mode='natural')
        self.assertIsNone(expected_target(restored))
        self.assertEqual(restored['projection']['sales_facts'], final['projection']['sales_facts'])

    def test_one_generic_unknown_does_not_fill_two_targets_or_the_wrong_target(self):
        first = self.delivered(self.call())
        cases = [([update(field, '不知道', 'unknown') for field in TARGETS],
                  'generic_response_multiple_fields'),
                 ([update('usage_feedback', '不知道', 'unknown')],
                  'generic_response_wrong_target')]
        body = '您说的不知道，是指现在的恢复情况吗？'
        for updates, code in cases:
            with self.subTest(updates=updates):
                result = self.call(first, text='不知道', updates=updates, reply_text=body)
                self.assertEqual(result['reply_text'], body)
                self.assertEqual(result['reply_result_version'], 'plaintext-v1')
                self.assertEqual(result['projection']['sales_facts'], first['projection']['sales_facts'])
                analysis = result['analysis_result']
                self.assertEqual(analysis['projection_status'], 'failed')
                self.assertIsNone(analysis['value'])
                self.assertEqual(json.loads(analysis['raw_text'])['updates'], updates)
                self.assertEqual(analysis['error']['code'], code)
                self.assertEqual([stage for stage, _ in self.runner.calls], ['analysis', 'reply'])

    def test_opening_fact_requires_literal_customer_evidence(self):
        cases = [
            dict(updates=[update('recovery_status', '恢复了', evidence='恢复了')], text='收到'),
            dict(updates=[update('recovery_status', '已经恢复', evidence='目前还是疼')], text='目前还是疼'),
            dict(updates=[update('recovery_status', '恢复得不错', source='prior:0')],
                 context=dict(prior_messages=[dict(role='assistant', content='恢复得不错')],
                              new_customer_message='收到')),
        ]
        body = '您现在具体是什么感觉？'
        for case, code in zip(cases, ('evidence_not_in_source', 'value_not_in_evidence',
                                      'evidence_not_customer')):
            with self.subTest(case=case):
                result = self.call(**case, reply_text=body)
                self.assertEqual(result['reply_text'], body)
                self.assertEqual(result['reply_result_version'], 'plaintext-v1')
                self.assertNotIn('recovery_status', result['projection']['sales_facts'])
                analysis = result['analysis_result']
                self.assertIsNone(analysis['value'])
                self.assertEqual(analysis['projection_status'], 'failed')
                self.assertEqual(json.loads(analysis['raw_text'])['updates'], case['updates'])
                self.assertEqual(analysis['error']['code'], code)
                self.assertEqual([stage for stage, _ in self.runner.calls], ['analysis', 'reply'])

    def test_positive_or_ordinary_feedback_routes_after_two_facts_without_intake(self):
        for extra in ([], [update('positive_feedback', '比之前好了不少')]):
            with self.subTest(extra=extra):
                result = self.call(updates=self.facts(feedback='之前吃的感觉一般')
                                   + [update('used_before', '之前服用过恒古')] + extra)
                self.assertEqual(result['sop_id'], 'repurchase_positive_feedback')
                previous = result['previous_sop_run']
                self.assertEqual(previous['sop_id'], SOP_ID)
                self.assertEqual(previous['projection']['phase'], 'completed')
                self.assertEqual(previous['projection']['outcome'], 'complete')
                self.assertNotEqual(result['sop_run_id'], previous['sop_run_id'])
                self.assertTrue(all(field in previous['projection']['sales_facts'] for field in TARGETS))
                self.assertFalse(any(previous['projection'].get('slots', {}).get(field, {}).get('status') == 'answered'
                                     for field in FIELDS))
                self.assertEqual(result['projection']['sales_facts']['recovery_status'],
                                 previous['projection']['sales_facts']['recovery_status'])

    def test_negative_feedback_routes_to_a_distinct_run_with_opening_evidence(self):
        result = self.call(updates=self.facts() + [update('used_before', '之前服用过恒古'),
                                                   update('negative_feedback', '吃过后没有改善')])
        self.assertEqual(result['sop_id'], 'consultation_negative_feedback')
        previous = result['previous_sop_run']
        self.assertEqual(previous['sop_id'], SOP_ID)
        self.assertEqual(previous['projection']['phase'], 'completed')
        self.assertNotEqual(result['sop_run_id'], previous['sop_run_id'])
        self.assertEqual(result['transition']['from_sop_run_id'], previous['sop_run_id'])
        self.assertEqual(result['transition']['to_sop_run_id'], result['sop_run_id'])
        for field in TARGETS:
            self.assertEqual(result['projection']['sales_facts'][field],
                             previous['projection']['sales_facts'][field])
        self.assert_not_promoting(result)

    def test_one_missing_target_prevents_downstream_routes(self):
        cases = [
            ([update('recovery_status', '现在还有点痛')], TARGETS[1]),
            ([update('usage_feedback', '之前没有改善'), update('negative_feedback', '之前没有改善')], TARGETS[0]),
            ([update('usage_feedback', '感觉不错'), update('positive_feedback', '感觉不错')], TARGETS[0]),
        ]
        for facts, missing in cases:
            with self.subTest(missing=missing, facts=facts):
                result = self.call(updates=facts + [update('used_before', '以前吃过恒古')])
                self.assertEqual(result['sop_id'], SOP_ID)
                self.assertNotEqual(result['projection']['phase'], 'completed')
                self.assertEqual(result['projection']['question_target'], missing)

    def test_existing_current_condition_and_effect_facts_are_reused_with_their_evidence(self):
        for field, value in (('positive_feedback', '之前吃了改善不少'),
                             ('negative_feedback', '之前吃了没有改善')):
            with self.subTest(field=field):
                updates = [update('current_discomfort', '现在走路还有点痛'), update(field, value)]
                result = self.call(updates=updates)
                self.assertEqual(result['sop_id'], SOP_ID)
                self.assertEqual(result['projection']['outcome'], 'complete')
                self.assertIsNone(expected_target(result))
                self.assertEqual(result['projection']['sales_facts']['recovery_status']['evidence'],
                                 '现在走路还有点痛')
                self.assertEqual(result['projection']['sales_facts']['usage_feedback']['evidence'], value)

    def test_current_effect_correction_cannot_reintroduce_prior_negative_classification(self):
        old_updates = [update('usage_feedback', '之前吃了没有改善'),
                       update('negative_feedback', '之前吃了没有改善'),
                       update('used_before', '我之前服用过恒古')]
        old_text = '，'.join(item['value'] for item in old_updates)
        old = self.delivered(self.call(updates=old_updates))
        result = self.call(old, updates=[
            update('recovery_status', '现在恢复得好多了'),
            update('usage_feedback', '后来吃了改善很多'),
            update('positive_feedback', '后来吃了改善很多'),
            update('negative_feedback', '之前吃了没有改善', source='prior:0')],
            context=dict(prior_messages=[dict(role='user', content=old_text)],
                         new_customer_message='现在恢复得好多了，后来吃了改善很多'))
        self.assertEqual(result['sop_id'], 'repurchase_positive_feedback')
        facts = result['projection']['sales_facts']
        self.assertEqual(facts['usage_feedback']['value'], '后来吃了改善很多')
        self.assertEqual(facts['positive_feedback']['value'], '后来吃了改善很多')
        self.assertNotEqual(facts.get('negative_feedback', {}).get('status'), 'answered')

    def test_current_discomfort_correction_updates_previously_collected_recovery(self):
        first = self.delivered(self.call(updates=[update('recovery_status', '现在恢复得不错')]))
        result = self.call(first, updates=[update('current_discomfort', '现在痛得不能走路')])
        facts = result['projection']['sales_facts']
        self.assertEqual(facts['recovery_status']['value'], '现在痛得不能走路')
        self.assertEqual(facts['recovery_status']['evidence'], '现在痛得不能走路')
        self.assertEqual(facts['recovery_status']['request_id'], result['binding']['request_id'])
        self.assertEqual(result['projection']['question_target'], TARGETS[1])

    def test_current_discomfort_refusal_stays_refused_but_explicit_no_discomfort_is_answered(self):
        for value, expected in (('现在情况不方便说', 'refused'), ('现在没有任何不适', 'answered')):
            with self.subTest(value=value):
                result = self.call(updates=[update('current_discomfort', value, 'refused' if expected == 'refused' else 'declined'),
                                           update('usage_feedback', '之前效果一般')])
                fact = result['projection']['sales_facts']['recovery_status']
                self.assertEqual(fact['status'], expected)
                self.assertEqual(fact['value'], value)
                self.assertEqual(fact['evidence'], value)
                self.assertEqual(result['projection']['outcome'],
                                 'incomplete' if expected == 'refused' else 'complete')
                self.assertEqual(result['projection']['phase'], 'completed')
                self.assertIsNone(expected_target(result))

    def test_scene_or_purchase_records_never_prove_actual_use(self):
        for scene in ('repurchase', 'outside_cycle'):
            for extra in ([], [update('negative_feedback', '以前感觉效果不好')],
                          [update('used_before', '买过但是从来没服用', 'declined')]):
                with self.subTest(scene=scene, extra=extra):
                    result = self.call(scene=scene, updates=self.facts() + extra,
                                       context=dict(prior_messages=[],
                                                    new_customer_message='，'.join(u['value'] for u in self.facts() + extra),
                                                    business_facts=dict(history_purchase=True,
                                                        orders=[dict(product='恒古骨伤愈合剂', bottles=12)],
                                                        used_days=4, repurchase_target=dict(status='已使用 4 天'))))
                    self.assertEqual(result['sop_id'], SOP_ID)
                    self.assertNotEqual(result['projection']['sales_facts'].get('used_before', {}).get('status'),
                                        'answered')
                    self.assert_not_promoting(result)

    def test_pause_stop_and_handoff_take_priority_over_complete_facts(self):
        for control, text in (('pause', '我现在忙先暂停'), ('stop', '不要再联系我'), ('handoff', '请转人工客服')):
            with self.subTest(control=control):
                updates = self.facts() + [update('used_before', '以前吃过恒古')]
                current = '，'.join(u['value'] for u in updates) + '，' + text
                result = self.call(updates=updates, text=current, control=control)
                self.assertEqual(result['sop_id'], SOP_ID)
                self.assertEqual(result['projection']['control'], control)
                self.assertIsNone(result['projection']['question_target'])
                self.assertIsNone(expected_target(result))
                self.assertNotEqual(result['projection']['phase'], 'completed')
                self.assert_not_promoting(result)

    def test_new_post_use_discomfort_blocks_normal_completion_and_promotion(self):
        updates = self.facts() + [update('used_before', '以前吃过恒古'),
                                 update('negative_feedback', '吃过后没有改善'),
                                 update('safety_issue', '服用后新出现头晕')]
        result = self.call(updates=updates, mode='natural')
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['conversation_state']['mode'], 'sop')
        self.assertNotEqual(result['projection']['phase'], 'completed')
        self.assertNotIn(result['projection']['outcome'], ('complete', 'incomplete'))
        self.assertNotIn(result['projection']['question_target'], TARGETS)
        self.assertEqual(result['projection']['sales_facts']['safety_issue']['evidence'], '服用后新出现头晕')
        self.assert_not_promoting(result)

    def test_natural_detour_holds_missing_target_and_resume_only_asks_that_target(self):
        original = self.delivered(self.call(updates=[update('recovery_status', '目前能正常走路了')]))
        old_fact = copy.deepcopy(original['projection']['sales_facts']['recovery_status'])
        current = original
        for text in ('这周工作很忙', '周末想出去看看风景'):
            current = self.call(json.loads(json.dumps(current)), text=text, mode='natural')
            self.assertEqual(current['sop_run_id'], original['sop_run_id'])
            self.assertEqual(current['conversation_state'], dict(mode='natural', held_question=TARGETS[1]))
            self.assertIsNone(current['projection']['pending_question'])
            self.assertIsNone(expected_target(current))
            self.assertEqual(current['projection']['sales_facts']['recovery_status'], old_fact)
            before = copy.deepcopy(current['run_state'])
            current = self.delivered(current)
            self.assertEqual(semantic_state(current['run_state']), semantic_state(before))
        resumed = self.call(current, text='继续刚才的问题', control='resume')
        self.assertEqual(resumed['projection']['question_target'], TARGETS[1])
        self.assertEqual(resumed['reply_text'], QUESTIONS[1])
        self.assertEqual(resumed['projection']['sales_facts']['recovery_status'], old_fact)
        self.assertEqual(resumed['projection']['asked'], original['projection']['asked'])

    def test_fact_during_natural_detour_preserves_evidence_until_resume(self):
        initial = self.delivered(self.call())
        update_value = update('recovery_status', '现在走路轻松多了')
        held = self.call(initial, text='现在走路轻松多了，最近工作挺忙',
                         updates=[update_value], mode='natural')
        self.assertEqual(held['sop_run_id'], initial['sop_run_id'])
        self.assertEqual(held['conversation_state']['held_question'], TARGETS[0])
        self.assertIsNone(expected_target(held))
        fact = held['projection']['sales_facts']['recovery_status']
        self.assertEqual(fact['evidence'], update_value['evidence'])
        self.assertEqual(fact['request_id'], held['binding']['request_id'])
        resumed = self.call(self.delivered(held), text='继续刚才的问题', control='resume')
        self.assertEqual(resumed['projection']['question_target'], TARGETS[1])
        self.assertEqual(resumed['projection']['sales_facts']['recovery_status'], fact)

    def test_answer_to_held_target_can_resume_without_a_separate_resume_turn(self):
        original = self.delivered(self.call(updates=[update('recovery_status', '现在走路还有点酸')]))
        held = self.delivered(self.call(original, text='今天工作有点忙', mode='natural'))
        completed = self.call(held, updates=[update('usage_feedback', '之前服用感觉一般')])
        self.assertEqual(completed['conversation_state']['mode'], 'sop')
        self.assertEqual(completed['projection']['phase'], 'completed')
        self.assertIsNone(expected_target(completed))
        self.assertEqual(completed['sop_run_id'], original['sop_run_id'])

    def test_prepare_reply_prepared_calls_only_reply_and_keeps_the_same_run(self):
        first = self.delivered(self.call())
        prepared = self.call(first, action='prepare', updates=[update('recovery_status', '目前活动正常')])
        source = copy.deepcopy(self.payload)
        self.assertEqual([stage for stage, _ in self.runner.calls], ['analysis'])
        self.assertIsNone(prepared['reply_text'])
        command = dict(source, action='reply_prepared', prepared=copy.deepcopy(prepared))
        runner = OpeningRunner()
        with patch('reception_agent.advance', side_effect=AssertionError('Prepared reply advanced the SOP')):
            result = asyncio.run(handle(command, runner))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(result['sop_run_id'], first['sop_run_id'])
        self.assertEqual(result['projection'], prepared['projection'])
        self.assertEqual(result['reply_text'], QUESTIONS[1])
        self.assertEqual(result['projection']['asked'], [TARGETS[0]])

    def test_prepared_rejects_changed_context_binding_and_source_evidence(self):
        prepared = self.call(action='prepare', updates=[update('recovery_status', '目前活动正常')])
        source = copy.deepcopy(self.payload)
        for changed in ('context', 'binding', 'source_evidence'):
            with self.subTest(changed=changed):
                command = dict(copy.deepcopy(source), action='reply_prepared', prepared=copy.deepcopy(prepared))
                if changed == 'context':
                    command['context']['new_customer_message'] = '准备后换了消息'
                elif changed == 'binding':
                    command['binding']['request_id'] = 'forged-request'
                else:
                    command['prepared']['analysis']['updates'][0]['evidence'] = '已经完全好了'
                runner = OpeningRunner()
                if changed in ('context', 'binding'):
                    with self.assertRaises(ValueError):
                        asyncio.run(handle(command, runner))
                    self.assertEqual(runner.calls, [])
                else:
                    result = asyncio.run(handle(command, runner))
                    self.assertTrue(result['reply_text'])
                    self.assertTrue(any(error['stage'] == 'sop_projection' for error in result['metadata']['errors']))
                    self.assertEqual([stage for stage, _ in runner.calls], ['reply'])

    def test_prepared_target_projection_error_does_not_veto_public_text(self):
        prepared = self.call(action='prepare')
        source = copy.deepcopy(self.payload)
        self.business_step(prepared)['pending_question']['target'] = 'usage_feedback'
        self.reproject(prepared)
        runner = OpeningRunner(reply_text='您现在恢复得怎么样？')
        result = asyncio.run(handle(dict(source, action='reply_prepared', prepared=prepared), runner))
        self.assertEqual(result['reply_text'], runner.reply_text)
        self.assertEqual(result['binding'], source['binding'])
        self.assertTrue(any(error['stage'] == 'sop_projection' for error in result['metadata']['errors']))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])

    def test_prepared_missing_fact_projection_error_does_not_veto_public_text(self):
        prepared = self.call(action='prepare', updates=self.facts())
        source = copy.deepcopy(self.payload)
        self.business_step(prepared)['sales_facts'].pop('recovery_status')
        self.reproject(prepared)
        runner = OpeningRunner(reply_text='您刚才说的情况我了解了。')
        result = asyncio.run(handle(dict(source, action='reply_prepared', prepared=prepared), runner))
        self.assertEqual(result['reply_text'], runner.reply_text)
        self.assertEqual(result['binding'], source['binding'])
        self.assertTrue(any(error['stage'] == 'sop_projection' for error in result['metadata']['errors']))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])

    def test_prepared_transition_keeps_source_run_and_rejects_forged_origin(self):
        prepared = self.call(action='prepare', updates=self.facts() + [update('used_before', '以前吃过恒古')])
        source = copy.deepcopy(self.payload)
        runner = OpeningRunner()
        result = asyncio.run(handle(dict(copy.deepcopy(source), action='reply_prepared',
                                         prepared=copy.deepcopy(prepared)), runner))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(result['sop_id'], 'repurchase_positive_feedback')
        self.assertEqual(result['previous_sop_run'], prepared['previous_sop_run'])
        bad = copy.deepcopy(prepared)
        bad['transition']['from_sop_run_id'] = 'forged-source-run'
        runner = OpeningRunner(reply_text='您上次买了多少瓶或几个疗程呢？')
        result = asyncio.run(handle(dict(source, action='reply_prepared', prepared=bad), runner))
        self.assertEqual(result['reply_text'], runner.reply_text)
        self.assertEqual(result['binding'], source['binding'])
        self.assertTrue(any(error['stage'] == 'sop_projection' for error in result['metadata']['errors']))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])

    def test_plain_text_is_preserved_without_question_or_legacy_target_admission(self):
        for text, target in (('请问您现在主要哪里不舒服？', FOLLOW_PROJECTION),
                             (QUESTIONS[0] + QUESTIONS[1], FOLLOW_PROJECTION),
                             (QUESTIONS[0], 'usage_feedback'),
                             (QUESTIONS[0], None),
                             (QUESTIONS[0] + '要不要买两疗程套餐？', FOLLOW_PROJECTION)):
            with self.subTest(text=text, target=target):
                result = self.call(reply_text=text, asked_target=target)
                self.assertEqual(result['reply_text'], text)
                self.assertEqual(result['reply_result_version'], 'plaintext-v1')
                self.assertNotIn('asked_target', result)
                self.assertEqual(result['projection']['asked'], [])
                self.assertEqual([stage for stage, _ in self.runner.calls], ['analysis', 'reply'])


if __name__ == '__main__':
    unittest.main()

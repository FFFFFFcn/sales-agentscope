"""Native SOP integration with isolated model output and customer statements.

The runner returns the complete selected owner script and only an approved hook.
No model provider, customer store, order API, or delivery endpoint is contacted.
"""

import asyncio
import copy
import json
from contextlib import nullcontext
import unittest
from unittest.mock import patch

from agentscope.state import AgentState

from human_response_policy import HUMAN_RESPONSE_FIELDS, HUMAN_RESPONSE_VERSION
from human_response_templates import SOURCE_RESPONSES
from intake_sop import CONTROL_TEXTS, FIELDS, OPTIONAL, REGISTRY
from package_recommendation_policy import RECOMMENDATION_FIELDS
from reception_agent import VERSION
from reception_test_support import QUESTIONS, advance, handle
from refund_sop import SCRIPTS
from repurchase_sop import CATALOG


PATHS = ('first_use_recommendation', 'first_consultation_purchase',
         'repurchase_positive_feedback', 'repurchase_moderate_feedback')


def update(field, value, status='answered', source='current'):
    return dict(field=field, value=value, evidence=value, status=status, source=source)


def restored(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


class HumanReplyRunner:
    """Inject grounded analysis and preserve the entire selected script body."""

    def __init__(self, updates=(), control='continue'):
        self.updates = copy.deepcopy(list(updates))
        self.control = control
        self.calls = []

    async def __call__(self, stage, prompt, data, saved):
        self.calls.append((stage, prompt, copy.deepcopy(data)))
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            result = dict(updates=self.updates, control=self.control,
                          control_evidence=(data['new_customer_message']
                                            if self.control != 'continue' else None),
                          optional_question=None, turn_mode='sop',
                          turn_evidence=data['new_customer_message'])
        else:
            projection = data['projection']
            guidance = data['reply_guidance']
            result = (guidance.get('fixed_body') or projection.get('response_text')
                      or QUESTIONS.get(projection.get('question_target'), '好的，收到。'))
            if guidance.get('allow_suffix'):
                candidates = guidance.get('allowed_followups') or ()
                if not candidates:
                    raise AssertionError('Appendable body must have a candidate hook')
                result += '\n\n' + candidates[0]
        return result, state.model_dump(mode='json')


class HumanResponseIntegrationTests(unittest.TestCase):
    def binding(self, saved=None):
        self.seq = max(getattr(self, 'seq', 0),
                       (saved or {}).get('binding', {}).get('through_seq', 0) or 0) + 1
        return dict(scope='human-response-isolated', conversation_id='human-response-c1',
                    request_id=f'human-response-{self.seq}', through_seq=self.seq)

    def command(self, saved=None, updates=(), text=None, action='reply',
                sop_id='first_consultation'):
        text = text or '，'.join(item['value'] for item in updates) or '接着了解一下'
        return dict(action=action, binding=self.binding(saved), saved=restored(saved),
                    sop_id=saved['sop_id'] if saved else sop_id, sop_version='1',
                    has_customer_message=True,
                    context=dict(prior_messages=[], new_customer_message=text,
                                 business_facts={}, analyses={}))

    def call(self, saved=None, updates=(), text=None, action='reply',
             sop_id='first_consultation', control='continue'):
        self.payload = self.command(saved, updates, text, action, sop_id)
        self.runner = HumanReplyRunner(updates, control)
        # The legacy first-use reducer remains registered. Keep it in place for
        # this contract check; normal first-consultation routing is tested below.
        route = (patch('reception_agent.consultation_purchase_eligible', return_value=False)
                 if self.payload['sop_id'] == 'first_use_recommendation' else nullcontext())
        with route:
            return restored(asyncio.run(handle(self.payload, self.runner)))

    def seed(self, sop_id, extra=()):
        used = sop_id in ('repurchase_positive_feedback', 'repurchase_moderate_feedback')
        values = ('腰部', '一个月', '轻微酸痛', '没有确诊', '没有用药',
                  '以前用过恒古' if used else '从未用过恒古')
        slots = {field: update(field, value) for field, value in zip(FIELDS, values)}
        slots.update({field: update(field, value) for field, value in zip(OPTIONAL,
                     ('受凉不加重', '没有晨僵', '没有旧伤', '活动不受影响'))})
        facts = {'used_before': update('used_before', values[-1],
                                      'answered' if used else 'declined')}
        if used:
            for item in (update('used_courses', '之前买过1个疗程'),
                         update('used_duration', '上次实际用了12天'),
                         update('current_discomfort', '我现在仍有轻微腰痛')):
                facts[item['field']] = item
        if sop_id == 'repurchase_positive_feedback':
            for item in (update('positive_feedback', '之前用后有所改善'),
                         update('repurchase_intent', '这次想再买')):
                facts[item['field']] = item
        if sop_id == 'repurchase_moderate_feedback':
            facts['moderate_feedback'] = update('moderate_feedback', '之前效果一般')
        facts.update({item['field']: copy.deepcopy(item) for item in extra})
        command = dict(action='advance', binding=self.binding(), saved=None,
                       sop_id=sop_id, sop_version='1', has_customer_message=True,
                       inherited_sop_id='first_use_other_medication',
                       inherited_projection=dict(slots=slots, sales_facts=facts,
                           product_introduced=True, phase='completed', outcome='complete',
                           control='continue'),
                       analysis=dict(updates=[], control='continue'))
        result = asyncio.run(advance(command))
        result.update(version=VERSION, agent_state={}, reply_text=None,
                      analysis=command['analysis'],
                      conversation_state=dict(mode='sop', held_question=None))
        self.assertEqual(result['engine'], 'agentscope.sop.SOPEngine')
        return restored(result)

    def reply_data(self, runner=None):
        rows = [row for row in (runner or self.runner).calls if row[0] == 'reply']
        self.assertEqual(len(rows), 1)
        return rows[0][2]

    def assert_script(self, result, scene=None, runner=None):
        self.assertFalse(result.get('metadata', {}).get('errors'), result.get('metadata'))
        data = self.reply_data(runner)
        specified = data['specified_reply']
        if scene:
            self.assertEqual(specified['scene_id'], scene)
        body = specified['body']
        self.assertEqual(data['projection']['response_text'], body)
        self.assertEqual(restored(result['human_response']), restored(specified))
        self.assertEqual(specified['version'], HUMAN_RESPONSE_VERSION)
        self.assertTrue(result['reply_text'].startswith(body))
        guidance = data['reply_guidance']
        self.assertEqual(guidance.get('fixed_body'), body)
        suffix = result['reply_text'][len(body):]
        if guidance.get('allow_suffix'):
            self.assertEqual(suffix, '\n\n' + guidance['allowed_followups'][0])
        else:
            self.assertEqual(suffix, '')
        return body

    def assert_package(self, result, courses):
        actual = result['projection']['purchase_package']
        expected = next(item for item in CATALOG if item.get('courses') == courses)
        self.assertEqual(actual, expected)
        return actual

    def test_all_native_purchase_paths_default_to_two_courses(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                seed = self.seed(sop_id)
                result = self.call(seed)
                self.assertEqual(result['sop_id'], sop_id)
                self.assert_package(result, 2)
                self.assertEqual(result['projection']['recommendation_basis']['courses'], 2)
                self.assert_script(result)

    def test_all_paths_use_customer_reported_recurrence_or_old_injury(self):
        for sop_id in PATHS:
            for field, value in (('reported_recurrence', '不太痛，但是每隔一段时间又会发作'),
                                 ('reported_old_injury', '医生说这是陈旧性骨伤')):
                with self.subTest(sop_id=sop_id, field=field):
                    seed = self.seed(sop_id)
                    result = self.call(seed, [update(field, value)])
                    self.assert_package(result, 3)
                    self.assertEqual(result['projection']['sales_facts'][field]['value'], value)
                    basis = result['projection']['recommendation_basis']
                    self.assertEqual(basis['matched_fields'], [field])
                    self.assertEqual(basis['evidence'][0]['evidence'], value)
                    self.assert_script(result)

    def test_only_duration_keeps_two_courses_without_new_recommendation_questions(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                # Legacy sales-only definitions retain duration in inherited
                # intake slots rather than re-extracting that intake field.
                updates = ([update('duration', '腰疼一个月了')]
                           if 'duration' in REGISTRY[(sop_id, '1')].fields else [])
                result = self.call(self.seed(sop_id), updates, text='腰疼一个月了')
                self.assert_package(result, 2)
                facts = result['projection']['sales_facts']
                self.assertTrue(all(field not in facts for field in RECOMMENDATION_FIELDS))
                self.assertNotIn(result['projection']['question_target'], RECOMMENDATION_FIELDS)
                body = self.assert_script(result)
                self.assertNotIn('之前也反复过吗', body)

    def test_current_negative_correction_replaces_history_before_selection(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                seed = self.seed(sop_id, [update('reported_recurrence', '经常反复')])
                result = self.call(seed, [update('reported_recurrence', '说错了，这是第一次', 'declined')])
                self.assert_package(result, 2)
                self.assertEqual(result['projection']['sales_facts']['reported_recurrence']['status'], 'declined')

    def test_customer_explicit_course_and_bottle_choices_override_recommendation(self):
        for sop_id in PATHS:
            for value, bottles in (('我先买1个疗程', 6), ('我选4个疗程', 24), ('我先买3瓶', 3)):
                with self.subTest(sop_id=sop_id, value=value):
                    result = self.call(self.seed(sop_id), [
                        update('reported_recurrence', '总是反复'), update('package_choice', value)])
                    package = result['projection']['purchase_package']
                    self.assertEqual(package['bottles'], bottles)
                    self.assertEqual(result['projection']['accepted_package'], package['id'])
                    self.assertFalse(result.get('metadata', {}).get('errors'), result.get('metadata'))

    def test_confirmed_customer_package_survives_later_recommendation_facts(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                chosen = self.call(self.seed(sop_id), [update('package_choice', '我先买1个疗程')])
                result = self.call(chosen, [update('reported_recurrence', '补充一下，其实经常反复')])
                self.assert_package(result, 1)
                self.assertEqual(result['projection']['accepted_package'], 'bottles_6')
                self.assertEqual(result['projection']['recommendation_basis']['courses'], 3)
                self.assert_script(result)

    def test_prepared_reuses_recommendation_facts_and_native_run(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                prepared = self.call(self.seed(sop_id), [
                    update('reported_recurrence', '只是轻微疼痛，不过会反复')], action='prepare')
                self.assertEqual([row[0] for row in self.runner.calls], ['analysis'])
                self.assert_package(prepared, 3)
                self.assertFalse(prepared.get('metadata', {}).get('errors'), prepared.get('metadata'))
                payload = copy.deepcopy(self.payload)
                payload.update(action='reply_prepared', prepared=restored(prepared))
                runner = HumanReplyRunner()
                with patch('reception_agent.advance', side_effect=AssertionError('Prepared reply must not re-advance')):
                    result = asyncio.run(handle(payload, runner))
                self.assertEqual([row[0] for row in runner.calls], ['reply'])
                self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
                self.assertEqual(result['run_state'], prepared['run_state'])
                self.assertEqual(result['analysis'], prepared['analysis'])
                self.assert_package(result, 3)
                self.assert_script(result, runner=runner)

    def test_new_analysis_fields_reach_fixed_owner_bodies(self):
        for field, value, scene in (
                ('product_advantage_inquiry', '这个药比别的药好在哪里', 'product_advantages'),
                ('preventive_care_inquiry', '可以用来保健增强体质吗', 'preventive_care'),
                ('coadministration_inquiry', '我还在吃别的药，能不能一起吃', 'other_medication')):
            with self.subTest(field=field):
                result = self.call(updates=[update(field, value)])
                self.assertIn(field, HUMAN_RESPONSE_FIELDS)
                self.assertEqual(result['analysis']['updates'][0]['value'], value)
                self.assertEqual(self.assert_script(result, scene), SOURCE_RESPONSES[scene])
                self.assertIn(field, result['projection']['sales_facts'])
                self.assertIn(field, self.runner.calls[0][2]['allowed_fields'])

    def test_prepared_new_scene_keeps_exact_owner_body_and_analysis_once(self):
        for field, value, scene in (
                ('product_advantage_inquiry', '为什么选这个药', 'product_advantages'),
                ('preventive_care_inquiry', '能增强体质吗', 'preventive_care'),
                ('coadministration_inquiry', '可以和其他药一起吃吗', 'other_medication')):
            with self.subTest(field=field):
                prepared = self.call(updates=[update(field, value)], action='prepare')
                payload = copy.deepcopy(self.payload)
                payload.update(action='reply_prepared', prepared=restored(prepared))
                runner = HumanReplyRunner()
                result = asyncio.run(handle(payload, runner))
                self.assertEqual([row[0] for row in runner.calls], ['reply'])
                self.assertEqual(self.assert_script(result, scene, runner), SOURCE_RESPONSES[scene])

    def test_direct_price_question_keeps_existing_purchase_selection(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                chosen = self.call(self.seed(sop_id), [update('package_choice', '我先买1个疗程')])
                result = self.call(chosen, [update('price_inquiry', '2个疗程多少钱')])
                self.assert_package(result, 1)
                self.assertEqual(result['projection']['answer_package']['courses'], 2)
                self.assertEqual(result['projection']['accepted_package'], 'bottles_6')
                self.assertEqual(result['projection']['sales_facts']['package_choice']['value'], '我先买1个疗程')
                body = self.assert_script(result, 'two_course_price')
                for token in ('852', '1068', '216', '12'):
                    self.assertIn(token, body)

    def test_general_price_question_uses_catalog_overview_without_choosing_package(self):
        result = self.call(updates=[update('price_inquiry', '这个药品多少钱'),
                                    update('price_overview_inquiry', '这个药品多少钱')])
        body = self.assert_script(result, 'price_overview')
        compact = ''.join(body.split())
        for number in (76, 456, 852, 1278):
            self.assertIn(f'{number}元', compact)
        facts = result['projection']['sales_facts']
        for field in ('package_choice', 'package_acceptance', 'quote_confirmation'):
            self.assertNotIn(field, facts)

    def test_unselected_direct_price_question_does_not_bind_consulted_package(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                seed = self.seed(sop_id)
                result = self.call(seed, [update('price_inquiry', '3个疗程多少钱')])
                self.assertEqual(result['projection']['answer_package']['courses'], 3)
                for field in ('accepted_package', 'quoted_package', 'link_package'):
                    self.assertIsNone(result['projection'][field], field)
                for field in ('package_choice', 'package_acceptance', 'quote_confirmation'):
                    self.assertNotIn(field, result['projection']['sales_facts'])
                body = self.assert_script(result, 'two_course_price')
                for token in ('1278', '1602', '324', '18'):
                    self.assertIn(token, body)

    def test_recommendation_never_sets_purchase_acceptance_or_quote(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                result = self.call(self.seed(sop_id), [update('reported_old_injury', '这是我的旧伤')])
                self.assert_package(result, 3)
                for field in ('accepted_package', 'quoted_package', 'link_package'):
                    self.assertIsNone(result['projection'][field], field)
                for field in ('package_choice', 'package_acceptance', 'quote_confirmation'):
                    self.assertNotIn(field, result['projection']['sales_facts'])

    def test_complaint_pause_and_stop_retain_current_sop_text(self):
        for control, text, updates in (
                ('handoff', '我要去315热线投诉你们', [update('complaint_request', '我要去315热线投诉你们')]),
                ('pause', '先暂停', []), ('stop', '不要再联系我', [])):
            with self.subTest(control=control):
                result = self.call(updates=updates, text=text, control=control)
                self.assertEqual(result['projection']['control'], control)
                self.assertEqual(result['reply_text'], CONTROL_TEXTS[control])
                self.assertNotIn('human_response', result)
                self.assertNotIn('specified_reply', self.reply_data())
                self.assertFalse(self.reply_data()['reply_guidance'].get('allow_suffix'))

    def test_refund_keeps_current_script_and_does_not_apply_sales_template(self):
        result = self.call(updates=[
            update('refund_request', '我要退款'),
            update('refund_prescription', '处方没开', 'declined'),
            update('refund_shipped', '药没发', 'declined'),
            update('refund_insists', '直接退')])
        self.assertEqual(result['sop_id'], 'refund_after_sales')
        self.assertEqual(result['reply_text'], SCRIPTS['scene_1_v2'])
        self.assertNotIn('human_response', result)
        self.assertNotIn('specified_reply', self.reply_data())

    def test_first_consultation_transition_keeps_new_recommendation_fields(self):
        values = ('腰部', '一个月', '轻微酸痛', '没有确诊', '没有用药', '没有用过恒古')
        for extra, courses in (([], 2),
                               ([update('reported_recurrence', '不太痛，但总是反复')], 3),
                               ([update('reported_old_injury', '是陈旧骨伤')], 3)):
            with self.subTest(courses=courses, extra=extra):
                updates = [update(field, value) for field, value in zip(FIELDS, values)]
                updates += [update(field, value) for field, value in zip(OPTIONAL,
                            ('受凉不加重', '没有晨僵', '没有旧伤', '活动不受影响'))]
                updates += [update('used_before', '没有用过恒古', 'declined'), *extra]
                result = self.call(updates=updates)
                self.assertEqual(result['sop_id'], 'first_consultation_purchase')
                self.assertEqual(result['previous_sop_run']['sop_id'], 'first_consultation')
                self.assert_package(result, courses)
                self.assert_script(result, 'product_intro')
                for item in extra:
                    self.assertEqual(result['projection']['sales_facts'][item['field']]['value'], item['value'])


if __name__ == '__main__':
    unittest.main()

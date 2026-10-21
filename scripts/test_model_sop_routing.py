from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
"""Full reception round trips with model decisions, without customer APIs."""
import asyncio
import copy
import unittest

from agentscope.state import AgentState
from intake_sop import FIELDS, OPTIONAL
from reception_agent import schema_for, validate_analysis
from reception_test_support import handle
from test_repurchase_sop import Runner, u


class RoutingRunner(Runner):
    def __init__(self, updates=(), decision=None, control='continue'):
        super().__init__(updates, control)
        self.decision = decision

    async def __call__(self, stage, prompt, data, saved):
        raw, state = await super().__call__(stage, prompt, data, saved)
        if stage == 'analysis':
            raw['routing_decision'] = copy.deepcopy(self.decision)
        return raw, state


def decision(target, evidence, source='current'):
    return dict(target_sop_id=target, rationale='结合客户完整对话继续下一步服务',
                evidence=evidence, source=source)


def command(text, saved=None, request='route-1', action='reply'):
    return dict(action=action, binding=dict(scope='model-routing-test', conversation_id='c1',
                request_id=request, through_seq=1 if not saved else saved['binding']['through_seq'] + 1),
                saved=copy.deepcopy(saved), sop_id=saved['sop_id'] if saved else 'first_consultation',
                sop_version='1', has_customer_message=True,
                context=dict(prior_messages=[], new_customer_message=text, business_facts={}, analyses={}))


def completed_updates(history='没有哦', history_status='declined'):
    values = ['腿痛', '一个星期了', '酸痛', '没有哦', '没有用药', history]
    updates = [u(f, value, 'declined' if f == 'diagnosis' else history_status if f == 'product_history' else 'answered')
               for f, value in zip(FIELDS, values)]
    updates.extend(u(f, '已回答' + f) for f in OPTIONAL)
    updates.append(u('used_before', history, history_status))
    return updates


class ModelSopRoutingTests(unittest.TestCase):
    def run_reply(self, updates, target, evidence, action='reply'):
        text = '，'.join(item['value'] for item in updates)
        cmd = command(text, action=action)
        runner = RoutingRunner(updates, decision(target, evidence))
        return cmd, asyncio.run(handle(cmd, runner))

    def test_conversational_no_starts_product_introduction_without_literal_whitelist(self):
        for text in ('没有哦', '没用过呢', '以前没吃过呀'):
            with self.subTest(text=text):
                cmd, result = self.run_reply(completed_updates(text), 'first_consultation_purchase', text)
                self.assertEqual(result['projection']['stage'], 'introduce_product')
                self.assertIn('口服处方药', result['reply_text'])
                self.assertEqual(result['transition']['reason'], 'model_selected_next_sop')
                self.assertIsNone(result['projection']['accepted_package'])
                self.assertFalse(result['projection']['product_introduced'])

    def test_unknown_or_refused_history_starts_neutral_doctor_invitation(self):
        for text, status in (('记不清了', 'unknown'), ('不想说', 'refused')):
            with self.subTest(status=status):
                cmd, result = self.run_reply(completed_updates(text, status), 'internet_hospital_referral', text)
                self.assertEqual(result['projection']['stage'], 'offer_referral')
                self.assertIn('医生评估', result['reply_text'])
                self.assertNotIn('不太适合推荐', result['reply_text'])
                self.assertEqual(result['projection']['sales_facts']['used_before']['status'], status)
                self.assertEqual(result['projection']['question_target'], 'consultation_intent')

    def test_model_route_prepare_reply_and_receipt_stay_on_same_new_run(self):
        for target in ('first_consultation_purchase', 'internet_hospital_referral'):
            with self.subTest(target=target):
                cmd, prepared = self.run_reply(completed_updates(), target, '没有哦', 'prepare')
                reply_cmd = dict(cmd, action='reply_prepared', prepared=prepared)
                result = asyncio.run(handle(reply_cmd, RoutingRunner()))
                self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
                delivered_cmd = dict(cmd, action='delivered', sop_id=result['sop_id'], saved=result,
                                     delivery_receipt={'message_id': 'synthetic-receipt'})
                delivered = asyncio.run(handle(delivered_cmd, RoutingRunner()))
                self.assertEqual(delivered['sop_run_id'], result['sop_run_id'])
                self.assertEqual(delivered['transition'], result['transition'])

    def test_incomplete_collection_does_not_follow_model_route_early(self):
        cmd = command('腿痛')
        result = asyncio.run(handle(cmd, RoutingRunner([u('location', '腿痛')],
                                  decision('first_consultation_purchase', '腿痛'))))
        self.assertEqual(result['sop_id'], 'first_consultation')
        self.assertEqual(result['projection']['question_target'], 'duration')

    def test_stop_blocks_routing(self):
        updates = completed_updates()
        cmd = command('别聊了，' + '，'.join(item['value'] for item in updates))
        result = asyncio.run(handle(cmd, RoutingRunner(updates,
                                 decision('first_consultation_purchase', '没有哦'), 'stop')))
        self.assertEqual(result['sop_id'], 'first_consultation')
        self.assertEqual(result['projection']['control'], 'stop')

    def test_forged_routing_quote_is_rejected(self):
        cmd = command('腿痛')
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(cmd, RoutingRunner([u('location', '腿痛')], decision('internet_hospital_referral', '我已同意问诊')))))

    def test_refused_and_negative_are_separate_in_native_output_schema(self):
        from reception_agent import Update
        self.assertEqual(Update.model_validate(u('used_before', '没有哦', 'declined')).status, 'declined')
        self.assertEqual(Update.model_validate(u('used_before', '不想说', 'refused')).status, 'refused')

    def test_active_medication_flow_can_follow_model_to_doctor(self):
        updates = completed_updates('没用过') + [u('other_medication', '在用其他药'),
                    u('medication_name', '药品甲'), u('medication_orthopedic', '不透露用途', 'refused')]
        cmd, active = self.run_reply(updates, 'first_use_other_medication', '在用其他药')
        self.assertEqual(active['projection']['stage'], 'assess_medication')
        next_cmd = command('那先请医生看看吧', active, 'route-2', 'prepare')
        prepared = asyncio.run(handle(next_cmd, RoutingRunner([], decision(
            'internet_hospital_referral', '那先请医生看看吧'))))
        result = asyncio.run(handle(dict(next_cmd, action='reply_prepared', prepared=prepared), RoutingRunner()))
        self.assertEqual(result['sop_id'], 'internet_hospital_referral')
        self.assertEqual(result['projection']['stage'], 'offer_referral')
        self.assertIn('帮您对接医助问诊', result['reply_text'])
        self.assertEqual(result['previous_sop_run']['sop_id'], 'first_use_other_medication')

    def test_model_selected_sales_branches_execute_instead_of_returning_to_intake(self):
        cases = [
            ('repurchase_positive_feedback', '效果很好', [u('positive_feedback', '效果很好')]),
            ('repurchase_moderate_feedback', '效果一般', [u('moderate_feedback', '效果一般')]),
            ('consultation_negative_feedback', '没有效果', [u('negative_feedback', '没有效果'),
                                                        u('safety_issue', '没有用后不适', 'declined')]),
        ]
        for target, evidence, extra in cases:
            with self.subTest(target=target):
                updates = completed_updates('以前用过恒古', 'answered') + extra
                cmd, result = self.run_reply(updates, target, evidence)
                self.assertEqual(result['sop_id'], target)
                self.assertNotIn(result['projection']['stage'], ('inactive', 'opening_complete'))
                self.assertTrue(result['reply_text'])
                self.assertEqual(result['projection']['slots'], result['previous_sop_run']['projection']['slots'])


if __name__ == '__main__':
    unittest.main()

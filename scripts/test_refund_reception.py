from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target
"""Refund reception integration with native SOP state and an injected model boundary."""
import asyncio
import copy
import json
import unittest

from agentscope.sop import SOPRunState
from agentscope.state import AgentState
from intake_sop import REGISTRY, REFUND_FIELDS
from reception_test_support import advance
from reception_agent import schema_for
from reception_test_support import handle
from refund_sop import SOP_ID, SCRIPTS
from test_repurchase_sop import Runner, u


class RefundReceptionTests(unittest.TestCase):
    def call(self, text, updates=(), saved=None, action='reply', **overrides):
        self.seq = getattr(self, 'seq', 0) + (action != 'delivered')
        binding = (copy.deepcopy(saved['binding']) if action == 'delivered' else
                   dict(scope='refund-integration', conversation_id='c1',
                        request_id=f'refund-{self.seq}', through_seq=self.seq))
        payload = dict(action=action, saved=copy.deepcopy(saved), binding=binding,
                       sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                       has_customer_message=True,
                       context=dict(prior_messages=[], new_customer_message=text,
                                    business_facts={}, analyses={}))
        if action == 'delivered':
            payload['delivery_receipt'] = dict(message_id=f'm-{self.seq}', seq=self.seq)
        payload.update(overrides)
        self.payload = copy.deepcopy(payload)
        self.runner = Runner(updates)
        return asyncio.run(handle(payload, self.runner))

    def entry_updates(self, insists=False):
        updates = [u('refund_request', '我要退款'), u('refund_prescription', '处方没开', 'declined'),
                   u('refund_shipped', '药没发', 'declined')]
        if insists:
            updates.append(u('refund_insists', '直接退'))
        return updates

    def enter(self, action='reply', insists=False):
        return self.call('处方没开，药没发，我要退款' + ('，直接退' if insists else ''),
                         self.entry_updates(insists), action=action)

    def test_unfinished_intake_refund_enters_independent_run(self):
        result = self.enter(insists=True)
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['transition']['reason'], 'customer_refund_requested')
        self.assertNotEqual(result['sop_run_id'], result['previous_sop_run']['sop_run_id'])
        self.assertNotEqual(result['previous_sop_run']['projection']['phase'], 'completed')
        self.assertEqual(result['projection']['sales_facts'], result['previous_sop_run']['projection']['sales_facts'])
        self.assertEqual(result['projection']['slots'], result['previous_sop_run']['projection']['slots'])
        self.assertEqual(result['analysis']['control'], 'continue')
        self.assertEqual(result['reply_text'], SCRIPTS['scene_1_v2'])
        self.assertEqual(result['projection']['fact_basis'], 'customer_messages')
        self.assertEqual(result['projection']['completion_basis'], 'conversation_only')

    def test_each_registered_source_can_enter_refund(self):
        for source in list(REGISTRY):
            if source == (SOP_ID, '1'):
                continue
            with self.subTest(source=source):
                seed = asyncio.run(advance(dict(
                    action='advance', sop_id=source[0], sop_version=source[1],
                    binding=dict(scope='refund-integration', conversation_id='c1', request_id='seed', through_seq=0),
                    has_customer_message=True,
                    analysis=dict(updates=[], control='continue', control_evidence=None, optional_question=None))))
                seed.update(version='reception-v1', agent_state={}, reply_text=None, analysis=None)
                result = self.call('处方没开，药没发，我要退款，直接退', self.entry_updates(True), saved=seed)
                self.assertEqual(result['sop_id'], SOP_ID)
                self.assertEqual(result['previous_sop_run']['sop_id'], source[0])
                self.assertEqual(result['reply_text'], SCRIPTS['scene_1_v2'])

    def test_exact_multi_question_script_has_its_own_native_schema(self):
        result = self.enter()
        self.assertEqual(result['reply_text'], SCRIPTS['scene_1_v1'])
        self.assertGreater(result['reply_text'].count('？'), 1)
        schema = schema_for('reply', dict(sop_id=SOP_ID, projection=result['projection']))
        public_fixture(dict(text=result['reply_text'], asked_target=expected_target(result)))
        self.assertIsNone(schema)
        self.assertEqual(public_fixture(dict(text=result['reply_text'] + '我再帮您复核。', asked_target=expected_target(result))).text, (dict(text=result['reply_text'] + '我再帮您复核。', asked_target=expected_target(result)))["text"])

    def test_prepare_reply_reuses_analysis_and_rejects_text_change(self):
        prepared = self.enter(action='prepare', insists=True)
        payload = dict(self.payload, action='reply_prepared', prepared=prepared)
        runner = Runner()
        reply = asyncio.run(handle(payload, runner))
        self.assertEqual([s for s, _ in runner.calls], ['reply'])
        self.assertEqual(reply['reply_text'], SCRIPTS['scene_1_v2'])
        self.assertEqual(reply['sop_run_id'], prepared['sop_run_id'])
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, Runner(text='我会交售后复核。'))))
        changed = copy.deepcopy(payload)
        changed['context']['new_customer_message'] += '，补充'
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(changed, Runner())))

    def test_prepared_stage_cannot_change_without_customer_evidence(self):
        prepared = self.enter(action='prepare', insists=False)
        forged = copy.deepcopy(prepared)
        step = forged['run_state']['steps'][0]
        step['stage'] = 'scene_1_v2'
        forged['projection'] = REGISTRY[(SOP_ID, '1')].project(SOPRunState.model_validate(forged['run_state']))
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(dict(self.payload, action='reply_prepared', prepared=forged), Runner())))

    def test_consecutive_customer_messages_progress_without_business_receipts(self):
        first = self.enter()
        second = self.call('别劝了，直接退，我要退款',
                           [u('refund_request', '我要退款'), u('refund_insists', '直接退')], saved=first)
        self.assertEqual(second['sop_run_id'], first['sop_run_id'])
        self.assertEqual(second['reply_text'], SCRIPTS['scene_1_v2'])
        self.assertEqual(second['projection']['completion_basis'], 'conversation_only')

    def test_current_state_correction_overrides_prior_customer_statement(self):
        first = self.enter()
        changed = self.call('我看错了，处方已经开了，但药没发，直接退',
                            [u('refund_prescription', '处方已经开了'),
                             u('refund_shipped', '药没发', 'declined'),
                             u('refund_insists', '直接退')], saved=first)
        self.assertEqual(changed['reply_text'], SCRIPTS['scene_2_v2'])
        self.assertEqual(changed['projection']['sales_facts']['refund_prescription']['value'], '处方已经开了')

    def test_business_state_does_not_supply_missing_customer_facts(self):
        result = self.call('我要退款', [u('refund_request', '我要退款')], context=dict(
            new_customer_message='我要退款', prior_messages=[],
            business_facts=dict(prescription_issued=False, shipped=False, paid=True), analyses={}))
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertTrue(result['projection']['stage'].startswith('clarify_'))
        self.assertNotEqual(result['reply_text'], SCRIPTS['scene_1_v2'])

    def test_assistant_or_historical_request_cannot_authorize_new_refund(self):
        generated = assert_public_or_identity(self, lambda: self.call('我要退款', [u('refund_request', '我要退款'), u('refund_shipped', '药没发', 'declined', source='prior:0')], context=dict(new_customer_message='我要退款', prior_messages=[dict(role='assistant', content='药没发')])))
        generated = assert_public_or_identity(self, lambda: self.call('你好', [u('refund_request', '我要退款', source='prior:0')], context=dict(new_customer_message='你好', prior_messages=[dict(role='user', content='我要退款')])))

    def test_complaint_and_explicit_human_still_use_handoff(self):
        for control, updates, text in (
                ('continue', [u('complaint_request', '我要投诉')], '我要投诉'),
                ('handoff', [u('refund_request', '我要退款')], '我要退款，请转人工')):
            payload = dict(action='reply', binding=dict(scope='refund-integration', conversation_id='human',
                           request_id=text, through_seq=1), sop_id='first_consultation', sop_version='1',
                           saved=None, has_customer_message=True,
                           context=dict(new_customer_message=text, prior_messages=[]))
            result = asyncio.run(handle(payload, Runner(updates, control=control)))
            self.assertNotEqual(result['sop_id'], SOP_ID)
            self.assertEqual(result['analysis']['control'], 'handoff')

    def test_model_legacy_refund_handoff_is_corrected(self):
        payload = dict(action='reply', binding=dict(scope='refund-integration', conversation_id='legacy',
                       request_id='legacy-refund', through_seq=1), sop_id='first_consultation', sop_version='1',
                       saved=None, has_customer_message=True,
                       context=dict(new_customer_message='我要退款', prior_messages=[]))
        result = asyncio.run(handle(payload, Runner([u('refund_request', '我要退款')], control='handoff')))
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['analysis']['control'], 'continue')


if __name__ == '__main__':
    unittest.main()

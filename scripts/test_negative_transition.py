from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
"""Native-engine sequencing contracts with synthetic customers and delivery receipts."""
import asyncio
import copy
import unittest
from agentscope.sop import SOPRunState
from reception_agent import validate_transition
from reception_test_support import handle
from intake_sop import FIELDS, OPTIONAL, REGISTRY
import test_repurchase_sop as fixtures
from test_repurchase_sop import Runner, u
from negative_feedback_sop import SOP_ID, can_enter


class NegativeTransitionTests(unittest.TestCase):
    call = fixtures.RepurchaseTests.call
    enter = fixtures.RepurchaseTests.enter

    def completed_updates(self, missing=False):
        values = ['膝盖', '半年', '酸痛', '相关疾病记不清' if missing else '没有确诊', '没用药', '用过恒古']
        return ([u(f, v, 'unknown' if missing and f == 'diagnosis' else 'answered') for f, v in zip(FIELDS, values)]
                + [u(f, f'{f}没有') for f in OPTIONAL])

    def negative_updates(self):
        return [u('used_before', '用过恒古'), u('negative_feedback', '效果不好')]

    def test_feedback_waits_for_first_consultation_to_finish(self):
        initial = self.call(updates=self.negative_updates())
        self.assertEqual(initial['sop_id'], 'first_consultation')
        self.assertEqual(initial['run_state']['phase'], 'awaiting')
        self.assertEqual(initial['projection']['sales_facts']['negative_feedback']['value'], '效果不好')
        self.assertNotIn('transition', initial)
        self.assertEqual(initial['projection']['slots']['product_history']['value'], '用过恒古')
        self.assertEqual(initial['projection']['slots']['product_history']['request_id'], initial['binding']['request_id'])
        original_id = initial['sop_run_id']
        final = self.call(initial, updates=self.completed_updates())
        self.assertEqual(final['sop_id'], SOP_ID)
        self.assertEqual(final['previous_sop_run']['sop_run_id'], original_id)
        self.assertEqual(final['previous_sop_run']['run_state']['phase'], 'completed')
        self.assertEqual(final['previous_sop_run']['projection']['outcome'], 'complete')
        self.assertEqual(final['projection']['sales_facts']['negative_feedback']['request_id'], initial['binding']['request_id'])
        self.assertNotEqual(final['sop_run_id'], original_id)
        self.assertEqual(self.call(final, action='delivered')['sop_id'], SOP_ID)

    def test_complete_and_incomplete_intake_allow_same_turn_transition(self):
        for missing in (False, True):
            with self.subTest(missing=missing):
                result = self.call(updates=self.completed_updates(missing) + self.negative_updates())
                self.assertEqual(result['sop_id'], SOP_ID)
                self.assertEqual(result['previous_sop_run']['projection']['outcome'], 'incomplete' if missing else 'complete')

    def test_late_feedback_after_intake_finishes(self):
        initial = self.call(updates=self.completed_updates())
        self.assertEqual(initial['sop_id'], 'first_consultation')
        self.assertEqual(initial['run_state']['phase'], 'completed')
        result = self.call(initial, updates=self.negative_updates())
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['previous_sop_run']['sop_run_id'], initial['sop_run_id'])

    def test_repurchase_negative_feedback_starts_consultation(self):
        repurchase = self.enter()
        result = self.call(repurchase, updates=[u('negative_feedback', '没有改善')])
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertNotEqual(result['sop_run_id'], repurchase['sop_run_id'])
        self.assertEqual(result['previous_sop_run']['sop_run_id'], repurchase['sop_run_id'])

    def test_prepare_join_preserves_completed_source_without_reanalysis(self):
        prepared = self.call(updates=self.completed_updates() + self.negative_updates(), action='prepare')
        command = dict(copy.deepcopy(self.payload), action='reply_prepared', prepared=prepared)
        runner = Runner()
        result = asyncio.run(handle(command, runner))
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(result['previous_sop_run']['run_state']['phase'], 'completed')
        bad = copy.deepcopy(command)
        bad['prepared']['transition']['reason'] = 'forged'
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(bad, Runner())))

    def test_unfinished_source_cannot_be_forged_in_transition(self):
        result = self.call(updates=self.completed_updates() + self.negative_updates(), action='prepare')
        command = copy.deepcopy(self.payload)
        bad = copy.deepcopy(result)
        old = bad['previous_sop_run']
        old['run_state']['phase'] = 'awaiting'
        old['run_state']['steps'][1]['phase'] = 'awaiting'
        old['run_state']['steps'][1]['outcome'] = 'waiting'
        old['projection'] = REGISTRY[('first_consultation', '1')].project(SOPRunState.model_validate(old['run_state']))
        with self.assertRaisesRegex(ValueError, 'source SOP'):
            validate_transition(command, bad)

    def test_pause_or_unconfirmed_feedback_cannot_enter(self):
        for control in ('pause', 'stop', 'handoff'):
            self.assertEqual(self.call(updates=self.completed_updates()+self.negative_updates(), control=control)['sop_id'], 'first_consultation')
        updates = self.completed_updates()+[u('used_before', '用过恒古'), u('negative_feedback', '可能效果不好', 'unknown')]
        self.assertEqual(self.call(updates=updates)['sop_id'], 'repurchase_positive_feedback')

    def test_entry_requires_ended_phase_and_outcome(self):
        base = dict(phase='completed', outcome='complete', control='continue',
                    sales_facts={u['field']:u for u in self.negative_updates()})
        self.assertTrue(can_enter(base))
        self.assertTrue(can_enter(dict(base, outcome='incomplete')))
        for phase in ('awaiting', 'active', None):
            self.assertFalse(can_enter(dict(base, phase=phase)))
        self.assertFalse(can_enter(dict(base, outcome='waiting')))

    def test_legacy_active_run_with_unfinished_archive_can_continue(self):
        result = self.call(updates=self.completed_updates()+self.negative_updates())
        legacy = result['previous_sop_run']
        legacy['run_state']['phase'] = 'awaiting'
        legacy['run_state']['steps'][1]['phase'] = 'awaiting'
        legacy['run_state']['steps'][1]['outcome'] = 'waiting'
        legacy['projection'] = REGISTRY[('first_consultation', '1')].project(SOPRunState.model_validate(legacy['run_state']))
        delivered = self.call(result, action='delivered')
        continued = self.call(delivered, text='收到')
        self.assertEqual(continued['sop_run_id'], result['sop_run_id'])
        self.assertEqual(continued['previous_sop_run'], legacy)

    def test_existing_negative_run_is_not_restarted(self):
        result = self.call(updates=self.completed_updates()+self.negative_updates())
        old_id = result['sop_run_id']
        result = self.call(result, action='delivered')
        next_turn = self.call(result, text='收到')
        self.assertEqual(next_turn['sop_id'], SOP_ID)
        self.assertEqual(next_turn['sop_run_id'], old_id)
        self.assertEqual(next_turn['previous_sop_run'], result['previous_sop_run'])


if __name__ == '__main__':
    unittest.main()

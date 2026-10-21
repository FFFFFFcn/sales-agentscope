from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
"""Offline replay of actual validation paths; no provider or customer writes."""
import asyncio
import copy
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from agentscope.state import AgentState
from intake_sop import REGISTRY
from reception_agent import validate_analysis
from reception_test_support import handle
from reception_diagnostics import AnalysisValidationError, Trace


class AnalysisEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'trace.jsonl'
        self.trace = Trace(self.path)
        self.payload = dict(action='prepare', binding=dict(scope='fixture', conversation_id='c',
                            request_id='original-r', through_seq=2), saved=None,
                            context=dict(new_customer_message='肩膀酸痛一年多，天气冷了会加重', prior_messages=[]),
                            sop_id='first_consultation', sop_version='1', has_customer_message=True)
        self.trace.bind(self.payload)
        self.raw = dict(updates=[dict(field='location', status='answered', value='肩膀',
                                    evidence='肩膀酸痛一年多', source='current')],
                        control='continue', control_evidence=None, optional_question=None)
        self.definition = REGISTRY[('first_consultation', '1')]

    def rows(self):
        return [json.loads(row) for row in self.path.read_text().splitlines()]

    def test_codes_and_fields_for_every_explicit_rejection(self):
        cases = [
            ('invalid_optional_field', 'optional_question', {'optional_question': 'invalid'}),
            ('control_evidence_not_in_current', 'control_evidence', {'control': 'pause', 'control_evidence': '停止'}),
            ('invalid_field', 'updates.0.field', {'updates': [dict(self.raw['updates'][0], field='invalid')]}),
            ('duplicate_field', 'location', {'updates': self.raw['updates'] * 2}),
            ('invalid_evidence_source', 'location', {'updates': [dict(self.raw['updates'][0], source='assistant')]}),
            ('evidence_not_customer', 'location', {'updates': [dict(self.raw['updates'][0], source='prior:0')]}),
            ('evidence_not_in_source', 'location', {'updates': [dict(self.raw['updates'][0], evidence='膝盖')]}),
            ('value_not_in_evidence', 'location', {'updates': [dict(self.raw['updates'][0], value='膝盖')]}),
            ('missing_field', 'control', {'control': None}),
        ]
        for code, field, changes in cases:
            raw = {**copy.deepcopy(self.raw), **changes}
            if code == 'missing_field':
                del raw['control']
            with self.subTest(code=code):
                with self.assertRaises(AnalysisValidationError) as caught:
                    with self.trace.stage('analysis_validation'):
                        validate_analysis(raw, self.payload['context'], None, self.definition)
                self.assertEqual(caught.exception.validation_code, code)
                row = self.rows()[-1]
                self.assertEqual((row['validation_code'], row['failure_field']), (code, field))
                self.assertEqual(row['binding']['request_id'], 'original-r')
        for fields, expected in [(['location', 'duration'], 'generic_response_multiple_fields'),
                                 (['duration'], 'generic_response_wrong_target')]:
            raw = dict(self.raw, updates=[dict(field=f, status='unknown', value='不知道',
                                              evidence='不知道', source='current') for f in fields])
            with self.assertRaises(AnalysisValidationError) as caught:
                validate_analysis(raw, dict(new_customer_message='不知道'),
                                  {'projection': {'asked': ['location']}}, self.definition)
            self.assertEqual(caught.exception.validation_code, expected)

    def test_prepare_failure_saves_exact_raw_before_validation_and_replays(self):
        raw = copy.deepcopy(self.raw)
        raw['updates'][0]['value'] = '膝盖'
        async def runner(*args):
            return raw, AgentState().model_dump(mode='json')
        with patch('reception_agent.TRACE', self.trace):
            generated = assert_public_or_identity(self, lambda: asyncio.run(handle(self.payload, runner)))
        evidence = Path(str(self.path) + '.analysis.jsonl')
        saved = json.loads(evidence.read_text())
        self.assertEqual(saved['raw_analysis'], raw)
        self.assertEqual(saved['binding'], self.trace.binding)
        self.assertEqual(saved['invocation_id'], self.rows()[-1]['invocation_id'])
        self.assertEqual(stat.S_IMODE(evidence.stat().st_mode), 0o600)
        self.assertNotIn('raw_analysis', self.path.read_text())
        self.assertLess([r['event'] for r in self.rows()].index('analysis_snapshot_saved'),
                        [r['event'] for r in self.rows()].index('stage_failed'))
        with self.assertRaises(AnalysisValidationError) as replay:
            validate_analysis(saved['raw_analysis'], saved['context'], saved['saved'], self.definition)
        self.assertEqual(replay.exception.validation_code, 'value_not_in_evidence')
        self.assertEqual(replay.exception.failure_field, 'location')
        self.assertEqual(replay.exception.update_index, 0)

    def test_success_and_permission_repair(self):
        evidence = Path(str(self.path) + '.analysis.jsonl')
        evidence.touch(mode=0o644)
        os.chmod(evidence, 0o644)
        async def runner(*args):
            return self.raw, AgentState().model_dump(mode='json')
        with patch('reception_agent.TRACE', self.trace):
            result = asyncio.run(handle(self.payload, runner))
        self.assertEqual(result['projection']['slots']['location']['value'], '肩膀')
        self.assertEqual(stat.S_IMODE(evidence.stat().st_mode), 0o600)
        self.assertEqual(json.loads(evidence.read_text())['raw_analysis'], self.raw)

    def test_unwritable_evidence_is_visible_and_does_not_change_validation(self):
        async def runner(*args):
            return self.raw, AgentState().model_dump(mode='json')
        with patch('reception_agent.TRACE', self.trace), patch('reception_diagnostics.os.fsync', side_effect=OSError):
            result = asyncio.run(handle(self.payload, runner))
        self.assertEqual(result['projection']['slots']['location']['value'], '肩膀')
        self.assertTrue(any(r['event'] == 'analysis_snapshot_failed' for r in self.rows()))

    def test_symlink_target_is_not_modified(self):
        target = Path(self.tmp.name) / 'other'
        target.write_text('preserve')
        Path(str(self.path) + '.analysis.jsonl').symlink_to(target)
        self.trace.analysis_snapshot(self.raw, self.payload['context'], None, self.payload)
        self.assertEqual(target.read_text(), 'preserve')
        self.assertEqual(self.rows()[-1]['event'], 'analysis_snapshot_failed')


if __name__ == '__main__':
    unittest.main()

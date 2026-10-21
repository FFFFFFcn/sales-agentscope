"""Cancellation and exact historical evidence checks, without live models."""
import asyncio
import json
import os
import subprocess
import sys
import unittest
from intake_sop import REGISTRY
from reception_agent import validate_analysis, customer_context
from reception_diagnostics import AnalysisValidationError


class InterruptTests(unittest.TestCase):
    def test_only_unanswered_exact_prior_message_is_recovered(self):
        context = dict(new_customer_message='三个月了',
                       prior_messages=[dict(role='user', seq=1, content='膝盖疼'),
                                       dict(role='user', seq=2, content='肩膀疼')],
                       interrupted_customer_messages=[dict(seq=1, content='膝盖疼')])
        raw = dict(updates=[dict(field='location', status='answered', value='膝盖',
                                evidence='膝盖疼', source='prior:0')],
                   control='continue', control_evidence=None, optional_question=None)
        definition = REGISTRY[('first_consultation', '1')]
        saved = dict(projection={})
        self.assertEqual(validate_analysis(raw, context, saved, definition)['updates'][0]['value'], '膝盖')
        context['interrupted_customer_messages'][0]['seq'] = 99
        with self.assertRaises(AnalysisValidationError):
            validate_analysis(raw, context, saved, definition)
        self.assertIn('interrupted_customer_messages', customer_context(dict(context=context)))
        raw.update(control='pause', control_evidence='膝盖疼')
        with self.assertRaises(AnalysisValidationError):
            validate_analysis(raw, context, saved, definition)

    def test_cancel_reaches_async_cleanup_even_with_queued_control(self):
        program = '''import asyncio, sys
import reception_agent as r
async def slow(payload):
    try:
        await asyncio.sleep(60)
    finally:
        print('cleanup_ran', file=sys.stderr)
r.handle = slow
sys.exit(r.main())
'''
        # Both lines arrive together: the first read must not prefetch control.
        result = subprocess.run([sys.executable, '-c', program],
                                input='{}\n{"action":"interrupt"}\n', text=True,
                                capture_output=True, timeout=5,
                                env={**os.environ, 'PYTHONPATH': os.path.dirname(__file__)})
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout)['error'], 'reception_interrupted')
        self.assertIn('cleanup_ran', result.stderr)


if __name__ == '__main__':
    unittest.main()

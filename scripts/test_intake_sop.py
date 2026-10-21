"""Run with .tools/sop-venv/bin/python -m unittest discover -s scripts -p 'test_intake_sop.py'."""
import asyncio
import json
import unittest
from reception_test_support import advance
from intake_sop import FIELDS, OPTIONAL


def update(field, value='客户原话', status='answered', source='current'):
    return {'field': field, 'status': status, 'value': value, 'evidence': value, 'source': source}


class NativeIntakeTests(unittest.TestCase):
    def call(self, saved=None, action='advance', updates=None, control='continue', optional=None,
             request='r1', seq=1, conversation='c1', customer=True, receipt=None):
        payload = {'action': action, 'binding': {'scope': 'test', 'conversation_id': conversation,
                   'request_id': request, 'through_seq': seq}, 'saved': json.loads(json.dumps(saved)) if saved else None,
                   'has_customer_message': customer, 'welcome_receipt': receipt,
                   'analysis': {'updates': updates or [], 'control': control,
                                'control_evidence': '客户明确表示' if control != 'continue' else None,
                                'optional_question': optional}}
        return asyncio.run(advance(payload))

    def test_native_engine_parks_and_restores(self):
        first = self.call(updates=[update('location', '膝盖')])
        self.assertEqual(first['engine'], 'agentscope.sop.SOPEngine')
        self.assertEqual(first['projection']['question_target'], 'duration')
        self.assertEqual(first['run_state']['phase'], 'awaiting')
        self.assertTrue(first['run_state']['steps'][0]['verifications'][0]['passed'])
        restored = self.call(first, request='r2', seq=2, updates=[update('duration', '半年')])
        self.assertEqual(first['run_state']['id'], restored['run_state']['id'])
        self.assertEqual(restored['projection']['slots']['location']['value'], '膝盖')
        self.assertEqual(restored['projection']['question_target'], 'symptoms')
        self.assertEqual(len(restored['run_state']['steps'][1]['verifications']), 0)

    def test_multi_field_one_turn(self):
        result = self.call(updates=[update(f) for f in FIELDS[:4]])
        self.assertIn(result['projection']['question_target'], OPTIONAL)

    def test_unknown_and_refusal_processed(self):
        result = self.call(updates=[update('location'), update('duration', '记不清', 'unknown'),
                                    update('symptoms', '不想说', 'declined')])
        self.assertEqual(result['projection']['question_target'], 'diagnosis')
        final = self.call(result, request='r2', seq=2, updates=[update(f) for f in FIELDS[3:]])
        self.assertEqual(final['projection']['outcome'], 'incomplete')
        self.assertEqual(final['run_state']['phase'], 'completed')

    def test_optional_only_counted_after_delivery(self):
        result = self.call(updates=[update(f) for f in FIELDS], optional='mobility')
        self.assertIn(result['projection']['question_target'], OPTIONAL)
        self.assertEqual(result['projection']['optional_asked_count'], 0)
        self.assertEqual(result['projection']['asked'], [])
        delivered = self.call(result, action='delivered')
        self.assertEqual(delivered['projection']['optional_asked_count'], 1)
        again = self.call(delivered, action='delivered')
        self.assertEqual(again['projection']['optional_asked_count'], 1)
        resumed = self.call(again, request='r2', seq=2, optional='morning_stiffness')
        self.assertIsNone(resumed['projection']['question_target'])
        self.assertEqual(resumed['projection']['outcome'], 'complete')

    def test_first_four_then_one_random_then_final_two(self):
        result = self.call()
        seq = 1
        for field in FIELDS[:4]:
            self.assertEqual(result['projection']['question_target'], field)
            delivered = self.call(result, action='delivered', request=f'r{seq}', seq=seq)
            seq += 1
            result = self.call(delivered, request=f'r{seq}', seq=seq, updates=[update(field)])
        target = result['projection']['question_target']
        self.assertIn(target, OPTIONAL)
        delivered = self.call(result, action='delivered', request=f'r{seq}', seq=seq)
        seq += 1
        result = self.call(delivered, request=f'r{seq}', seq=seq, updates=[update(target)])
        for field in FIELDS[4:]:
            self.assertEqual(result['projection']['question_target'], field)
            delivered = self.call(result, action='delivered', request=f'r{seq}', seq=seq)
            seq += 1
            result = self.call(delivered, request=f'r{seq}', seq=seq, updates=[update(field)])
        self.assertEqual(result['projection']['outcome'], 'complete')
        self.assertEqual(result['run_state']['phase'], 'completed')
        self.assertEqual(result['projection']['optional_asked_count'], 1)
        self.assertEqual(result['projection']['asked'], list(FIELDS[:4]) + [target] + list(FIELDS[4:]))

    def test_random_selection_is_stable_and_varies_across_conversations(self):
        targets = set()
        for i in range(20):
            first = self.call(conversation=f'c{i}', updates=[update(f) for f in FIELDS[:4]])
            repeated = self.call(conversation=f'c{i}', updates=[update(f) for f in FIELDS[:4]])
            target = first['projection']['question_target']
            self.assertIn(target, OPTIONAL)
            self.assertEqual(target, repeated['projection']['question_target'])
            targets.add(target)
        self.assertEqual(targets, set(OPTIONAL))

    def test_unknown_in_first_four_skips_random_but_keeps_final_required(self):
        result = self.call(updates=[update(f) for f in FIELDS[:3]] +
                           [update('diagnosis', '不清楚', 'unknown')])
        self.assertEqual(result['projection']['question_target'], 'medication')

    def test_existing_final_questions_are_not_interrupted_by_random_question(self):
        result = self.call(updates=[update(f) for f in FIELDS[:4]])
        result['run_state']['steps'][1]['asked'] = ['medication']
        result = self.call(result, request='r2', seq=2)
        self.assertEqual(result['projection']['question_target'], 'product_history')

    def test_optional_waits_for_all_answered_not_just_all_processed(self):
        result = self.call(updates=[update(f) for f in FIELDS[:-1]] +
                           [update(FIELDS[-1], '不清楚', 'unknown')], optional='mobility')
        self.assertEqual(result['projection']['outcome'], 'incomplete')
        self.assertIsNone(result['projection']['question_target'])
        self.assertEqual(result['projection']['optional_asked_count'], 0)

    def test_complete_mandatory_collection_chooses_unused_optional_without_suggestion(self):
        result = self.call(updates=[update(f) for f in FIELDS] + [update('aggravation')])
        self.assertIn(result['projection']['question_target'], OPTIONAL[1:])

    def test_purchase_after_required_collection_defers_optional_until_next_turn(self):
        result = self.call(updates=[update(f) for f in FIELDS], control='purchase', optional='mobility')
        self.assertIsNone(result['projection']['question_target'])
        following = self.call(result, request='r2', seq=2, optional='mobility')
        self.assertIn(following['projection']['question_target'], OPTIONAL)

    def test_existing_completed_run_is_not_reopened_for_optional_question(self):
        result = self.call(updates=[update(f) for f in FIELDS])
        result['run_state']['phase'] = 'completed'
        result['run_state']['steps'][1]['phase'] = 'completed'
        result['run_state']['steps'][1]['outcome'] = 'complete'
        result['run_state']['steps'][1]['pending_question'] = None
        following = self.call(result, request='r2', seq=2, optional='mobility')
        self.assertEqual(following['run_state']['phase'], 'completed')
        self.assertEqual(following['projection']['outcome'], 'complete')
        self.assertIsNone(following['projection']['question_target'])

    def test_wrong_delivery_rejected(self):
        result = self.call()
        with self.assertRaisesRegex(ValueError, 'request_id'):
            self.call(result, action='delivered', request='wrong')

    def test_asked_without_answer_not_repeated(self):
        result = self.call()
        delivered = self.call(result, action='delivered')
        next_turn = self.call(delivered, request='r2', seq=2)
        self.assertEqual(next_turn['projection']['question_target'], 'duration')
        self.assertEqual(next_turn['projection']['slots']['location']['missing_reason'], 'asked_without_answer')

    def test_stop_persists(self):
        result = self.call(control='stop')
        self.assertIsNone(result['projection']['question_target'])
        resumed = self.call(result, request='r2', seq=2)
        self.assertEqual(resumed['projection']['control'], 'stop')
        self.assertIsNone(resumed['projection']['question_target'])

    def test_purchase_suppresses_only_current_turn(self):
        result = self.call(control='purchase')
        self.assertIsNone(result['projection']['question_target'])
        resumed = self.call(result, request='r2', seq=2)
        self.assertEqual(resumed['projection']['question_target'], 'location')

    def test_completion_and_customer_correction_preserve_native_phase(self):
        result = self.call(updates=[update(f) for f in FIELDS])
        self.assertIn(result['projection']['question_target'], OPTIONAL)
        delivered = self.call(result, action='delivered')
        result = self.call(delivered, request='r2', seq=2, updates=[update('aggravation')])
        self.assertEqual(result['run_state']['phase'], 'completed')
        self.assertEqual(result['projection']['outcome'], 'complete')
        self.assertTrue(result['run_state']['steps'][1]['verifications'][0]['passed'])
        corrected = self.call(result, request='r3', seq=3, updates=[update('location', '腰部')])
        self.assertEqual(corrected['run_state']['phase'], 'completed')
        self.assertEqual(corrected['projection']['slots']['location']['value'], '腰部')
        self.assertEqual(len(corrected['projection']['slots']['location']['history']), 1)

    def test_cross_conversation_rejected(self):
        result = self.call()
        with self.assertRaisesRegex(ValueError, 'another conversation_id'):
            self.call(result, conversation='c2')

    def test_stale_sequence_rejected(self):
        result = self.call(seq=4)
        with self.assertRaisesRegex(ValueError, 'Stale'):
            self.call(result, seq=3)

    def test_welcome_waits_without_receipt_or_customer(self):
        result = self.call(action='welcome', customer=False)
        self.assertEqual(result['run_state']['steps'][0]['phase'], 'awaiting')
        self.assertIsNone(result['projection']['question_target'])
        accepted = self.call(result, action='welcome', customer=False, receipt={'message_id': 'm1'})
        self.assertEqual(accepted['run_state']['steps'][0]['phase'], 'completed')
        self.assertEqual(accepted['run_state']['steps'][0]['receipt'], {'message_id': 'm1'})
        self.assertIsNone(accepted['projection']['question_target'])

    def test_evidence_required_and_diagnosis_preserved(self):
        result = self.call(updates=[update('diagnosis', '怀疑腰突')])
        self.assertEqual(result['projection']['slots']['diagnosis']['value'], '怀疑腰突')
        with self.assertRaisesRegex(ValueError, 'evidence'):
            self.call(updates=[{'field': 'location', 'status': 'answered'}])


if __name__ == '__main__':
    unittest.main()

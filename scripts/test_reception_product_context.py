from reception_test_support import expected_target
"""Shared product facts reach every reply path; all sessions and runners are synthetic."""
import asyncio
import copy
import unittest

from intake_sop import REGISTRY
from reception_test_support import advance
from reception_agent import CATALOG_FACTS, FIRST_USE_CATALOG, PURCHASE_CATALOG, FIRST_USE_ID, PREVENTIVE_ID, CONSULTATION_PURCHASE_ID, PRODUCT_FACTS_PROMPT
from reception_test_support import handle
from test_natural_reception import RoutingRunner


class ReceptionProductContextTests(unittest.TestCase):
    def command(self, sop_id='first_consultation', version='1'):
        binding = dict(scope='synthetic-product-context', conversation_id=sop_id,
                       request_id='seed', through_seq=0)
        seed = asyncio.run(advance(dict(action='advance', sop_id=sop_id, sop_version=version,
            binding=binding, has_customer_message=True, analysis=dict(
                updates=[], control='continue', control_evidence=None, optional_question=None))))
        seed.update(version='reception-v1', agent_state={}, reply_text=None, analysis=None)
        return dict(action='reply', sop_id=sop_id, sop_version=version, saved=seed,
                    binding=dict(binding, request_id='question', through_seq=1),
                    has_customer_message=True, context=dict(prior_messages=[],
                        new_customer_message='一个疗程可以用多少天', business_facts={}, analyses={}))

    def reply(self, command, action='reply', mode='sop'):
        if action == 'reply_prepared':
            prepared = asyncio.run(handle(dict(command, action='prepare'), RoutingRunner(mode=mode)))
            command = dict(command, action=action, prepared=prepared)
        runner = RoutingRunner(mode=mode)
        result = asyncio.run(handle(command, runner))
        self.assertEqual([call[0] for call in runner.calls],
                         ['reply'] if action == 'reply_prepared' else ['analysis', 'reply'])
        return result, runner

    def test_all_registered_sops_receive_product_facts_in_both_reply_paths(self):
        covered = set()
        for sop_id, version in list(REGISTRY):
            for action in ('reply', 'reply_prepared'):
                for mode in (('sop', 'natural') if action == 'reply' else ('sop',)):
                    with self.subTest(sop_id=sop_id, action=action, mode=mode):
                        result, runner = self.reply(self.command(sop_id, version), action, mode)
                        stage, prompt, data, _ = runner.calls[-1]
                        self.assertEqual(stage, 'reply')
                        self.assertEqual(result['sop_id'], sop_id)
                        self.assertIn(PRODUCT_FACTS_PROMPT, prompt)
                        catalog = data['catalog']
                        self.assertEqual(catalog['product'], '恒古骨伤愈合剂')
                        self.assertEqual(catalog['specification'], '25 mL/瓶')
                        for courses, bottles, days in ((1, 6, 12), (2, 12, 24), (3, 18, 36)):
                            package = next(p for p in catalog['packages'] if p['courses'] == courses)
                            self.assertEqual((package['bottles'], package['days']), (bottles, days))
                        self.assertIn('12天为1个疗程', ''.join(catalog['usage_guide_text'].split()))
                        if mode == 'natural':
                            self.assertIsNone(expected_target(result))
                            self.assertNotIn('response_text', data['projection'])
                        covered.add(sop_id)
        self.assertIn('first_consultation', covered)
        self.assertIn('first_use_other_medication', covered)
        self.assertIn('internet_hospital_referral', covered)
        self.assertIn('consultation_unknown_diagnosis', covered)
        self.assertIn('refund_after_sales', covered)

    def test_prepared_natural_reply_keeps_product_facts_and_held_question(self):
        command = self.command()
        before = copy.deepcopy(command['saved']['projection'])
        result, runner = self.reply(command, 'reply_prepared', 'natural')
        data = runner.calls[-1][2]
        self.assertEqual(data['catalog'], CATALOG_FACTS)
        self.assertIn(PRODUCT_FACTS_PROMPT, runner.calls[-1][1])
        self.assertEqual(result['conversation_state']['mode'], 'natural')
        self.assertEqual(result['conversation_state']['held_question'], before['question_target'])
        self.assertEqual(result['projection']['slots'], before['slots'])
        self.assertEqual(result['projection']['asked'], before['asked'])
        self.assertIsNone(expected_target(result))
        self.assertNotIn('response_text', data['projection'])

    def test_sop_specific_catalog_extensions_are_preserved(self):
        for sop_id, expected in ((FIRST_USE_ID, FIRST_USE_CATALOG),
                                 (PREVENTIVE_ID, FIRST_USE_CATALOG),
                                 (CONSULTATION_PURCHASE_ID, PURCHASE_CATALOG)):
            with self.subTest(sop_id=sop_id):
                _, runner = self.reply(self.command(sop_id))
                self.assertEqual(runner.calls[-1][2]['catalog'], expected)

    def test_caller_catalog_cannot_override_shared_facts_or_mutate_source_context(self):
        command = self.command()
        command['context']['catalog'] = dict(product='旧商品', packages=[dict(courses=1, days=99)])
        original = copy.deepcopy(command)
        _, runner = self.reply(command)
        catalog = runner.calls[-1][2]['catalog']
        self.assertEqual(catalog, CATALOG_FACTS)
        self.assertEqual(command, original)
        async def mutating_runner(stage, prompt, data, saved):
            result = await runner(stage, prompt, data, saved)
            if stage == 'reply':
                data['catalog']['packages'][0]['days'] = 999
                data['catalog']['usage_guide_text'] = 'changed'
            return result
        asyncio.run(handle(self.command(), mutating_runner))
        _, next_runner = self.reply(self.command())
        self.assertEqual(next_runner.calls[-1][2]['catalog'], CATALOG_FACTS)
        self.assertEqual(CATALOG_FACTS['packages'][0]['days'], 2)
        self.assertIn('12天为1个疗程', ''.join(CATALOG_FACTS['usage_guide_text'].split()))

    def test_product_question_does_not_fill_customer_facts_or_choose_a_package(self):
        for action in ('reply', 'reply_prepared'):
            with self.subTest(action=action):
                command = self.command()
                before = copy.deepcopy(command['saved']['projection'])
                result, runner = self.reply(command, action)
                self.assertEqual(result['projection']['slots'], before['slots'])
                self.assertEqual(result['projection']['sales_facts'], before['sales_facts'])
                self.assertEqual(result['projection']['asked'], before['asked'])
                self.assertEqual(result['projection']['question_target'], before['question_target'])
                self.assertIsNone(result['projection'].get('package'))
                analysis = [call for call in runner.calls if call[0] == 'analysis']
                if analysis:
                    self.assertNotIn('catalog', analysis[0][2])


if __name__ == '__main__':
    unittest.main()

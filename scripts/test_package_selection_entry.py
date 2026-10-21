"""Selection-to-entry regressions with native rendering and isolated receipts.

Analysis is injected. No model, customer store, send endpoint or order API is
contacted. Formal messages below are declared synthetic fixture evidence.
"""
import asyncio
import copy
import unittest
from unittest.mock import patch

from agentscope.sop import SOPEngine, SOPRunState
from agentscope.state import AgentState

import reception_agent as reception
import test_human_response_integration as fixtures
from delivery_observations import apply_observations, validate_observations
from first_use_sop import FirstUseState
from intake_sop import OPTIONAL, REGISTRY
from repurchase_sop import CATALOG, ENTRY


PATHS = fixtures.PATHS + ('first_use_other_medication',)
update = fixtures.update


class SelectionRunner:
    def __init__(self, updates=(), observations=(), control='continue'):
        self.updates = list(updates)
        self.observations = list(observations)
        self.control = control
        self.calls = []

    async def __call__(self, stage, prompt, data, saved):
        self.calls.append((stage, prompt, copy.deepcopy(data)))
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            return dict(updates=self.updates, control=self.control,
                        control_evidence=data['new_customer_message'] if self.control != 'continue' else None,
                        optional_question=None, turn_mode='sop',
                        turn_evidence=data['new_customer_message'],
                        delivery_observations=self.observations), state.model_dump(mode='json')
        guidance = data['reply_guidance']
        if guidance.get('fixed_body') and not guidance.get('allow_suffix'):
            # Exercise the actual source-body renderer. It must not need a
            # provider to retain the complete purchase entry.
            with patch.object(reception, 'api_key', side_effect=AssertionError('Offline renderer')):
                return await reception.native_runner(stage, prompt, data, saved)
        body = guidance.get('fixed_body') or data['projection'].get('response_text') or '好的。'
        if guidance.get('allow_suffix'):
            body += '\n\n' + guidance['allowed_followups'][0]
        return body, state.model_dump(mode='json')


class PackageSelectionEntryTests(unittest.TestCase):
    def seed(self, sop_id, *, offered=False, quoted=False, product_question=False):
        extra = ([update('other_medication', '正在用其他药'),
                  update('medication_name', '通络祛痛膏'),
                  update('medication_orthopedic', '治疗骨折恢复')]
                 if sop_id == 'first_use_other_medication' else [])
        fixture = fixtures.HumanResponseIntegrationTests(methodName='runTest')
        result = fixture.seed(sop_id, extra)
        definition = REGISTRY[(sop_id, '1')]
        engine = SOPEngine(definition.factory(dict(action='advance', binding=result['binding'])),
                           state=SOPRunState.model_validate(result['run_state']))
        if sop_id == 'first_use_other_medication':
            state = engine.state.steps[0]
            state.purchase_state = FirstUseState(sales_facts=copy.deepcopy(state.sales_facts),
                inherited_slots=copy.deepcopy(state.inherited_slots), product_introduced=True,
                package=copy.deepcopy(next(item for item in CATALOG if item['bottles'] == 12))).model_dump(mode='json')
        body = '给您介绍恒古骨伤愈合剂。2个疗程共12瓶，24天，852元。'
        actions = ['introduce_product']
        if offered:
            actions.append('offer_package')
            body += '您这次先选这个套餐吗？'
        if quoted:
            actions.append('quote_package')
            body += '您确认选择这个套餐吗？'
        target = 'product_ack' if product_question else 'quote_confirmation' if quoted else 'package_acceptance' if offered else None
        if target:
            actions.append('question')
        source = dict(message_id='synthetic-selection-seed', seq=2, content=body,
                      request_id=result['binding']['request_id'], sop_run_id=result['sop_run_id'],
                      binding=result['binding'], delivery_receipt=dict(message_id='synthetic-selection-seed', seq=2))
        raw = [dict(message_id=source['message_id'], seq=2, action=action, evidence=body,
                    question_target=target if action == 'question' else None,
                    package_id='bottles_12' if action in ('offer_package', 'quote_package') else None)
               for action in actions]
        observations, errors = validate_observations(raw, dict(delivered_advisor_messages=[source]), result['binding'])
        self.assertFalse(errors)
        apply_observations(engine.state.steps[0], observations, result['sop_run_id'], OPTIONAL)
        result.update(run_state=engine.state.model_dump(mode='json'), projection=definition.project(engine.state))
        return result

    def call(self, saved, text, updates=(), *, action='reply', observations=(), messages=(), control='continue'):
        seq = saved['binding']['through_seq'] + 1
        command = dict(action=action, binding={**saved['binding'], 'request_id': f'selection-{seq}',
                                              'through_seq': seq}, saved=copy.deepcopy(saved),
                       sop_id=saved['sop_id'], sop_version='1', has_customer_message=True,
                       context=dict(new_customer_message=text, prior_messages=[], business_facts={}, analyses={},
                                    delivered_advisor_messages=list(messages)))
        runner = SelectionRunner(updates, observations, control)
        with patch.object(reception, 'consultation_purchase_eligible', return_value=False):
            result = asyncio.run(reception.handle(command, runner))
        self.command, self.runner = command, runner
        self.assertFalse(result.get('metadata', {}).get('errors'), result.get('metadata'))
        return result

    def assert_entry(self, result, bottles=12, total=852):
        projection = result['projection']
        self.assertEqual(projection['stage'], 'send_entry')
        self.assertEqual(projection['purchase_package']['bottles'], bottles)
        self.assertEqual(projection['accepted_package'], f'bottles_{bottles}')
        self.assertIsNone(projection['link_package'])
        self.assertIsNone(projection['question_target'])
        self.assertEqual(result['reply_text'].splitlines().count(ENTRY), 1)
        compact = ''.join(result['reply_text'].split())
        for value in (f'{bottles}瓶', f'{total}元', '预约开方'):
            self.assertIn(value, compact)
        self.assertNotIn('是否要链接', result['reply_text'])
        self.assertIn(projection['order_status'], ('unknown', 'unverified'))
        self.assertIn(projection['payment_status'], ('unknown', 'unverified'))

    def test_explicit_quantity_sends_entry_in_the_same_turn_in_all_paths(self):
        for sop_id in PATHS:
            for text, bottles, total in (('那先1个疗程吧', 6, 456), ('我选2个疗程', 12, 852)):
                with self.subTest(sop_id=sop_id, text=text):
                    result = self.call(self.seed(sop_id), text, [update('package_choice', text)])
                    self.assert_entry(result, bottles, total)
                    self.assertEqual(result['human_response']['scene_ids'], ['two_course_price', 'purchase_entry'])

    def test_accepting_a_delivered_recommendation_sends_entry_without_another_confirmation(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                result = self.call(self.seed(sop_id, offered=True), '就这个套餐吧',
                                   [update('package_acceptance', '就这个套餐吧')])
                self.assert_entry(result)

    def test_historical_delivered_quote_only_adds_entry(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                result = self.call(self.seed(sop_id, quoted=True), '好', [update('quote_confirmation', '好')])
                self.assertEqual(result['projection']['stage'], 'send_entry')
                self.assertIn(ENTRY, result['reply_text'])
                self.assertEqual(result['human_response']['scene_ids'], ['purchase_entry'])

    def test_information_and_price_or_duration_questions_do_not_select_or_send(self):
        for sop_id in PATHS:
            for field, text in (('product_ack', '我想先了解这个套餐'),
                                ('price_inquiry', '3个疗程多少钱'),
                                ('package_duration_inquiry', '三个疗程可以吃多久')):
                with self.subTest(sop_id=sop_id, field=field):
                    result = self.call(self.seed(sop_id, offered=True), text, [update(field, text)])
                    self.assertNotIn(ENTRY, result['reply_text'])
                    self.assertIsNone(result['projection']['accepted_package'])
                    self.assertIsNone(result['projection']['link_package'])

    def test_yes_to_product_information_does_not_accept_an_older_package(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                result = self.call(self.seed(sop_id, offered=True, product_question=True), '好',
                                   [update('package_acceptance', '好')])
                self.assertNotIn(ENTRY, result['reply_text'])
                self.assertIsNone(result['projection']['accepted_package'])
                self.assertNotIn('package_acceptance', [item['field'] for item in result['analysis']['updates']])

    def test_prepared_selection_reuses_native_state_and_complete_entry(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                prepared = self.call(self.seed(sop_id), '我选2个疗程',
                                     [update('package_choice', '我选2个疗程')], action='prepare')
                self.assertEqual([item[0] for item in self.runner.calls], ['analysis'])
                runner = SelectionRunner()
                result = asyncio.run(reception.handle({**self.command, 'action': 'reply_prepared',
                                                       'prepared': prepared}, runner))
                self.assert_entry(result)
                self.assertEqual(result['run_state'], prepared['run_state'])
                self.assertEqual([item[0] for item in runner.calls], ['reply'])

    def test_invalid_quantity_and_pause_keep_entry_closed(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                invalid = self.call(self.seed(sop_id, quoted=True), '改成5瓶', [update('package_choice', '改成5瓶')])
                self.assertEqual(invalid['projection']['stage'], 'clarify_package')
                self.assertIsNone(invalid['projection']['purchase_package'])
                self.assertNotIn(ENTRY, invalid['reply_text'])
                paused = self.call(self.seed(sop_id, offered=True), '选2个疗程，先暂停',
                                   [update('package_choice', '选2个疗程')], control='pause')
                self.assertEqual(paused['projection']['control'], 'pause')
                self.assertNotIn(ENTRY, paused['reply_text'])

    def test_only_actual_entry_observation_marks_delivered_and_prevents_repeat(self):
        generated = self.call(self.seed('first_consultation_purchase'), '我选2个疗程',
                              [update('package_choice', '我选2个疗程')])
        receipt = dict(message_id='synthetic-selection-entry', seq=4)
        delivered = asyncio.run(reception.handle(dict(action='delivered', binding=generated['binding'],
            sop_id=generated['sop_id'], sop_version='1', has_customer_message=False,
            saved=generated, delivery_receipt=receipt, delivery_text=generated['reply_text'])))
        self.assertIsNone(delivered['projection']['link_package'])
        self.assertIsNone(delivered['projection']['quoted_package'])
        source = dict(message_id=receipt['message_id'], seq=4, content=generated['reply_text'],
                      request_id=generated['binding']['request_id'], sop_run_id=generated['sop_run_id'],
                      binding=generated['binding'], delivery_receipt=receipt)
        observations = [dict(message_id=source['message_id'], seq=4, action=action,
                             evidence=ENTRY if action == 'send_entry' else generated['reply_text'],
                             package_id='bottles_12', question_target=None)
                        for action in ('quote_package', 'send_entry')]
        result = self.call(delivered, '好的', observations=observations, messages=[source])
        self.assertEqual(result['projection']['stage'], 'wait_order')
        self.assertEqual(result['projection']['link_package'], 'bottles_12')
        self.assertEqual(result['projection']['quoted_package'], 'bottles_12')
        self.assertNotIn(ENTRY, result['reply_text'])
        repeated = self.call(result, '好的', observations=observations, messages=[source])
        self.assertEqual(repeated['run_state']['steps'][0]['delivery_observations'],
                         result['run_state']['steps'][0]['delivery_observations'])


if __name__ == '__main__':
    unittest.main()

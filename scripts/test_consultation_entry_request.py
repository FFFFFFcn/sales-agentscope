from reception_test_support import assert_public_or_identity
from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target
"""Direct consultation-entry requests use configured facts outside referral SOPs."""
import asyncio
import copy
import unittest

from agentscope.state import AgentState
from intake_sop import CONTROL_TEXTS
from reception_agent import CONSULTATION_ENTRY, ENTRY, schema_for
from reception_test_support import handle
from test_reception_agent import update


class EntryRunner:
    def __init__(self, updates=(), text=None, mode='sop', target=None, control='continue'):
        self.updates = list(updates)
        self.text = text or '您可以通过这个入口进入问诊，按页面提示填写资料。\n' + CONSULTATION_ENTRY
        self.mode, self.target, self.control = mode, target, control
        self.calls = []

    async def __call__(self, stage, prompt, data, saved):
        self.calls.append((stage, prompt, copy.deepcopy(data)))
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            result = dict(updates=self.updates, control=self.control,
                          control_evidence=data['new_customer_message'] if self.control != 'continue' else None,
                          optional_question=None, turn_mode=self.mode, turn_evidence=data['new_customer_message'])
        else:
            result = dict(text=self.text, asked_target=self.target)
        return result, state.model_dump(mode='json')


class ConsultationEntryRequestTests(unittest.TestCase):
    def payload(self, text='发一下问诊链接', saved=None, action='reply', request='entry-1'):
        return dict(action=action, binding=dict(scope='isolated-consultation-entry', conversation_id='synthetic-entry',
                    request_id=request, through_seq=1), saved=copy.deepcopy(saved),
                    sop_id='first_consultation', sop_version='1', has_customer_message=True,
                    context=dict(prior_messages=[dict(role='assistant', content='我这边暂时没有问诊链接。')],
                                 new_customer_message=text, business_facts={'product': {'link': ENTRY}},
                                 analyses={'concern': {'ai_action_suggestion': '现有资料中没有问诊链接。'}}))

    def request_runner(self, **kwargs):
        return EntryRunner([update('consultation_entry_request', '发一下问诊链接')], **kwargs)

    def test_direct_entry_uses_configured_link_over_stale_advice_without_consuming_intake(self):
        payload = self.payload()
        original = copy.deepcopy(payload)
        runner = self.request_runner()
        result = asyncio.run(handle(payload, runner))
        data = runner.calls[-1][2]
        self.assertEqual(data['doctor_consultation_entry'], CONSULTATION_ENTRY)
        self.assertTrue(data['consultation_entry_requested'])
        self.assertIsNone(data['projection']['question_target'])
        self.assertEqual(result['conversation_state']['held_question'], 'location')
        self.assertEqual(data['business_facts'], original['context']['business_facts'])
        self.assertEqual(data['analyses'], original['context']['analyses'])
        self.assertEqual(payload, original)
        self.assertIn(CONSULTATION_ENTRY, result['reply_text'])
        self.assertNotIn(ENTRY, result['reply_text'])
        self.assertIsNone(expected_target(result))
        self.assertEqual(result['projection']['asked'], [])
        self.assertIsNone(result['projection']['pending_question'])
        delivered = asyncio.run(handle(dict(payload, action='delivered', saved=result,
                                            delivery_receipt={'message_id': 'synthetic-entry-message'})))
        self.assertEqual(delivered['projection']['asked'], [])
        self.assertEqual(delivered['projection']['optional_asked_count'], 0)

    def test_denial_wrong_doctor_and_missing_parameter_are_rejected(self):
        for text, target in [('我这边暂时没有问诊链接可以发给您。', None),
                             (CONSULTATION_ENTRY.replace('doctorId=865', 'doctorId=866'), None),
                             (CONSULTATION_ENTRY.replace('&safeguardPageReload=1', ''), None)]:
            with self.subTest(text=text):
                generated = assert_public_or_identity(self, lambda: asyncio.run(handle(self.payload(), self.request_runner(text=text, target=target))))

    def test_entry_answers_without_intake_question_and_preserves_the_waiting_target(self):
        text = CONSULTATION_ENTRY + '\n按页面提示填写资料即可。'
        for action in ('reply', 'reply_prepared'):
            with self.subTest(action=action):
                payload = self.payload()
                if action == 'reply_prepared':
                    payload['prepared'] = asyncio.run(handle(dict(payload, action='prepare'), self.request_runner()))
                    payload['action'] = action
                runner = self.request_runner(text=text)
                result = asyncio.run(handle(payload, runner))
                data = runner.calls[-1][2]
                public_fixture(dict(text=text, asked_target=None))
                self.assertEqual(result['reply_text'], text)
                self.assertIsNone(expected_target(result))
                self.assertEqual(result['conversation_state']['held_question'], 'location')
                self.assertEqual(result['projection']['asked'], [])
                delivered = asyncio.run(handle(dict(self.payload(), action='delivered', saved=result,
                    delivery_receipt={'message_id': 'synthetic-entry-with-question'})))
                self.assertEqual(delivered['projection']['asked'], [])
                self.assertEqual(delivered['conversation_state']['held_question'], 'location')

    def test_entry_question_still_uses_the_current_sop_target(self):
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(self.payload(), self.request_runner(text=CONSULTATION_ENTRY + '\n疼痛多久了？', target='duration'))))

    def test_request_is_not_treated_as_natural_detour(self):
        result = asyncio.run(handle(self.payload(), self.request_runner(mode='natural')))
        self.assertEqual(result['conversation_state']['mode'], 'sop')
        self.assertIn(CONSULTATION_ENTRY, result['reply_text'])

    def test_historical_request_does_not_require_a_link_on_an_unrelated_turn(self):
        payload = self.payload(text='今天工作太忙了')
        payload['context']['prior_messages'] = [dict(role='user', content='发一下问诊链接')]
        runner = EntryRunner([update('consultation_entry_request', '发一下问诊链接', source='prior:0')],
                             text='忙起来确实挺累的。', mode='natural')
        result = asyncio.run(handle(payload, runner))
        self.assertFalse(runner.calls[-1][2]['consultation_entry_requested'])
        self.assertNotIn(CONSULTATION_ENTRY, result['reply_text'])

    def test_handoff_still_takes_priority_over_entry_request(self):
        text='发一下问诊链接，我要人工'
        payload=self.payload(text=text)
        runner=EntryRunner([update('consultation_entry_request', '发一下问诊链接')],
                           text=CONTROL_TEXTS['handoff'], control='handoff')
        result=asyncio.run(handle(payload,runner))
        self.assertFalse(runner.calls[-1][2]['consultation_entry_requested'])
        self.assertEqual(result['projection']['control'],'handoff')

    def test_prepared_request_replies_without_repeating_analysis(self):
        payload=self.payload(action='prepare')
        prepared=asyncio.run(handle(payload,self.request_runner()))
        runner=self.request_runner()
        result=asyncio.run(handle(dict(payload,action='reply_prepared',prepared=prepared),runner))
        self.assertEqual([call[0] for call in runner.calls],['reply'])
        self.assertIn(CONSULTATION_ENTRY,result['reply_text'])
        self.assertIsNone(expected_target(result))


if __name__ == '__main__':
    unittest.main()

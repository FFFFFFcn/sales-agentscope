from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target
"""Natural course answers with native schemas and isolated delivery receipts.

Inference is injected. No model provider, customer API, order API or production
database is called; the receipts below are synthetic test evidence only.
"""
import asyncio
import copy
from contextlib import nullcontext
import unittest
from unittest.mock import patch

from agentscope.state import AgentState

from reception_agent import schema_for
from reception_test_support import handle
from repurchase_sop import ENTRY
import test_moderate_feedback_sop as moderate_fixtures
import test_purchase_questions as purchase_fixtures
from test_repurchase_sop import u


FIRST_USE = 'first_use_recommendation'
PURE_ANSWERS = (
    '您问的3个疗程共有18瓶，可以服用36天。您想再了解服用安排，还是套餐价格？',
    '您问的三个疗程共有十八瓶，可以服用三十六天。您想再了解服用安排，还是套餐价格？',
)
ENTRY_ANSWER = (
    '您问的三个疗程共有十八瓶，可以服用三十六天。'
    '您先选的一个疗程是6瓶，可以服用12天，套餐价456元。\n'
    '点下面链接进入下单：\n' + ENTRY + '\n'
    '点击预约开方，选择1个疗程套餐，填写信息和收货地址，提交订单。'
    '页面步骤里，您想先了解预约开方还是填写信息？'
)
ENTRY_ANSWERS = (
    ENTRY_ANSWER,
    ENTRY_ANSWER.replace('6瓶', '六瓶').replace('12天', '十二天'),
    '3个疗程是18瓶，能吃36天。你选的1个疗程是6瓶，能吃12天，套餐价456元。\n'
    + ENTRY + '\n进去点预约开方，选1个疗程6瓶的套餐，核对一下瓶数和金额，'
    '然后填好收货信息提交订单就行。你想先看哪个步骤？',
)


class SchemaReplyRunner:
    """Pass injected replies through the same native tool schema as the model."""

    def __init__(self, updates=(), text='', asked_target='projection'):
        self.updates, self.text, self.asked_target = list(updates), text, asked_target
        self.calls = []
        self.reply_inputs = []

    async def __call__(self, stage, prompt, data, saved):
        self.calls.append(stage)
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            result = dict(updates=self.updates, control='continue',
                          control_evidence=None, optional_question=None)
        else:
            self.reply_inputs.append((prompt, copy.deepcopy(data)))
            target = (data['projection']['question_target'] if self.asked_target == 'projection'
                      else self.asked_target)
            result = self.text
        return result, state.model_dump(mode='json')


class PackageDurationExpressionTests(unittest.TestCase):
    def setUp(self):
        # Compose helpers without inheriting or importing another TestCase into
        # this module's discovery namespace and rerunning its entire suite.
        self.fixture = purchase_fixtures.PurchaseQuestionTests(methodName='runTest')

    def route(self, sop_id):
        # Production may migrate the legacy first-use run to PurchaseState.
        # Keep this run in place so its own reply validator is exercised too.
        return (patch('reception_agent.consultation_purchase_eligible', return_value=False)
                if sop_id == FIRST_USE else nullcontext())

    def turn(self, source, message, updates, reply_text, prepared=False):
        runner = SchemaReplyRunner(updates, reply_text)
        self.fixture.seq = max(getattr(self.fixture, 'seq', 0),
                               source['binding'].get('through_seq') or 0)
        binding = copy.deepcopy(source['binding'])
        binding.update(request_id=f'natural-course-{self.fixture.seq + 1}',
                       through_seq=self.fixture.seq + 1)
        with self.route(source['sop_id']):
            if prepared:
                prepared_result = self.fixture.reception(
                    source, message, updates, action='prepare', runner=runner, binding=binding)
                self.assertEqual(runner.calls, ['analysis'])
                self.assertIsNone(prepared_result['reply_text'])
                self.assertIn('response_text', prepared_result['projection'])
                command = copy.deepcopy(self.fixture.payload)
                command.update(action='reply_prepared', prepared=prepared_result)
                result = asyncio.run(handle(command, runner))
                self.assertEqual(result['sop_run_id'], prepared_result['sop_run_id'])
                self.assertEqual(result['analysis'], prepared_result['analysis'])
            else:
                result = self.fixture.reception(source, message, updates,
                                                runner=runner, binding=binding)
        self.assertEqual(result['sop_id'], source['sop_id'])
        self.assertEqual(result['reply_text'], reply_text)
        self.assertEqual(runner.calls, ['analysis', 'reply'])
        self.assertEqual(len(runner.reply_inputs), 1)
        prompt, data = runner.reply_inputs[0]
        if data.get('specified_reply'):
            self.assertEqual(data['specified_reply']['scene_id'], 'two_course_price')
            self.assertEqual(data['projection']['response_text'], data['specified_reply']['body'])
            self.assertEqual(data['reply_guidance']['fixed_body'], data['specified_reply']['body'])
            self.assertEqual(data['projection']['answer_package']['bottles'], 18)
            self.assertEqual(data['projection']['purchase_package']['bottles'], 6)
        else:
            self.assertNotIn('response_text', data['projection'])
            self.assertIsNone(data['reply_guidance'].get('fixed_body'))
        self.assertNotIn('严格使用projection.response_text全文', prompt)
        # The diagnostic projection remains deterministic and can be restored
        # for prepare validation or delivery without replacing the actual reply.
        self.assertIn('response_text', result['projection'])
        self.assertNotEqual(result['projection']['response_text'], reply_text)
        return result

    def assert_answer_does_not_select(self, source, result, bottles=18, days=36):
        self.assertEqual(result['projection']['stage'], 'answer_package_duration')
        self.assertEqual(result['projection']['answer_package']['bottles'], bottles)
        self.assertEqual(result['projection']['answer_package']['days'], days)
        self.assertIsNone(expected_target(result))
        self.assertNotIn(ENTRY, result['reply_text'])
        before = purchase_fixtures.milestones(source)
        self.assertEqual(purchase_fixtures.milestones(result), before)
        delivered = self.fixture.received(result)
        self.assertEqual(purchase_fixtures.milestones(delivered), before)
        repeated = self.fixture.received(delivered)
        self.assertEqual(repeated['run_state'], delivered['run_state'])
        return delivered

    def assert_distinct_packages(self, result, stage):
        state = purchase_fixtures.purchase_state(result)
        self.assertEqual(result['projection']['stage'], stage)
        self.assertEqual(result['projection']['answer_package']['bottles'], 18)
        self.assertEqual(result['projection']['answer_package']['days'], 36)
        self.assertEqual(state['package']['bottles'], 6)
        self.assertEqual(state['package']['days'], 12)
        self.assertEqual(state['accepted_package'], 'bottles_6')
        self.assertIsNone(state['link_package'])
        self.assertIsNone(state['quoted_package'])
        return state

    def test_all_paths_allow_natural_duration_in_reply_and_prepared_reply(self):
        answers = [('三个疗程可以吃多久', text, 18, 36) for text in PURE_ANSWERS]
        answers.append(('一个疗程可以吃多久',
                        '一个疗程有六瓶，可以服用十二天。您想再了解服用安排，还是套餐价格？',
                        6, 12))
        for sop_id in purchase_fixtures.PATHS:
            for prepared in (False, True):
                for message, text, bottles, days in answers:
                    with self.subTest(sop_id=sop_id, prepared=prepared, text=text):
                        source = self.fixture.selected(sop_id, entry=True)
                        result = self.turn(source, message,
                                           [u('package_duration_inquiry', message)], text, prepared)
                        self.assert_answer_does_not_select(source, result, bottles, days)

    def test_duration_and_price_answer_the_inquired_package_without_changing_choice(self):
        message = '3个疗程可以吃多久，一共多少钱'
        updates = [u('package_duration_inquiry', '3个疗程可以吃多久'),
                   u('price_inquiry', message)]
        reply = ('三个疗程一共十八瓶，可以服用三十六天，套餐价1278元。'
                 '您想再了解服用安排，还是下单步骤？')
        for sop_id in purchase_fixtures.PATHS:
            with self.subTest(sop_id=sop_id):
                source = self.fixture.selected(sop_id, entry=True)
                result = self.turn(source, message, updates, reply, prepared=True)
                self.assertEqual(result['projection']['answer_package']['total'], 1278)
                self.assertEqual(result['projection']['purchase_package']['total'], 456)
                self.assert_answer_does_not_select(source, result)

    def test_duration_and_explicit_choice_keep_answer_and_entry_packages_distinct(self):
        message = '3个疗程可以吃多久，我先买1个疗程'
        updates = [u('package_duration_inquiry', '3个疗程可以吃多久'),
                   u('package_choice', '我先买1个疗程')]
        for sop_id in purchase_fixtures.PATHS:
            for reply in ENTRY_ANSWERS:
                with self.subTest(sop_id=sop_id, reply=reply):
                    source = self.fixture.start(sop_id)
                    result = self.turn(source, message, updates, reply, prepared=True)
                    self.assert_distinct_packages(result, 'send_entry')
                    self.assertIsNone(expected_target(result))
                    self.assertEqual(result['reply_text'].count(ENTRY), 1)
                    delivered = self.fixture.received(result)
                    state = purchase_fixtures.purchase_state(delivered)
                    self.assertEqual(state['link_package'], 'bottles_6')
                    self.assertEqual(self.fixture.received(delivered)['run_state'], delivered['run_state'])

    def test_duration_choice_and_link_keep_selection_bound_to_explicit_choice(self):
        message = '3个疗程可以吃多久，我先买1个疗程，发我链接'
        updates = [u('package_duration_inquiry', '3个疗程可以吃多久'),
                   u('package_choice', '我先买1个疗程'), u('request_link', '发我链接')]
        for sop_id in purchase_fixtures.PATHS:
            for reply in ENTRY_ANSWERS:
                with self.subTest(sop_id=sop_id, reply=reply):
                    result = self.turn(self.fixture.selected(sop_id), message, updates,
                                       reply, prepared=True)
                    self.assert_distinct_packages(result, 'send_entry')
                    self.assertEqual(result['reply_text'].count(ENTRY), 1)
                    self.assertIsNone(expected_target(result))
                    delivered = self.fixture.received(result)
                    self.assertEqual(purchase_fixtures.purchase_state(delivered)['link_package'],
                                     'bottles_6')
                    self.assertEqual(self.fixture.received(delivered)['run_state'], delivered['run_state'])

    def test_moderate_feedback_allows_natural_duration_without_replacing_its_flow(self):
        for prepared in (False, True):
            for select_package, request_link in ((False, False), (True, False), (True, True)):
                stage = 'send_entry' if select_package else 'answer_package_duration'
                replies = ENTRY_ANSWERS if select_package else (PURE_ANSWERS[1],)
                for reply in replies:
                    with self.subTest(prepared=prepared, select_package=select_package,
                                      request_link=request_link, reply=reply):
                        fixture = moderate_fixtures.ModerateFeedbackTests(methodName='runTest')
                        source = fixture.call(fixture.quote(), action='delivered')
                        message = '3个疗程可以吃多久'
                        updates = [u('package_duration_inquiry', message)]
                        if select_package:
                            message += '，我先买1个疗程'
                            updates.append(u('package_choice', '我先买1个疗程'))
                        if request_link:
                            message += '，发我链接'
                            updates.append(u('request_link', '发我链接'))
                        result = self.turn(source, message, updates, reply, prepared)
                        if stage == 'answer_package_duration':
                            self.assert_answer_does_not_select(source, result)
                        else:
                            self.assert_distinct_packages(result, stage)
                            self.assertEqual(result['reply_text'].count(ENTRY), 1)
                            self.assertIsNone(expected_target(result))
                            delivered = self.fixture.received(result)
                            self.assertEqual(purchase_fixtures.purchase_state(delivered)['link_package'], 'bottles_6')

    def test_natural_duration_keeps_business_target_and_complete_entry_guards(self):
        for sop_id in purchase_fixtures.PATHS:
            with self.subTest(sop_id=sop_id, guard='business_target'):
                source = self.fixture.selected(sop_id)
                message = '三个疗程可以吃多久'
                updates = [u('package_duration_inquiry', message)]
                runner = SchemaReplyRunner(updates, PURE_ANSWERS[1], 'package_choice')
                with self.route(sop_id):
                    generated = self.fixture.reception(source, message, updates, runner=runner)
                    self.assertEqual(generated["reply_text"], runner.text)
            with self.subTest(sop_id=sop_id, guard='unsupported_price'):
                source = self.fixture.selected(sop_id)
                message = '三个疗程可以吃多久'
                updates = [u('package_duration_inquiry', message)]
                runner = SchemaReplyRunner(updates, PURE_ANSWERS[1] + '套餐只要1元。')
                with self.route(sop_id):
                    generated = self.fixture.reception(source, message, updates, runner=runner)
                    self.assertEqual(generated["reply_text"], runner.text)
            for guard, bad_reply in (
                    ('complete_entry', ENTRY_ANSWER.replace(ENTRY, 'https://invalid.example/purchase')),
                    ('extra_entry', ENTRY_ANSWER + '\nhttps://invalid.example/purchase')):
                with self.subTest(sop_id=sop_id, guard=guard):
                    source = self.fixture.selected(sop_id)
                    message = '3个疗程可以吃多久，我先买1个疗程，发我链接'
                    updates = [u('package_duration_inquiry', '3个疗程可以吃多久'),
                               u('package_choice', '我先买1个疗程'), u('request_link', '发我链接')]
                    runner = SchemaReplyRunner(updates, bad_reply)
                    with self.route(sop_id):
                        generated = self.fixture.reception(source, message, updates, runner=runner)
                        self.assertEqual(generated["reply_text"], runner.text)

    def test_plain_price_answers_keep_their_existing_body_contract(self):
        message = '3个疗程多少钱'
        updates = [u('price_inquiry', message)]
        for sop_id in purchase_fixtures.PATHS:
            with self.subTest(sop_id=sop_id):
                source = self.fixture.selected(sop_id)
                runner = SchemaReplyRunner(updates, '三个疗程合计十八瓶，总价1278元。')
                with self.route(sop_id):
                    generated = self.fixture.reception(source, message, updates, runner=runner)
                    self.assertEqual(generated["reply_text"], runner.text)

    def test_prepared_natural_answers_reject_forged_catalog_subject_and_milestones(self):
        message = '三个疗程可以吃多久'
        updates = [u('package_duration_inquiry', message)]
        for sop_id in purchase_fixtures.PATHS:
            with self.route(sop_id):
                source = self.fixture.start(sop_id)
                prepared = self.fixture.reception(source, message, updates, action='prepare')
                command = copy.deepcopy(self.fixture.payload)
                command.update(action='reply_prepared', prepared=prepared)
                for mutation in ('days', 'other_catalog_package', 'accepted_package',
                                 'link_package', 'general_entry_delivered'):
                    with self.subTest(sop_id=sop_id, mutation=mutation):
                        bad = self.fixture.self_consistent_tamper(command, mutation)
                        runner = SchemaReplyRunner(text=PURE_ANSWERS[1])
                        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(bad, runner)))
                        self.assertEqual(stages(runner.calls), ['reply'])


if __name__ == '__main__':
    unittest.main()

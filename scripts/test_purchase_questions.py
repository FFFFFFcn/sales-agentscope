from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
from reception_test_support import expected_target
"""Purchase questions with native SOP state and injected, synthetic model output.

These checks do not call a model provider, customer API, order API or production
database. Receipts represent isolated test deliveries, not customer messages.
"""
import asyncio
import copy
from contextlib import nullcontext
import json
import re
import unittest
from unittest.mock import patch

from agentscope.sop import SOPRunState
from intake_sop import REGISTRY
from reception_test_support import advance, legacy_quote
from reception_agent import VERSION
from reception_test_support import handle
from repurchase_sop import CATALOG, ENTRY
from test_repurchase_sop import Runner, u


PATHS = ('first_use_recommendation', 'first_use_other_medication',
         'first_consultation_purchase', 'repurchase_positive_feedback')
MEDICATION = 'first_use_other_medication'
WAIT_TEXT = '您按页面提示操作即可，有不清楚的地方随时告诉我。'


def restored(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def purchase_state(result):
    state = result['run_state']['steps'][0]
    return state.get('purchase_state') or state


def milestones(result):
    state = purchase_state(result)
    names = ('package', 'offered_package', 'quoted_package', 'accepted_package',
             'link_package', 'after_sales_started', 'shipping_answered',
             'receipt_reminder_sent', 'guide_delivered', 'receipt_reported')
    booleans = {'after_sales_started', 'shipping_answered', 'receipt_reminder_sent',
                'guide_delivered', 'receipt_reported'}
    result = {name: copy.deepcopy(state.get(name, False if name in booleans else None))
              for name in names}
    result['general_entry_delivered'] = state.get('general_entry_delivered', False)
    return result


class PurchaseQuestionTests(unittest.TestCase):
    def binding(self):
        self.seq = getattr(self, 'seq', 0) + 1
        return dict(scope='purchase-question-synthetic', conversation_id='pq-c1',
                    request_id=f'pq-{self.seq}', through_seq=self.seq)

    def native(self, saved=None, updates=(), action='advance', sop_id=None,
               inherited_projection=None):
        """Exercise every reducer directly, including the legacy first-use one."""
        binding = copy.deepcopy(saved['binding']) if action == 'delivered' else self.binding()
        command = dict(action=action, binding=binding, saved=restored(saved) if saved else None,
                       sop_id=sop_id or saved['sop_id'], sop_version='1',
                       has_customer_message=True)
        if saved:
            command['saved']['version'] = 'intake-sop-v1'
        if action == 'delivered':
            command['delivery_receipt'] = dict(message_id=f'synthetic-{binding["request_id"]}',
                                               seq=binding['through_seq'])
        else:
            command['analysis'] = dict(updates=list(updates), control='continue')
        if inherited_projection is not None:
            command['inherited_projection'] = copy.deepcopy(inherited_projection)
            command['inherited_sop_id'] = MEDICATION
        result = asyncio.run(advance(command))
        result.update(version=VERSION, agent_state={}, analysis=command.get('analysis'),
                      conversation_state=dict(mode='sop', held_question=None),
                      reply_text=result['projection'].get('response_text'),
                      asked_target=result['projection']['question_target'])
        return restored(result)

    def start(self, sop_id):
        used = sop_id == 'repurchase_positive_feedback'
        facts = {item['field']: item for item in (
            u('used_before', '以前用过恒古' if used else '从未用过恒古',
              'answered' if used else 'declined'),
            u('other_medication', '正在贴万通筋骨贴'),
            u('medication_name', '万通筋骨贴'),
            u('medication_orthopedic', '万通筋骨贴'))}
        if used:
            for item in (u('positive_feedback', '以前吃过后缓解了'),
                         u('repurchase_intent', '想再买'), u('used_courses', '以前用了1个疗程')):
                facts[item['field']] = item
        slots = {field: u(field, value) for field, value in (
            ('location', '腰'), ('duration', '一个月'), ('symptoms', '酸痛'),
            ('diagnosis', '医院说有点腰突'), ('old_injury', '扭伤过'),
            ('medication', '贴万通筋骨贴'),
            ('product_history', '以前用过恒古' if used else '从未用过恒古'))}
        seed = dict(sales_facts=facts, slots=slots, product_introduced=True,
                    control='continue', phase='completed', outcome='complete')
        initial = self.native(sop_id=sop_id, inherited_projection=seed)
        return self.native(initial, action='delivered')

    def selected(self, sop_id, entry=False):
        value = self.native(self.start(sop_id), updates=[u('package_choice', '我先买1个疗程')])
        self.assertEqual(purchase_state(value)['package']['bottles'], 6)
        self.assertEqual(purchase_state(value)['accepted_package'], 'bottles_6')
        if entry:
            value = self.native(value, updates=[u('request_link', '给我购买链接')])
            self.assertEqual(value['projection']['stage'], 'send_entry')
            value = self.native(value, action='delivered')
            self.assertEqual(purchase_state(value)['link_package'], 'bottles_6')
        return value

    def reception(self, saved, text, updates=(), action='reply', runner=None, **extra):
        binding = copy.deepcopy(saved['binding']) if action == 'delivered' else self.binding()
        command = dict(action=action, binding=binding, saved=restored(saved),
                       sop_id=saved['sop_id'], sop_version='1', has_customer_message=True,
                       context=dict(prior_messages=[], new_customer_message=text,
                                    business_facts={}, analyses={}))
        if action == 'delivered':
            command['delivery_receipt'] = dict(message_id=f'synthetic-{binding["request_id"]}',
                                               seq=binding['through_seq'])
        command.update(extra)
        self.payload = copy.deepcopy(command)
        self.runner = runner or Runner(updates)
        return restored(asyncio.run(handle(command, self.runner)))

    def received(self, result):
        async def forbidden(*args):
            raise AssertionError('Delivery must not call an analysis or reply model')
        return self.reception(result, 'synthetic delivery', action='delivered', runner=forbidden)

    def prepared_purchase_command(self, sop_id, source, text, updates):
        # Exercise the legacy FirstUseState validator itself. Production normally
        # migrates it to PurchaseState; that transition is covered separately.
        route = (patch('reception_agent.consultation_purchase_eligible', return_value=False)
                 if sop_id == 'first_use_recommendation' else nullcontext())
        with route:
            prepared = self.reception(source, text, updates, action='prepare')
        self.assertEqual(prepared['sop_id'], sop_id)
        command = copy.deepcopy(self.payload)
        command.update(action='reply_prepared', prepared=restored(prepared))
        runner = Runner()
        reply = asyncio.run(handle(command, runner))
        self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
        self.assertEqual(reply['sop_run_id'], prepared['sop_run_id'])
        return command

    def self_consistent_tamper(self, original, mutation):
        command = copy.deepcopy(original)
        prepared = command['prepared']
        outer = prepared['run_state']['steps'][0]
        business = outer.get('purchase_state') or outer
        if mutation == 'days':
            business['answer_package']['days'] = 999
        elif mutation == 'other_catalog_package':
            business['answer_package'] = copy.deepcopy(next(p for p in CATALOG if p['bottles'] == 6))
        elif mutation in ('accepted_package', 'link_package'):
            # A legitimate default may not have been materialized during this
            # answer. Bind forged milestones to a valid package so the attack
            # cannot be rejected merely for an invalid catalog/package ID pair.
            if business['package'] is None:
                business['package'] = copy.deepcopy(next(p for p in CATALOG if p['bottles'] == 18))
            business[mutation] = business['package']['id']
        elif mutation == 'general_entry_delivered':
            business['general_entry_delivered'] = True
        else:
            raise AssertionError(f'Unknown test mutation: {mutation}')
        definition = REGISTRY[(prepared['sop_id'], prepared['sop_version'])]
        prepared['projection'] = definition.project(SOPRunState.model_validate(prepared['run_state']))
        return command

    def assert_rejected_before_reply(self, command):
        runner = Runner()
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(command, runner)))
        self.assertEqual(stages(runner.calls), ['reply'])

    def assert_answer(self, result, stage, bottles, days=None, total=None):
        projection = result['projection']
        self.assertEqual(projection['stage'], stage)
        self.assertIsNone(projection['question_target'])
        self.assertIsNone(expected_target(result))
        self.assertNotIn(ENTRY, result['reply_text'])
        self.assertNotEqual(result['reply_text'], WAIT_TEXT)
        answer = projection['answer_package']
        self.assertEqual(answer['bottles'], bottles)
        text = re.sub(r'\s+', '', result['reply_text'])
        if days is not None:
            self.assertEqual(answer['days'], days)
            self.assertIn(f'{days}天', text)
        if total is not None:
            self.assertEqual(answer['total'], total)
            self.assertIn(f'{total}元', text)

    def test_all_paths_answer_duration_before_and_after_entry_without_selecting_subject(self):
        for sop_id in PATHS:
            for entry in (False, True):
                with self.subTest(sop_id=sop_id, entry=entry):
                    source = self.selected(sop_id, entry)
                    before = milestones(source)
                    answer = self.native(source, updates=[u('package_duration_inquiry', '三个疗程可以吃多久')])
                    self.assert_answer(answer, 'answer_package_duration', 18, days=36)
                    self.assertEqual(milestones(answer), before)
                    self.assertEqual(answer['sop_run_id'], source['sop_run_id'])
                    sent = self.native(answer, action='delivered')
                    self.assertEqual(milestones(sent), before)
                    self.assertEqual(self.native(sent, action='delivered')['projection'], sent['projection'])

    def test_all_paths_price_quantity_is_not_a_new_order_selection(self):
        for sop_id in PATHS:
            for entry in (False, True):
                with self.subTest(sop_id=sop_id, entry=entry):
                    source = self.selected(sop_id, entry)
                    before = milestones(source)
                    answer = self.native(source, updates=[u('price_inquiry', '3个疗程多少钱')])
                    self.assert_answer(answer, 'price_answer', 18, total=1278)
                    self.assertEqual(milestones(answer), before)
                    sent = self.native(answer, action='delivered')
                    self.assertEqual(sent['run_state']['id'], source['sop_run_id'])
                    self.assertEqual(milestones(sent), before)

    def test_all_paths_general_entry_does_not_assign_default_package_to_customer(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                source = self.start(sop_id)
                before = milestones(source)
                link = self.native(source, updates=[u('request_link', '怎么购买呢')])
                self.assertEqual(link['projection']['stage'], 'send_general_entry')
                self.assertIn(ENTRY, link['reply_text'])
                compact = re.sub(r'\s+', '', link['reply_text'])
                for unchosen in ('3个疗程', '三个疗程', '18瓶', '1278元'):
                    self.assertNotIn(unchosen, compact)
                # The medication branch creates its nested default recommendation
                # on first purchase activity; that does not constitute a choice.
                if before['package'] is None:
                    before['package'] = copy.deepcopy(purchase_state(link).get('package'))
                self.assertEqual(milestones(link), before)
                sent = self.native(link, action='delivered')
                expected = {**before, 'general_entry_delivered': True}
                self.assertEqual(milestones(sent), expected)
                self.assertTrue(sent['projection']['general_entry_delivered'])
                self.assertIsNone(purchase_state(sent)['link_package'])
                self.assertIsNone(purchase_state(sent)['accepted_package'])

    def test_all_paths_explicit_one_course_and_entry_keep_existing_catalog(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                source = self.start(sop_id)
                updates = [u('package_choice', '我选1个疗程'), u('request_link', '发购买链接')]
                # A fresh medication run deliberately hands this combination to
                # the first-use SOP in the reception driver, not in its reducer.
                link = (self.reception(source, '我选1个疗程，发购买链接', updates)
                        if sop_id == MEDICATION else self.native(source, updates=updates))
                self.assertEqual(link['projection']['stage'], 'send_entry')
                self.assertIn(ENTRY, link['reply_text'])
                state = purchase_state(link)
                self.assertEqual((state['package']['bottles'], state['package']['total']), (6, 456))
                self.assertEqual(state['accepted_package'], 'bottles_6')
                self.assertIsNone(state['link_package'])
                sent = self.native(link, action='delivered')
                self.assertEqual(purchase_state(sent)['link_package'], 'bottles_6')

    def test_customer_455_repeated_original_duration_questions_after_general_entry(self):
        source = self.start(MEDICATION)
        link = self.reception(source, '怎么购买呢', [u('request_link', '怎么购买呢')])
        self.assertEqual(link['projection']['stage'], 'send_general_entry')
        current = self.received(link)
        before = milestones(current)
        run_id = current['sop_run_id']
        for text in ('三个疗程可以吃多久', '我问3个疗程可以吃多久'):
            answer = self.reception(current, text, [u('package_duration_inquiry', text)])
            self.assert_answer(answer, 'answer_package_duration', 18, days=36)
            self.assertEqual(answer['sop_id'], MEDICATION)
            self.assertEqual(answer['sop_run_id'], run_id)
            self.assertEqual(answer['conversation_state']['mode'], 'sop')
            self.assertEqual(milestones(answer), before)
            for field in ('location', 'duration', 'symptoms', 'diagnosis', 'medication'):
                self.assertEqual(answer['projection']['slots'][field], source['projection']['slots'][field])
            current = self.received(answer)
            self.assertEqual(milestones(current), before)

    def test_ack_after_duration_or_price_answer_cannot_confirm_previous_quote(self):
        for sop_id in PATHS:
            for field, text in (('package_duration_inquiry', '3个疗程吃多久'),
                                ('price_inquiry', '3个疗程多少钱')):
                with self.subTest(sop_id=sop_id, field=field):
                    source = self.native(legacy_quote(self.selected(sop_id)), action='delivered')
                    self.assertEqual(purchase_state(source)['quoted_package'], 'bottles_6')
                    answer = self.native(source, updates=[u(field, text)])
                    sent = self.native(answer, action='delivered')
                    before = milestones(sent)
                    ack = self.reception(sent, '好的', [u('quote_confirmation', '好的')])
                    self.assertEqual(ack['conversation_state']['mode'], 'natural')
                    self.assertIsNone(expected_target(ack))
                    self.assertNotIn(ENTRY, ack['reply_text'])
                    self.assertEqual(milestones(ack), before)

    def test_old_json_without_new_optional_fields_can_answer_after_entry(self):
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                source = self.selected(sop_id, entry=True)
                old = restored(source)
                state = old['run_state']['steps'][0]
                for target in (state, state.get('purchase_state') or {}, old['projection']):
                    for field in ('general_entry_delivered', 'answer_topics'):
                        target.pop(field, None)
                old['projection'].pop('answer_package', None)
                before = milestones(old)
                answer = self.native(restored(old), updates=[u('package_duration_inquiry', '三个疗程吃多久')])
                self.assert_answer(answer, 'answer_package_duration', 18, days=36)
                self.assertEqual(milestones(answer), before)
                self.assertEqual(answer['sop_run_id'], old['sop_run_id'])

    def test_explicit_choice_duration_and_entry_are_handled_in_the_same_turn(self):
        text = '我要买3个疗程，可以吃多久，发我链接'
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                source = self.start(sop_id)
                updates = [u('package_choice', '我要买3个疗程'),
                           u('package_duration_inquiry', text), u('request_link', '发我链接')]
                link = self.reception(source, text, updates)
                self.assertEqual(link['projection']['stage'], 'send_entry')
                self.assertIn('36天', ''.join(link['reply_text'].split()))
                self.assertIn(ENTRY, link['reply_text'])
                state = purchase_state(link)
                self.assertEqual(state['accepted_package'], 'bottles_18')
                self.assertEqual((state['package']['bottles'], state['package']['total']), (18, 1278))
                self.assertIsNone(state['link_package'])
                self.assertEqual(purchase_state(self.received(link))['link_package'], 'bottles_18')

    def test_recent_comparison_requires_quantity_clarification_despite_existing_choice(self):
        text = '这个能用多久'
        history = [dict(role='user', content='我先买1个疗程'),
                   dict(role='assistant', content='1个疗程和3个疗程是不同的套餐，您可以比较一下。')]
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                source = self.selected(sop_id)
                before = milestones(source)
                context = dict(prior_messages=history, new_customer_message=text,
                               business_facts={}, analyses={})
                clarification = self.reception(source, text, [u('package_duration_inquiry', text)],
                                               context=context)
                projection = clarification['projection']
                self.assertEqual(projection['stage'], 'answer_package_quantity')
                self.assertIsNone(projection['answer_package'])
                self.assertEqual(projection['question_target'], 'package_duration_inquiry')
                self.assertEqual(expected_target(clarification), 'package_duration_inquiry')
                self.assertEqual(clarification['reply_text'].count('？') + clarification['reply_text'].count('?'), 1)
                self.assertNotIn(ENTRY, clarification['reply_text'])
                self.assertEqual(milestones(clarification), before)
                sent = self.received(clarification)
                answer = self.reception(sent, '3个疗程', [u('package_duration_inquiry', '3个疗程')])
                self.assert_answer(answer, 'answer_package_duration', 18, days=36)
                self.assertEqual(milestones(answer), before)

    def test_duration_subject_and_explicit_order_quantity_send_entry_for_selected_quantity(self):
        text = '3个疗程多久，先买1个疗程'
        for sop_id in PATHS:
            with self.subTest(sop_id=sop_id):
                source = self.start(sop_id)
                updates = [u('package_duration_inquiry', '3个疗程多久'),
                           u('package_choice', '先买1个疗程')]
                link = self.reception(source, text, updates)
                projection = link['projection']
                self.assertEqual(projection['stage'], 'send_entry')
                self.assertEqual(projection['answer_package']['bottles'], 18)
                self.assertEqual(purchase_state(link)['package']['bottles'], 6)
                self.assertEqual(purchase_state(link)['accepted_package'], 'bottles_6')
                compact = ''.join(link['reply_text'].split())
                self.assertIn('36天', compact)
                self.assertIn('456元', compact)
                self.assertLess(compact.index('36天'), compact.index('456元'))
                self.assertEqual(link['reply_text'].count(ENTRY), 1)
                self.assertIsNone(expected_target(link))
                self.assertIsNone(purchase_state(link)['quoted_package'])
                self.assertIsNone(purchase_state(link)['link_package'])
                sent = self.received(link)
                self.assertEqual(purchase_state(sent)['link_package'], 'bottles_6')

    def test_prepare_reply_prepared_reuses_answer_and_single_analysis(self):
        for sop_id in (MEDICATION, 'first_consultation_purchase', 'repurchase_positive_feedback'):
            with self.subTest(sop_id=sop_id):
                source = self.selected(sop_id, entry=True)
                before = milestones(source)
                text = '三个疗程可以吃多久'
                prepared = self.reception(source, text, [u('package_duration_inquiry', text)], action='prepare')
                self.assertEqual([stage for stage, _ in self.runner.calls], ['analysis'])
                self.assertIsNone(prepared['reply_text'])
                self.assertEqual(milestones(prepared), before)
                command = copy.deepcopy(self.payload)
                command.update(action='reply_prepared', prepared=restored(prepared))
                runner = Runner()
                answer = restored(asyncio.run(handle(command, runner)))
                self.assertEqual([stage for stage, _ in runner.calls], ['reply'])
                self.assertEqual(answer['analysis'], prepared['analysis'])
                self.assertEqual(answer['binding'], prepared['binding'])
                self.assertEqual(answer['sop_run_id'], source['sop_run_id'])
                self.assert_answer(answer, 'answer_package_duration', 18, days=36)
                self.assertEqual(milestones(self.received(answer)), before)

    def test_prepared_answer_rejects_changed_subject_or_forged_price(self):
        source = self.selected(MEDICATION, entry=True)
        text = '3个疗程多少钱'
        prepared = self.reception(source, text, [u('price_inquiry', text)], action='prepare')
        original = copy.deepcopy(self.payload)
        for change in ('context', 'answer_price'):
            with self.subTest(change=change):
                command = copy.deepcopy(original)
                command.update(action='reply_prepared', prepared=restored(prepared))
                if change == 'context':
                    command['context']['new_customer_message'] = '1个疗程多少钱'
                else:
                    command['prepared']['projection']['answer_package']['total'] = 1
                generated = assert_public_or_identity(self, lambda: asyncio.run(handle(command, Runner())))

    def test_prepared_duration_rejects_self_consistent_catalog_and_subject_tampering(self):
        for sop_id in PATHS:
            source = self.start(sop_id)
            text = '三个疗程可以吃多久'
            command = self.prepared_purchase_command(sop_id, source, text,
                                                      [u('package_duration_inquiry', text)])
            for mutation in ('days', 'other_catalog_package'):
                with self.subTest(sop_id=sop_id, mutation=mutation):
                    tampered = self.self_consistent_tamper(command, mutation)
                    self.assert_rejected_before_reply(tampered)

    def test_prepared_question_rejects_self_consistent_forged_purchase_milestones(self):
        for sop_id in PATHS:
            source = self.start(sop_id)
            text = '三个疗程可以吃多久'
            command = self.prepared_purchase_command(sop_id, source, text,
                                                      [u('package_duration_inquiry', text)])
            for mutation in ('accepted_package', 'link_package', 'general_entry_delivered'):
                with self.subTest(sop_id=sop_id, mutation=mutation):
                    tampered = self.self_consistent_tamper(command, mutation)
                    self.assert_rejected_before_reply(tampered)

    def test_prepared_send_entry_keeps_answer_subject_bound_to_customer_evidence(self):
        for sop_id in PATHS:
            source = self.selected(sop_id)
            text = '我要买3个疗程，可以吃多久，发我链接'
            updates = [u('package_choice', '我要买3个疗程'),
                       u('package_duration_inquiry', text), u('request_link', '发我链接')]
            command = self.prepared_purchase_command(sop_id, source, text, updates)
            self.assertEqual(command['prepared']['projection']['stage'], 'send_entry')
            for mutation in ('days', 'other_catalog_package'):
                with self.subTest(sop_id=sop_id, mutation=mutation):
                    tampered = self.self_consistent_tamper(command, mutation)
                    self.assert_rejected_before_reply(tampered)

    def test_question_misclassified_as_choice_cannot_accept_a_package(self):
        for field, text in (('price_inquiry', '3个疗程多少钱'),
                            ('package_duration_inquiry', '三个疗程可以吃多久')):
            with self.subTest(field=field):
                source = self.start(MEDICATION)
                try:
                    result = self.reception(source, text, [u(field, text), u('package_choice', text)])
                except ValueError:
                    continue
                self.assertIsNone(purchase_state(result).get('accepted_package'))
                self.assertNotEqual(result['projection']['stage'], 'send_entry')
                self.assertNotEqual(result['projection']['sales_facts'].get('package_choice', {}).get('status'),
                                    'answered')


if __name__ == '__main__':
    unittest.main()

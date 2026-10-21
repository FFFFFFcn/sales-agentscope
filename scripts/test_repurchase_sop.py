from reception_test_support import assert_public_or_identity
from reception_test_support import public_fixture, assert_public_outcome, stages
"""Original-message contracts with real SOPEngine, injected model boundary, no business writes."""
import asyncio
import copy
import json
import unittest
from agentscope.state import AgentState
from reception_test_support import handle
from intake_sop import FIELDS, OPTIONAL
from repurchase_sop import SOP_ID, ENTRY, CATALOG, CATALOG_FACTS, package_from, project
from human_response_templates import render_human_response


def u(field, value, status='answered', source='current'):
    return dict(field=field, value=value, evidence=value, status=status, source=source)


def assert_owner_response(test, result, scene_id=None):
    """Check whole owner scripts, including catalog substitutions and order."""
    human = result['human_response']
    scenes = human.get('scene_ids') or [human['scene_id']]
    if scene_id:
        test.assertIn(scene_id, scenes)
    projection = result['projection']
    package = (projection.get('answer_package') or projection.get('purchase_package')
               or projection.get('package'))
    body = '\n\n'.join(render_human_response(scene, package=package,
                      catalog=CATALOG_FACTS, entry=ENTRY) for scene in scenes)
    test.assertEqual(human['body'], body)
    test.assertIn(body, result['reply_text'])
    return body


class Runner:
    def __init__(self, updates=(), control='continue', text=None):
        self.updates, self.control, self.text = list(updates), control, text
        self.calls = []

    async def __call__(self, stage, prompt, data, saved):
        self.calls.append((stage, data))
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            result = dict(updates=self.updates, control=self.control,
                          control_evidence=data['new_customer_message'] if self.control != 'continue' else None,
                          optional_question=None)
        else:
            projection = data['projection']
            from reception_test_support import QUESTIONS
            fallback = projection.get('response_text') or QUESTIONS.get(projection.get('question_target'), '收到')
            if 'response_text' not in projection and projection.get('answer_package'):
                from repurchase_sop import catalog_answer_text
                fallback = catalog_answer_text(projection['answer_package'], projection['answer_topics'])
                package = projection.get('purchase_package')
                if projection['stage'] == 'quote_package':
                    fallback += (f"\n购买套餐共{package['bottles']}瓶，25mL/瓶，{package['days']}天，"
                                 f"原价{package['original_total']}元，套餐价{package['total']}元，省{package['saving']}元，"
                                 f"赠送{package['gift_boxes']}盒田七镇痛膏。您确认选这个套餐吗？")
                elif projection['stage'] == 'send_entry':
                    fallback += (f"\n您点这个链接预约开方：\n{data['product_purchase_entry']}\n"
                                 f"选择{package['courses']}个疗程、{package['bottles']}瓶、{package['total']}元，"
                                 '填写信息和收货地址，提交订单。')
            guidance = data.get('reply_guidance') or {}
            if self.text is None and guidance.get('allow_suffix'):
                candidates = guidance.get('allowed_followups') or ()
                if not candidates:
                    raise AssertionError('An appendable reply requires an approved hook')
                fallback += '\n\n' + candidates[0]
            result = dict(text=self.text if self.text is not None else fallback,
                          asked_target=projection['question_target'])
        return result, state.model_dump(mode='json')


class RepurchaseTests(unittest.TestCase):
    def call(self, saved=None, updates=(), text=None, action='reply', control='continue', **kwargs):
        self.seq = getattr(self, 'seq', 0) + (action != 'delivered')
        if text is None:
            text = '，'.join(x['value'] for x in updates) or '收到'
        payload = dict(action=action, saved=copy.deepcopy(saved),
                       binding=(copy.deepcopy(saved['binding']) if action == 'delivered' else
                                dict(scope='synthetic', conversation_id='c1', request_id=f'r{self.seq}', through_seq=self.seq)),
                       sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                       has_customer_message=True,
                       context=dict(prior_messages=[], new_customer_message=text, business_facts={}, analyses={}))
        if action == 'delivered':
            payload['delivery_receipt'] = dict(message_id=f'm{self.seq}', seq=self.seq)
        payload.update(kwargs)
        self.payload = copy.deepcopy(payload)
        self.runner = Runner(updates, control)
        return asyncio.run(handle(payload, self.runner))

    def enter(self, courses=True, choice=None, action='reply', missing=False, **kwargs):
        values = ['膝盖', '半年', '酸痛', '不清楚' if missing else '没有确诊', '没用药', '用过恒古效果好想复购']
        updates = [u(f, v, 'unknown' if missing and f == 'diagnosis' else 'answered') for f, v in zip(FIELDS, values)]
        updates += [u(f, f'{f}没有') for f in OPTIONAL]
        updates += [u('used_before', '用过恒古'), u('positive_feedback', '效果好'), u('repurchase_intent', '想复购')]
        if courses:
            updates.append(u('used_courses', '已经用了1到3个疗程'))
        if choice:
            updates.append(u('package_choice', choice))
        return self.call(updates=updates, action=action, **kwargs)

    def test_same_turn_handoff_and_preserved_intake(self):
        result = self.enter()
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'offer_package')
        self.assertIn('12 瓶', result['reply_text'])
        self.assertIn('24 天', result['reply_text'])
        assert_owner_response(self, result, 'two_course_recommendation')
        self.assertIn('852', result['reply_text'])
        self.assertIsNone(result['projection']['accepted_package'])
        self.assertIsNone(result['projection']['quoted_package'])
        old = result['previous_sop_run']
        self.assertEqual(old['sop_id'], 'first_consultation')
        self.assertEqual(old['run_state']['phase'], 'completed')
        self.assertNotEqual(result['sop_run_id'], old['sop_run_id'])
        self.assertEqual(result['projection']['slots'], old['projection']['slots'])
        self.assertEqual(result['projection']['sales_facts']['used_courses']['value'], '已经用了1到3个疗程')
        self.assertEqual([s for s, _ in self.runner.calls], ['analysis', 'reply'])
        self.assertEqual(self.runner.calls[-1][1]['catalog']['entry'], ENTRY)

    def test_incomplete_intake_can_handoff(self):
        self.assertEqual(self.enter(missing=True)['sop_id'], SOP_ID)

    def test_unfinished_intake_does_not_handoff(self):
        result = self.call(updates=[u('used_before', '用过'), u('positive_feedback', '效果好'),
                                    u('repurchase_intent', '想复购')])
        self.assertEqual(result['sop_id'], 'first_consultation')

    def test_complete_used_customer_can_enter_followup_without_positive_or_intent(self):
        for absent in ('used_before', 'positive_feedback', 'repurchase_intent'):
            with self.subTest(absent=absent):
                result = self.enter()
                payload = copy.deepcopy(self.payload)
                updates = [x for x in result['analysis']['updates'] if x['field'] != absent]
                actual = asyncio.run(handle(payload, Runner(updates)))
                self.assertEqual(actual['sop_id'], 'first_consultation' if absent == 'used_before' else SOP_ID)
                if absent != 'used_before':
                    self.assertEqual(actual['projection']['stage'], 'collect_duration')
                if absent != 'repurchase_intent':
                    updates.append(u(absent, '没有', 'declined'))
                    payload['context']['new_customer_message'] += '，没有'
                    self.assertEqual(asyncio.run(handle(payload, Runner(updates)))['sop_id'], 'first_consultation')

    def test_pause_and_safety_prevent_entry(self):
        self.assertEqual(self.enter(control='pause')['sop_id'], 'first_consultation')
        base = self.enter()
        updates = base['analysis']['updates'] + [u('safety_issue', '使用后不舒服')]
        payload = copy.deepcopy(self.payload)
        payload['context']['new_customer_message'] += '，使用后不舒服'
        self.assertEqual(asyncio.run(handle(payload, Runner(updates)))['sop_id'], 'first_consultation')

    def test_offer_acceptance_sends_price_and_entry_with_receipt_and_restart(self):
        offer = self.enter(courses=False)
        self.assertEqual(offer['projection']['stage'], 'collect_courses')
        offer = self.call(offer, action='delivered')
        offer = self.call(offer, updates=[u('used_courses', '1-3个疗程')])
        self.assertEqual(offer['projection']['stage'], 'offer_package')
        premature = self.call(offer, updates=[u('package_acceptance', '好')])
        self.assertEqual(premature['projection']['stage'], 'offer_package')
        offer = self.call(offer, action='delivered')
        link = self.call(json.loads(json.dumps(offer)), updates=[u('package_acceptance', '那继续吃看看')])
        self.assertEqual(link['projection']['stage'], 'send_entry')
        assert_owner_response(self, link, 'two_course_price')
        assert_owner_response(self, link, 'purchase_entry')
        self.assertEqual(link['projection']['purchase_package']['gift_boxes'], 1)
        self.assertIsNone(link['projection']['quoted_package'])
        self.assertIsNone(link['projection']['link_package'])
        self.assertIn(ENTRY, link['reply_text'])
        delivered = self.call(link, action='delivered')
        again = self.call(delivered, action='delivered')
        self.assertEqual(delivered['run_state'], again['run_state'])
        self.assertEqual(delivered['projection']['stage'], 'wait_order')
        self.assertEqual(delivered['projection']['quoted_package'], 'bottles_12')
        self.assertEqual(delivered['projection']['link_package'], 'bottles_12')
        next_turn = self.call(delivered, text='我下单了')
        self.assertEqual(next_turn['projection']['stage'], 'wait_order')
        self.assertNotIn(ENTRY, next_turn['reply_text'])
        self.assertEqual(next_turn['projection']['payment_status'], 'unverified')
        self.assertEqual(next_turn['sop_run_id'], link['sop_run_id'])
        self.assertEqual(next_turn['previous_sop_run'], link['previous_sop_run'])

    def test_explicit_package_and_changed_package_reset_delivery_milestones(self):
        entry = self.enter(choice='我买4个疗程')
        self.assertEqual(entry['projection']['stage'], 'send_entry')
        assert_owner_response(self, entry, 'two_course_price')
        assert_owner_response(self, entry, 'purchase_entry')
        self.assertIn('1704元', ''.join(entry['reply_text'].split()))
        self.assertEqual(entry['projection']['purchase_package']['gift_boxes'], 2)
        delivered = self.call(entry, action='delivered')
        changed = self.call(delivered, updates=[u('package_choice', '改成1个疗程'), u('quote_confirmation', '好')])
        self.assertEqual(changed['projection']['stage'], 'send_entry')
        assert_owner_response(self, changed, 'two_course_price')
        self.assertIn('456元', ''.join(changed['reply_text'].split()))
        self.assertIn(ENTRY, changed['reply_text'])
        self.assertIsNone(changed['projection']['quoted_package'])
        self.assertIsNone(changed['projection']['link_package'])

    def test_direct_link_without_selection_uses_general_entry(self):
        result = self.enter(courses=False)
        result = self.call(result, updates=[u('request_link', '发链接')])
        self.assertEqual(result['projection']['stage'], 'send_general_entry')
        self.assertIn(ENTRY, result['reply_text'])
        self.assertIsNone(result['projection']['accepted_package'])
        self.assertIsNone(result['projection']['link_package'])
        for unchosen in ('3个疗程', '18瓶', '1278元'):
            self.assertNotIn(unchosen, result['reply_text'])
        result = self.call(result, action='delivered')
        self.assertTrue(result['projection']['general_entry_delivered'])
        self.assertIsNone(result['projection']['link_package'])
        result = self.call(result, updates=[u('package_choice', '买3瓶'), u('request_link', '发链接')])
        self.assertEqual(result['projection']['stage'], 'send_entry')
        self.assertIn('228元', ''.join(result['reply_text'].split()))

    def test_deferral_persists_until_explicit_purchase_and_safety_blocks(self):
        result = self.enter()
        result = self.call(result, updates=[u('defer_purchase', '用完再买')])
        self.assertEqual(result['projection']['stage'], 'deferred')
        result = self.call(result, text='谢谢')
        self.assertEqual(result['projection']['stage'], 'deferred')
        result = self.call(result, updates=[u('repurchase_intent', '现在想复购')])
        self.assertEqual(result['projection']['stage'], 'offer_package')
        result = self.call(result, updates=[u('safety_issue', '用了不舒服')])
        self.assertEqual(result['projection']['stage'], 'safety')
        result = self.call(result, updates=[u('request_link', '发链接')])
        self.assertEqual(result['projection']['stage'], 'safety')

    def test_history_only_customer_facts_and_late_intent(self):
        old = self.call(updates=[u('location', '膝盖')])
        prior = [dict(role='user', content='用过恒古，效果好，已经用了2个疗程')]
        updates = [u(f, '不知道', 'unknown') for f in FIELDS[1:]]
        # Distinct explicit field-qualified answers avoid generic multi-slot refusal.
        updates = [u(f, f'{f}不知道', 'unknown') for f in FIELDS[1:]]
        updates += [u('used_before', '用过恒古', source='prior:0'),
                    u('positive_feedback', '效果好', source='prior:0'),
                    u('used_courses', '已经用了2个疗程', source='prior:0'), u('repurchase_intent', '想复购')]
        result = self.call(old, updates=updates, context=dict(prior_messages=prior,
                         new_customer_message='，'.join(x['value'] for x in updates if x['source'] == 'current')))
        self.assertEqual(result['sop_id'], SOP_ID)
        self.assertEqual(result['projection']['stage'], 'offer_package')
        prior[0]['role'] = 'assistant'
        generated = assert_public_or_identity(self, lambda: self.call(old, updates=updates, context=dict(prior_messages=prior, new_customer_message='，'.join((x['value'] for x in updates if x['source'] == 'current')))))

    def test_prepare_join_handoff_no_reanalysis_and_tamper_rejected(self):
        prepared = self.enter(action='prepare')
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        runner = Runner()
        result = asyncio.run(handle(payload, runner))
        self.assertEqual([s for s, _ in runner.calls], ['reply'])
        self.assertEqual(result['sop_run_id'], prepared['sop_run_id'])
        self.assertEqual(result['previous_sop_run'], prepared['previous_sop_run'])
        bad = copy.deepcopy(payload)
        bad['prepared']['transition']['from_sop_run_id'] = 'forged'
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(bad, Runner())))

    def test_catalog_totals_and_all_package_quotes(self):
        self.assertEqual(len(CATALOG), 10)
        for package in CATALOG:
            with self.subTest(package=package['id']):
                self.assertEqual(package['total'], package['bottles'] * package['unit_price'])
                self.assertEqual(package['saving'], package['original_total'] - package['total'])
                result = self.enter(choice=f"买{package['bottles']}瓶")
                self.assertEqual(result['projection']['package'], package)
                self.assertIn(f"{package['total']}元", ''.join(result['reply_text'].split()))
                if package['courses']:
                    assert_owner_response(self, result, 'two_course_price')

    def test_unsupported_change_cannot_send_old_package(self):
        quote = self.enter(choice='买2个疗程')
        quote = self.call(quote, action='delivered')
        changed = self.call(quote, updates=[u('package_choice', '改成8个疗程')])
        self.assertEqual(changed['projection']['stage'], 'clarify_package')
        self.assertIsNone(changed['projection']['package'])
        link = self.call(changed, updates=[u('request_link', '发链接')])
        self.assertEqual(link['projection']['stage'], 'clarify_package')
        self.assertNotIn(ENTRY, link['reply_text'])

    def test_historical_deferral_prevents_promotion(self):
        result = self.enter()
        prior = [dict(role='user', content='暂时不买')]
        result = self.call(result, updates=[u('defer_purchase', '暂时不买', source='prior:0')],
                           context=dict(prior_messages=prior, new_customer_message='谢谢'))
        self.assertEqual(result['projection']['stage'], 'deferred')

    def test_new_repurchase_cannot_skip_first_consultation(self):
        with self.assertRaisesRegex(ValueError, 'completed first consultation'):
            self.call(sop_id=SOP_ID)

    def test_chinese_quantities_and_ambiguous_ranges(self):
        for text, bottles in [('十二瓶', 12), ('三十六瓶', 36), ('四十二瓶', 42),
                              ('二十四瓶', 24), ('三十瓶', 30), ('两个疗程', 12)]:
            self.assertEqual(package_from(text)['bottles'], bottles)
        self.assertIsNone(package_from('1-3个疗程'))
        self.assertIsNone(package_from('八个疗程'))
        for text in ('1.5个疗程', '-1个疗程', '12瓶或18瓶'):
            self.assertIsNone(package_from(text))
        self.assertEqual(package_from('2个疗程12瓶')['bottles'], 12)

    def test_prepared_package_cannot_override_owner_catalog(self):
        from agentscope.sop import SOPRunState
        prepared = self.enter(choice='买2个疗程', action='prepare')
        prepared['run_state']['steps'][0]['package']['total'] = 1
        prepared['projection'] = project(SOPRunState.model_validate(prepared['run_state']))
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, Runner())))

    def test_wrong_link_or_price_fails_draft(self):
        prepared = self.enter(choice='买2个疗程', action='prepare')
        payload = copy.deepcopy(self.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        generated = assert_public_or_identity(self, lambda: asyncio.run(handle(payload, Runner(text='12 瓶，只要 1 元。'))))


if __name__ == '__main__':
    unittest.main()

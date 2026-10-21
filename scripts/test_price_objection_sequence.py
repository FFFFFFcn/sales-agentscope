"""Offline price-objection dialogues through the real SOPEngine.

Customer analysis and public reply generation are injected. Synthetic formal
advisor messages are observed separately from delivery receipts. These tests
never call a model provider, customer API, order API, or business database.
"""
import asyncio
import copy
import json
import re
import unittest

from agentscope.sop import SOPEngine, SOPRunState
from agentscope.state import AgentState

from delivery_observations import apply_observations, validate_observations
from intake_sop import FIELDS, OPTIONAL, REGISTRY, advance as native_advance
from reception_agent import VERSION, handle as production_handle
from reception_test_support import handle, legacy_quote
from repurchase_sop import CATALOG, CATALOG_FACTS, ENTRY
from human_response_templates import render_human_response


FLOW_IDS = (
    'first_consultation_purchase',
    'repurchase_positive_feedback',
    'repurchase_moderate_feedback',
    'first_use_other_medication',
)


def fact(field, value, status='answered'):
    return dict(field=field, value=value, evidence=value, status=status, source='current')


def restored(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def purchase_state(result):
    step = result['run_state']['steps'][0]
    return step.get('purchase_state') or step


def compact(value):
    return re.sub(r'\s+', '', value)


class OfflineRunner:
    """A plaintext reply boundary; no reply validation or hidden observation."""

    def __init__(self, updates=(), public_text=None):
        self.updates = list(updates)
        self.public_text = public_text

    async def __call__(self, stage, prompt, data, saved):
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            result = dict(updates=copy.deepcopy(self.updates), control='continue',
                          control_evidence=None, optional_question=None)
        else:
            result = (self.public_text if self.public_text is not None
                      else data['projection'].get('response_text', '收到'))
            if not result and data['projection'].get('answer_package'):
                from repurchase_sop import catalog_answer_text
                result = catalog_answer_text(data['projection']['answer_package'],
                                             data['projection']['answer_topics'])
        return result, state.model_dump(mode='json')


class Dialogue:
    def __init__(self):
        self.seq = 0

    def reply(self, saved=None, updates=(), text=None, public_text=None):
        self.seq += 1
        payload = dict(action='reply', saved=restored(saved) if saved else None,
                       binding=dict(scope='synthetic-price-objection', conversation_id='c1',
                                    request_id=f'r{self.seq}', through_seq=self.seq),
                       sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                       has_customer_message=True,
                       context=dict(prior_messages=[], business_facts={}, analyses={},
                                    new_customer_message=(text if text is not None else
                                        '，'.join(item['value'] for item in updates) or '收到')))
        return asyncio.run(handle(payload, OfflineRunner(updates, public_text)))

    def receipt_only(self, result, body=None):
        """Record actual text and receipt without inventing an action observation."""
        if body is None:
            body = result.get('reply_text')
            if body is None:
                body = result['run_state']['steps'][0].get('delivered_texts', {}).get(
                    result['binding']['request_id'])
        receipt = dict(message_id=f"formal-{result['binding']['request_id']}",
                       seq=result['binding']['through_seq'],
                       scope=result['binding']['scope'], conversation_id='c1')
        payload = dict(action='delivered', saved=restored(result),
                       binding=copy.deepcopy(result['binding']), sop_id=result['sop_id'],
                       sop_version='1', has_customer_message=False, context={},
                       delivery_text=body, delivery_receipt=receipt)
        delivered = asyncio.run(production_handle(payload, OfflineRunner()))
        return delivered, receipt, body

    def native_first_use_reply(self, saved=None, updates=()):
        """Restore a legacy first-use run without invoking the route being tested."""
        self.seq += 1
        native_saved = restored(saved) if saved else None
        if native_saved:
            native_saved['version'] = 'intake-sop-v1'
        analysis = dict(updates=list(updates), control='continue',
                        control_evidence=None, optional_question=None)
        payload = dict(action='advance', saved=native_saved,
                       binding=dict(scope='synthetic-price-objection', conversation_id='c1',
                                    request_id=f'r{self.seq}', through_seq=self.seq),
                       sop_id='first_use_recommendation', sop_version='1',
                       has_customer_message=True, analysis=analysis,
                       context=dict(prior_messages=[], new_customer_message='，'.join(
                           item['value'] for item in updates), business_facts={}, analyses={}))
        result = asyncio.run(native_advance(payload))
        body = result['projection'].get('response_text')
        if not body and result['projection'].get('answer_package'):
            from repurchase_sop import catalog_answer_text
            body = catalog_answer_text(result['projection']['answer_package'],
                                       result['projection']['answer_topics'])
        result.update(version=VERSION, agent_state={}, analysis=analysis,
                      reply_text=body)
        return result

    def observe(self, result, action):
        """Explicitly observe this fixture's formal body, never pending_action."""
        delivered, receipt, body = self.receipt_only(result)
        if not isinstance(body, str) or not body.strip():
            raise AssertionError('A formal message must have an actual body')
        package = result['projection'].get('purchase_package') or result['projection'].get('package')
        source = dict(message_id=receipt['message_id'], seq=receipt['seq'], content=body,
                      request_id=result['binding']['request_id'], sop_run_id=result['sop_run_id'],
                      binding=copy.deepcopy(result['binding']), delivery_receipt=receipt)
        observation = dict(message_id=receipt['message_id'], seq=receipt['seq'], action=action,
                           evidence=body, question_target=None,
                           package_id=package['id'] if package else None)
        observations, errors = validate_observations([observation],
                dict(delivered_advisor_messages=[source]), result['binding'])
        if errors:
            raise AssertionError(f'Fixture observation is invalid: {errors}')
        definition = REGISTRY[(result['sop_id'], result['sop_version'])]
        engine = SOPEngine(definition.factory(dict(action='advance', binding=result['binding'])),
                           state=SOPRunState.model_validate(delivered['run_state']))
        for state in engine.state.steps:
            apply_observations(state, observations, engine.state.id, OPTIONAL)
        delivered['run_state'] = engine.state.model_dump(mode='json')
        delivered['projection'] = definition.project(engine.state)
        return restored(delivered)

    def initial_updates(self, sop_id):
        repeat = sop_id != 'first_consultation_purchase'
        history = '以前用过恒古' if repeat else '本品使用经历不清楚'
        values = ('膝盖', '半年', '酸痛', '没有确诊', '没用药', history)
        updates = [fact(field, value) for field, value in zip(FIELDS, values)]
        updates += [fact(field, field + '没有') for field in OPTIONAL]
        updates += [fact('used_before', history, 'answered' if repeat else 'unknown')]
        if sop_id == 'repurchase_positive_feedback':
            updates += [fact('positive_feedback', '效果好'), fact('repurchase_intent', '想复购'),
                        fact('used_courses', '已经用了2个疗程')]
        elif sop_id == 'repurchase_moderate_feedback':
            updates += [fact('moderate_feedback', '效果一般'),
                        fact('current_discomfort', '我现在还是膝盖痛不舒服')]
        return updates

    def quote(self, sop_id, bottles=12):
        if sop_id == 'first_use_other_medication':
            initial = self.reply(updates=[fact('location', '膝盖'), fact('symptoms', '酸痛'),
                fact('used_before', '没使用过恒古', 'declined'),
                fact('other_medication', '有在用其他的药'), fact('medication_name', '三七伤药片'),
                fact('medication_orthopedic', '三七伤药片')])
            initial = self.observe(initial, 'introduce_product')
            explained = self.reply(initial, updates=[fact('suitability_inquiry', '我可以吃的是吧')])
            explained = self.observe(explained, 'explain_product')
            quoted = self.reply(explained, updates=[fact('package_choice', f'我买{bottles}瓶')])
        else:
            updates = self.initial_updates(sop_id)
            updates.append(fact('package_choice', f'我买{bottles}瓶'))
            quoted = self.reply(updates=updates)
        quoted = legacy_quote(quoted)
        if quoted['sop_id'] != sop_id or quoted['projection']['stage'] != 'quote_package':
            raise AssertionError(f"Expected {sop_id} quote, got {quoted['sop_id']} / "
                                 f"{quoted['projection']['stage']}")
        return self.observe(quoted, 'quote_package')

    def objection(self, saved, text='太贵了', **kwargs):
        return self.reply(saved, updates=[fact('price_objection', text)], **kwargs)

    def closed(self, sop_id):
        first = self.observe(self.objection(self.quote(sop_id)), 'price_objection')
        close = self.reply(first, updates=[fact('defer_purchase', '我不买了')])
        return self.observe(close, 'close_price_objection')


class PriceObjectionSequenceTests(unittest.TestCase):
    def assert_stage(self, result, stage, step):
        self.assertEqual(result['engine'], 'agentscope.sop.SOPEngine')
        self.assertEqual(result['projection']['stage'], stage)
        self.assertEqual(purchase_state(result)['price_objection_step'], step)

    def assert_owner_price_response(self, result):
        projection = result['projection']
        package = (projection.get('answer_package') or projection.get('purchase_package')
                   or projection.get('package') or next(p for p in CATALOG if p.get('courses') == 2))
        self.assertIn(render_human_response('price_objection', package=package, catalog=CATALOG_FACTS),
                      result['reply_text'])
        self.assertEqual(result['human_response']['scene_id'], 'price_objection')
        self.assertEqual(result['human_response']['package_id'], package['id'])
        return package

    def test_four_flows_follow_observed_value_budget_and_explicit_decline(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                quoted = dialogue.quote(sop_id)
                first = dialogue.objection(quoted)
                self.assert_stage(first, 'price_objection', 1)
                self.assertEqual(self.assert_owner_price_response(first)['id'], 'bottles_12')
                self.assertEqual(purchase_state(first)['price_objection_delivered_step'], 0)
                first = dialogue.observe(first, 'price_objection')
                self.assertEqual(purchase_state(first)['price_objection_delivered_step'], 1)
                self.assertEqual(first['run_state'], dialogue.observe(first, 'price_objection')['run_state'])
                second = dialogue.objection(restored(first), '还是贵，预算有限')
                self.assert_stage(second, 'discuss_budget', 2)
                for fragment in ('1个疗程', '按瓶购买'):
                    self.assertIn(fragment, second['reply_text'])
                self.assertEqual(second['projection']['package']['id'], 'bottles_12')
                second = dialogue.observe(second, 'discuss_budget')
                self.assertEqual(purchase_state(second)['price_objection_delivered_step'], 2)
                self.assertEqual(second['run_state'], dialogue.observe(second, 'discuss_budget')['run_state'])
                third = dialogue.reply(restored(second), updates=[
                    fact('price_objection', '仍然太贵'), fact('defer_purchase', '不想购买了')])
                self.assert_stage(third, 'close_price_objection', 3)
                for fragment in ('预算情况不一样', '咨询医生', '关节保暖'):
                    self.assertIn(fragment, third['reply_text'])
                third = dialogue.observe(third, 'close_price_objection')
                self.assertEqual(purchase_state(third)['price_objection_delivered_step'], 3)
                self.assertEqual(third['run_state'], dialogue.observe(third, 'close_price_objection')['run_state'])
                self.assertEqual(third['sop_run_id'], quoted['sop_run_id'])

    def test_generated_drafts_and_receipt_only_do_not_consume_the_next_reply(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                first = dialogue.objection(dialogue.quote(sop_id))
                regenerated = dialogue.objection(first, '还是贵')
                self.assert_stage(regenerated, 'price_objection', 1)
                received, _, _ = dialogue.receipt_only(first)
                self.assertEqual(purchase_state(received)['price_objection_delivered_step'], 0)
                again = dialogue.objection(restored(received), '还是贵')
                self.assert_stage(again, 'price_objection', 1)

    def test_repeated_price_after_budget_does_not_mean_refusal_to_buy(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                first = dialogue.observe(dialogue.objection(dialogue.quote(sop_id)), 'price_objection')
                second = dialogue.observe(dialogue.objection(first, '还是太贵'), 'discuss_budget')
                repeated = dialogue.objection(restored(second), '还是贵')
                self.assert_stage(repeated, 'discuss_budget', 2)
                self.assertNotIn('defer_purchase', repeated['projection']['sales_facts'])
                self.assertNotIn('咨询医生', repeated['reply_text'])

    def test_explicit_refusal_can_finish_without_sending_the_budget_reply(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                quoted = dialogue.quote(sop_id)
                combined = dialogue.reply(quoted, updates=[fact('price_objection', '太贵了'),
                                                          fact('defer_purchase', '我不买了')])
                self.assert_stage(combined, 'close_price_objection', 3)
                first = dialogue.objection(quoted)
                declined = dialogue.reply(first, updates=[fact('defer_purchase', '我不买了')])
                self.assert_stage(declined, 'close_price_objection', 3)

    def test_unrelated_deferral_keeps_ordinary_deferral(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                declined = dialogue.reply(dialogue.quote(sop_id),
                    updates=[fact('defer_purchase', '用完再买')])
                self.assertEqual(declined['projection']['stage'], 'deferred')
                self.assertEqual(purchase_state(declined)['price_objection_delivered_step'], 0)

    def test_price_inquiry_thanks_and_smalltalk_do_not_advance_the_sequence(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                first = dialogue.observe(dialogue.objection(dialogue.quote(sop_id)), 'price_objection')
                inquiry = dialogue.reply(first, updates=[fact('price_inquiry', '1个疗程多少钱')])
                self.assertNotIn(inquiry['projection']['stage'], ('discuss_budget', 'close_price_objection'))
                self.assertEqual(purchase_state(inquiry)['package']['id'], 'bottles_12')
                thanks = dialogue.reply(inquiry, text='谢谢，我先了解一下')
                smalltalk = dialogue.reply(thanks, text='今天天气很好')
                for result in (inquiry, thanks, smalltalk):
                    self.assertEqual(purchase_state(result)['price_objection_delivered_step'], 1)
                    self.assertNotIn(result['projection']['stage'], ('discuss_budget', 'close_price_objection'))
                second = dialogue.objection(restored(smalltalk), '还是贵')
                self.assert_stage(second, 'discuss_budget', 2)

    def test_concrete_package_change_overrides_price_objection(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                first = dialogue.observe(dialogue.objection(dialogue.quote(sop_id)), 'price_objection')
                changed = dialogue.reply(first, updates=[fact('price_objection', '太贵了'),
                    fact('package_choice', '改成1个疗程')])
                self.assertEqual(changed['projection']['stage'], 'send_entry')
                self.assertIn(ENTRY, changed['reply_text'])
                self.assertEqual(changed['projection']['package']['id'], 'bottles_6')
                self.assertIn('456', changed['reply_text'])
                changed = dialogue.observe(changed, 'quote_package')
                objection = dialogue.objection(changed)
                self.assert_stage(objection, 'discuss_budget', 2)

    def test_changed_package_value_uses_new_price_before_first_value_delivery(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                quoted = dialogue.quote(sop_id)
                changed = dialogue.reply(quoted, updates=[fact('package_choice', '改成1个疗程')])
                changed = dialogue.observe(changed, 'quote_package')
                first = dialogue.objection(changed)
                self.assert_stage(first, 'price_objection', 1)
                package = self.assert_owner_price_response(first)
                self.assertEqual((package['id'], package['unit_price']), ('bottles_6', 76))
                self.assertNotIn('每瓶71元', compact(first['reply_text']))

    def test_plain_acknowledgement_after_budget_or_close_is_not_old_quote_consent(self):
        for sop_id in FLOW_IDS:
            for close in (False, True):
                with self.subTest(sop=sop_id, closed=close):
                    dialogue = Dialogue()
                    first = dialogue.observe(dialogue.objection(dialogue.quote(sop_id)), 'price_objection')
                    second = dialogue.observe(dialogue.objection(first, '还是贵'), 'discuss_budget')
                    saved = second
                    if close:
                        third = dialogue.reply(second, updates=[fact('defer_purchase', '我不买了')])
                        saved = dialogue.observe(third, 'close_price_objection')
                    # Even an over-eager injected analysis must not turn a bare
                    # acknowledgement of the actual latest reply into consent.
                    ack = dialogue.reply(saved, updates=[fact('quote_confirmation', '好')], text='好')
                    self.assertNotEqual(ack['projection']['stage'], 'send_entry')
                    self.assertIsNone(purchase_state(ack)['link_package'])
                    self.assertNotIn('quote_confirmation', ack['projection']['sales_facts'])
                    self.assertEqual(purchase_state(ack)['price_objection_delivered_step'], 3 if close else 2)

    def test_explicit_new_package_choice_after_closing_sends_current_entry(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                closed = dialogue.closed(sop_id)
                resumed = dialogue.reply(restored(closed),
                    updates=[fact('package_choice', '现在先买1个疗程')])
                self.assertEqual(resumed['projection']['stage'], 'send_entry')
                self.assertIn(ENTRY, resumed['reply_text'])
                self.assertEqual(purchase_state(resumed)['package']['id'], 'bottles_6')
                self.assertIsNone(purchase_state(resumed)['quoted_package'])
                self.assertNotIn('defer_purchase', resumed['projection']['sales_facts'])
                self.assertIn('456', resumed['reply_text'])
                self.assertNotIn('852', resumed['reply_text'])

    def test_explicit_purchase_after_closing_can_confirm_the_observed_quote(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                closed = dialogue.closed(sop_id)
                resumed = dialogue.reply(restored(closed),
                    updates=[fact('quote_confirmation', '现在就按刚才套餐买')])
                self.assertEqual(resumed['projection']['stage'], 'send_entry')
                self.assertEqual(purchase_state(resumed)['package']['id'], 'bottles_12')
                self.assertEqual(purchase_state(resumed)['quoted_package'], 'bottles_12')
                self.assertNotIn('defer_purchase', resumed['projection']['sales_facts'])

    def test_unselected_price_objection_is_observed_without_guessing_a_package(self):
        for sop_id in ('first_consultation_purchase', 'repurchase_positive_feedback'):
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                first = dialogue.reply(updates=dialogue.initial_updates(sop_id)
                                       + [fact('price_objection', '太贵了')])
                self.assertEqual(first['sop_id'], sop_id)
                self.assert_stage(first, 'price_objection', 1)
                self.assertIsNone(purchase_state(first)['package'])
                observed = dialogue.observe(first, 'price_objection')
                self.assertEqual(purchase_state(observed)['price_objection_delivered_step'], 1)
                ledger = list(purchase_state(observed)['delivery_observations'].values())
                self.assertEqual(ledger[-1]['action'], 'price_objection')
                self.assertIsNone(ledger[-1]['package_id'])
                second = dialogue.objection(restored(observed), '还是贵')
                self.assert_stage(second, 'discuss_budget', 2)
                for name in ('package', 'accepted_package', 'quoted_package'):
                    self.assertIsNone(purchase_state(second)[name])

    def test_price_objection_after_formal_inquiry_uses_answer_package_without_reselection(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                quoted = dialogue.quote(sop_id)
                inquiry = dialogue.reply(quoted, updates=[fact('price_inquiry', '1个疗程多少钱')])
                self.assertEqual(inquiry['projection']['answer_package']['id'], 'bottles_6')
                self.assertEqual(purchase_state(inquiry)['package']['id'], 'bottles_12')
                self.assertIn('456', inquiry['reply_text'])
                received, _, _ = dialogue.receipt_only(inquiry)
                first = dialogue.objection(restored(received), '这个还是贵')
                self.assert_stage(first, 'price_objection', 1)
                self.assertEqual(first['projection']['answer_package']['id'], 'bottles_6')
                self.assertEqual(purchase_state(first)['package']['id'], 'bottles_12')
                self.assertEqual(purchase_state(first)['quoted_package'], 'bottles_12')
                package = self.assert_owner_price_response(first)
                self.assertEqual((package['id'], package['unit_price']), ('bottles_6', 76))
                self.assertNotIn('每瓶71元', compact(first['reply_text']))

    def test_legacy_first_use_inquiry_context_survives_transition_without_reselection(self):
        dialogue = Dialogue()
        quoted = dialogue.native_first_use_reply(updates=[fact('used_before', '没用过恒古', 'declined'),
                                                         fact('package_choice', '我买18瓶')])
        quoted = dialogue.observe(quoted, 'quote_package')
        inquiry = dialogue.native_first_use_reply(quoted, updates=[fact('price_inquiry', '1个疗程多少钱')])
        self.assertEqual(inquiry['projection']['answer_package']['id'], 'bottles_6')
        self.assertIn('456', inquiry['reply_text'])
        received, _, _ = dialogue.receipt_only(inquiry)
        first = dialogue.objection(restored(received), '这个还是贵')
        self.assertEqual(first['sop_id'], 'first_consultation_purchase')
        self.assertEqual(first['previous_sop_run']['sop_id'], 'first_use_recommendation')
        self.assert_stage(first, 'price_objection', 1)
        self.assertEqual(first['projection']['answer_package']['id'], 'bottles_6')
        self.assertEqual(purchase_state(first)['package']['id'], 'bottles_18')
        self.assertEqual(purchase_state(first)['quoted_package'], 'bottles_18')
        package = self.assert_owner_price_response(first)
        self.assertEqual((package['id'], package['unit_price']), ('bottles_6', 76))
        self.assertNotIn('每瓶71元', compact(first['reply_text']))

    def test_legacy_first_use_transition_inherits_delivered_price_objection_progress(self):
        dialogue = Dialogue()
        quoted = dialogue.native_first_use_reply(updates=[fact('used_before', '没用过恒古', 'declined'),
                                                         fact('package_choice', '我买18瓶')])
        quoted = dialogue.observe(quoted, 'quote_package')
        first = dialogue.native_first_use_reply(quoted, updates=[fact('price_objection', '太贵了')])
        self.assert_stage(first, 'price_objection', 1)
        first = dialogue.observe(first, 'price_objection')
        transitioned = dialogue.objection(restored(first), '还是贵')
        self.assertEqual(transitioned['sop_id'], 'first_consultation_purchase')
        self.assertEqual(transitioned['previous_sop_run']['sop_id'], 'first_use_recommendation')
        self.assertNotEqual(transitioned['sop_run_id'], first['sop_run_id'])
        self.assert_stage(transitioned, 'discuss_budget', 2)
        self.assertEqual(purchase_state(transitioned)['price_objection_delivered_step'], 1)
        self.assertEqual(purchase_state(transitioned)['package']['id'], 'bottles_18')

    def test_moderate_feedback_transition_inherits_delivered_price_objection_progress(self):
        dialogue = Dialogue()
        first = dialogue.observe(dialogue.objection(dialogue.quote('repurchase_positive_feedback')),
                                 'price_objection')
        transitioned = dialogue.reply(restored(first), updates=[fact('moderate_feedback', '其实效果一般')])
        self.assertEqual(transitioned['sop_id'], 'repurchase_moderate_feedback')
        self.assertEqual(transitioned['previous_sop_run']['sop_id'], 'repurchase_positive_feedback')
        self.assertNotEqual(transitioned['sop_run_id'], first['sop_run_id'])
        self.assertEqual(purchase_state(transitioned)['price_objection_delivered_step'], 1)
        second = dialogue.objection(restored(transitioned), '还是贵')
        self.assert_stage(second, 'discuss_budget', 2)
        self.assertEqual(purchase_state(second)['package']['id'], 'bottles_12')

    def test_observed_body_action_controls_progress_instead_of_planned_stage(self):
        from price_objection_policy import BUDGET_REPLY
        dialogue = Dialogue()
        first = dialogue.objection(dialogue.quote('first_consultation_purchase'), public_text=BUDGET_REPLY)
        self.assert_stage(first, 'price_objection', 1)
        observed = dialogue.observe(first, 'discuss_budget')
        self.assertEqual(purchase_state(observed)['price_objection_delivered_step'], 2)
        self.assert_stage(dialogue.objection(observed, '还是贵'), 'discuss_budget', 2)

    def test_link_request_and_purchase_confirmation_override_price_objection(self):
        for sop_id in FLOW_IDS:
            for field, text in (('request_link', '把链接发我'), ('quote_confirmation', '就按这个买吧')):
                with self.subTest(sop=sop_id, action=field):
                    dialogue = Dialogue()
                    first = dialogue.observe(dialogue.objection(dialogue.quote(sop_id)), 'price_objection')
                    result = dialogue.reply(first, updates=[fact('price_objection', '有点贵'), fact(field, text)])
                    self.assertEqual(result['projection']['stage'], 'send_entry')
                    self.assertEqual(result['projection']['package']['id'], 'bottles_12')

    def test_small_bottle_value_reply_keeps_owner_text_and_catalog_entitlement(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                first = dialogue.objection(dialogue.quote(sop_id, bottles=1))
                self.assert_stage(first, 'price_objection', 1)
                package = self.assert_owner_price_response(first)
                self.assertEqual((package['bottles'], package['unit_price'], package['gift_boxes']), (1, 76, 0))
                self.assertEqual(purchase_state(first)['package'], package)
                # The owner body mentions the paired plaster. Catalog and
                # entitlement remain separate; no gift quantity is invented.
                for invalid in ('71元', '48元', '赠送您1盒', '送了1盒'):
                    self.assertNotIn(invalid, compact(first['reply_text']))

    def test_legacy_state_without_sequence_fields_restores_to_first_reply(self):
        for sop_id in FLOW_IDS:
            with self.subTest(sop=sop_id):
                dialogue = Dialogue()
                legacy = dialogue.quote(sop_id)
                legacy_state = purchase_state(legacy)
                legacy_state.pop('price_objection_step', None)
                legacy_state.pop('price_objection_delivered_step', None)
                first = dialogue.objection(restored(legacy))
                self.assert_stage(first, 'price_objection', 1)
                self.assertEqual(purchase_state(first)['price_objection_delivered_step'], 0)

    def test_price_objection_does_not_block_free_public_plaintext(self):
        dialogue = Dialogue()
        result = dialogue.objection(dialogue.quote('first_consultation_purchase'),
                                   public_text='我理解您的预算顾虑。')
        self.assertEqual(result['projection']['stage'], 'price_objection')
        self.assertEqual(result['reply_text'], '我理解您的预算顾虑。')
        self.assertEqual(purchase_state(result)['price_objection_delivered_step'], 0)


class ValueReplyTests(unittest.TestCase):
    def value_reply(self, bottles, **kwargs):
        from price_objection_policy import value_reply
        package = next(copy.deepcopy(item) for item in CATALOG if item['bottles'] == bottles)
        return compact(value_reply(package, **kwargs))

    def test_unit_price_and_gift_quantity_follow_the_current_catalog_package(self):
        for bottles, unit_price, gift_boxes in ((1, 76, 0), (6, 76, 1), (12, 71, 1),
                                                (18, 71, 1), (24, 71, 2), (30, 67, 2)):
            with self.subTest(bottles=bottles):
                text = self.value_reply(bottles)
                self.assertRegex(text, r'(?:单买一瓶|单瓶原价)89元')
                self.assertIn(f'每瓶{unit_price}元', text)
                if gift_boxes:
                    self.assertIn(f'{gift_boxes}盒', text)
                    self.assertIn('田七镇痛膏', text)
                    self.assertIn('48元', text)
                else:
                    self.assertNotIn('田七镇痛膏', text)
                    self.assertNotIn('48元', text)
                    self.assertNotIn('赠', text)
                    self.assertNotIn('内服外用一起', text)

    def test_first_purchase_and_repeat_customer_wording_follow_context(self):
        for repeat_customer in (False, True):
            with self.subTest(repeat_customer=repeat_customer):
                text = self.value_reply(12, repeat_customer=repeat_customer)
                if repeat_customer:
                    self.assertIn('老用户', text)
                else:
                    self.assertNotIn('老用户', text)
                    self.assertNotIn('复购', text)
                self.assertIn('每瓶71元', text)

    def test_explicit_original_price_and_gift_value_are_used(self):
        text = self.value_reply(24, original_unit_price=99, gift_value=58)
        self.assertRegex(text, r'(?:单买一瓶|单瓶原价)99元')
        self.assertIn('58元', text)
        self.assertNotIn('89元', text)
        self.assertNotIn('48元', text)


if __name__ == '__main__':
    unittest.main()

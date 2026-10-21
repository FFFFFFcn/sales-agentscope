from reception_test_support import expected_target, legacy_quote
"""Synthetic delivery-bound topic acknowledgements; no provider or customer access."""
import copy
import unittest

import test_consultation_purchase_sop as purchase_fixtures
import test_reply_guidance as guidance_fixtures
from reception_agent import ENTRY, schema_for
from test_repurchase_sop import u


class TopicAcknowledgementTests(unittest.TestCase):
    def setUp(self):
        self.harness = guidance_fixtures.ReplyGuidanceTests()

    def topic_reply(self, stage, *, action='reply'):
        fixture = purchase_fixtures.ConsultationPurchaseTests()
        source = fixture.delivered(legacy_quote(fixture.enter('package_choice')))
        if stage == 'wait_price_objection':
            source = self.harness.call(source, text='还是很贵啊',
                                       updates=[u('price_objection', '还是很贵啊')])
            source = self.harness.delivered(source)
        updates = [u('quote_confirmation', '我确认购买这个套餐')] if stage == 'send_entry' else []
        text = '我确认购买这个套餐' if updates else '我先了解一下'
        result = self.harness.call(source, text=text, updates=updates, action=action)
        self.assertEqual(result['projection']['stage'], stage)
        return result, copy.deepcopy(self.harness.payload)

    def bad_ack_runner(self):
        # Bypass native schema correction to independently exercise the final
        # analysis validator against an over-eager model classification.
        return guidance_fixtures.GuidanceRunner(
            updates=[u('quote_confirmation', '好')], mode='sop', validate_schema=False)

    def assert_topic_marker(self, result, *, delivered):
        marker = result.get('reply_guidance', {})
        if not delivered:
            self.assertNotEqual(marker.get('request_id'), result['binding']['request_id'])
            return marker
        self.assertEqual(marker.get('basis'), 'formal_delivery_observation')
        self.assertEqual(marker.get('mode'), 'topic_followup')
        self.assertIsNone(marker.get('asked_target'))
        self.assertEqual(marker.get('request_id'), result['binding']['request_id'])
        self.assertEqual(bool(marker.get('delivery_receipt')), delivered)
        return marker

    def test_delivered_topic_ack_cannot_confirm_old_quote_or_send_an_entry(self):
        for stage in ('wait_quote_confirmation', 'wait_price_objection', 'send_entry'):
            with self.subTest(stage=stage):
                draft, _ = self.topic_reply(stage)
                sent = self.harness.delivered(draft)
                before = copy.deepcopy(sent['projection'])
                runner = self.bad_ack_runner()
                reply = self.harness.call(sent, text='好', runner=runner)
                self.assertEqual(reply['analysis']['turn_mode'], 'natural')
                self.assertEqual(reply['analysis']['updates'], [])
                self.assertEqual(reply['conversation_state']['mode'], 'natural')
                self.assertIsNone(expected_target(reply))
                self.assertNotIn(ENTRY, reply['reply_text'])
                self.assertIsNone(reply['projection'].get('pending_action'))
                self.assert_topic_marker(draft, delivered=False)
                self.assert_topic_marker(sent, delivered=True)
                for field in ('accepted_package', 'quoted_package', 'link_package'):
                    self.assertEqual(reply['projection'].get(field), before.get(field), field)
                analysis_data = next(call[2] for call in runner.calls if call[0] == 'analysis')
                with self.assertRaises(ValueError):
                    schema_for('analysis', analysis_data).model_validate(dict(
                        updates=[u('quote_confirmation', '好')], control='continue',
                        control_evidence=None, optional_question=None,
                        turn_mode='sop', turn_evidence='好'))

    def test_unsent_topic_draft_does_not_override_the_last_delivered_reply_scope(self):
        for stage in ('wait_quote_confirmation', 'wait_price_objection'):
            with self.subTest(stage=stage):
                draft, _ = self.topic_reply(stage)
                marker = copy.deepcopy(draft.get('reply_guidance'))
                before = copy.deepcopy(draft['projection'])
                self.assert_topic_marker(draft, delivered=False)
                reply = self.harness.call(draft, text='好',
                                          updates=[u('quote_confirmation', '好')])
                if stage == 'wait_quote_confirmation':
                    self.assertEqual(reply['analysis']['turn_mode'], 'sop')
                    self.assertEqual(reply['projection']['stage'], 'send_entry')
                    self.assertIn(ENTRY, reply['reply_text'])
                else:
                    # The price-objection explanation was already delivered.
                    # Its actual topic scope precedes this still-unsent draft.
                    self.assertEqual(marker['basis'], 'formal_delivery_observation')
                    self.assertNotEqual(marker['request_id'], draft['binding']['request_id'])
                    self.assertEqual(reply['analysis']['turn_mode'], 'natural')
                    self.assertEqual(reply['analysis']['updates'], [])
                    self.assertEqual(reply['reply_guidance'], marker)
                    self.assertNotIn(ENTRY, reply['reply_text'])
                    for field in ('accepted_package', 'quoted_package', 'link_package'):
                        self.assertEqual(reply['projection'].get(field), before.get(field), field)

    def test_explicit_purchase_and_selection_still_advance_after_topic_question(self):
        cases = ((u('quote_confirmation', '我确认购买这个套餐'), 'send_entry'),
                 (u('package_choice', '我改选1个疗程'), 'send_entry'))
        for update, expected in cases:
            with self.subTest(field=update['field']):
                draft, _ = self.topic_reply('wait_quote_confirmation')
                sent = self.harness.delivered(draft)
                reply = self.harness.call(sent, text=update['value'], updates=[update])
                self.assertEqual(reply['analysis']['turn_mode'], 'sop')
                self.assertEqual(reply['projection']['stage'], expected)
                self.assertIn(update, reply['analysis']['updates'])
                if expected == 'send_entry':
                    self.assertIn(ENTRY, reply['reply_text'])
                else:
                    self.assertEqual(reply['projection']['package']['courses'], 1)
                    self.assertNotIn(ENTRY, reply['reply_text'])

    def test_prepare_reply_prepared_and_duplicate_receipt_preserve_topic_marker(self):
        for stage in ('wait_quote_confirmation', 'wait_price_objection', 'send_entry'):
            with self.subTest(stage=stage):
                prepared, payload = self.topic_reply(stage, action='prepare')
                self.assertIsNone(prepared['reply_text'])
                reply, _ = self.harness.finish_prepared(payload, prepared)
                self.assert_topic_marker(reply, delivered=False)
                sent = self.harness.delivered(reply)
                marker = self.assert_topic_marker(sent, delivered=True)
                repeated = self.harness.delivered(copy.deepcopy(sent))
                self.assertEqual(repeated.get('reply_guidance'), marker)
                self.assertEqual(repeated['run_state'], sent['run_state'])
                ack = self.harness.call(repeated, text='好', runner=self.bad_ack_runner())
                self.assertEqual(ack['analysis']['updates'], [])
                self.assertEqual(ack['conversation_state']['mode'], 'natural')
                self.assertNotIn(ENTRY, ack['reply_text'])


if __name__ == '__main__':
    unittest.main()

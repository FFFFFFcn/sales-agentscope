from reception_test_support import expected_target, legacy_quote
"""Offline catalog and dialogue checks; injected models and synthetic receipts only."""
import copy
import unittest

import test_consultation_purchase_sop as consultation_fixtures
import test_reply_guidance as guidance_fixtures
import test_repurchase_sop as repurchase_fixtures
from consultation_purchase_sop import PurchaseState, response as consultation_response
from first_use_sop import FirstUseState, response as first_response
from other_medication_sop import purchase_response as medication_response
from repurchase_sop import (CATALOG, ENTRY, RepurchaseState, bottle_quote_text, bottle_entry_text,
                            package_label, package_quantity_text, response as repurchase_response)
from test_repurchase_sop import u
from human_response_templates import render_human_response
from repurchase_sop import CATALOG_FACTS


QUANTITIES = (1, 2, 3, 6, 12, 18)
SINGLE_BOTTLE_QUOTE = '1瓶是2天的量，优惠价76元，比原价省13元。您确认先买1瓶吗？'


class SmallBottleCommercialTests(unittest.TestCase):
    def package(self, bottles):
        return copy.deepcopy(next(p for p in CATALOG if p['bottles'] == bottles))

    def assert_entry(self, text, package, *, checks_amount=True, owner_script=False):
        compact = ''.join(text.split())
        self.assertNotIn('None', text)
        self.assertIn(ENTRY, text.splitlines())
        self.assertEqual(text.count(ENTRY), 1)
        if owner_script and package['courses']:
            body = render_human_response('purchase_entry', package=package,
                                         catalog=CATALOG_FACTS, entry=ENTRY)
            self.assertIn(body, text)
            self.assertIn(f"{package['courses']}个疗程的", compact)
            return
        for token in ('预约开方', package_label(package), '信息', '收货地址', '提交订单'):
            self.assertIn(token, compact)
        if checks_amount:
            self.assertIn(f"{package['bottles']}瓶", compact)
            self.assertIn(f"{package['total']}元", compact)
        if package['courses'] is None:
            self.assertNotIn('个疗程', text)

    def test_all_catalog_quantities_have_natural_option_and_quantity_labels(self):
        for bottles in QUANTITIES:
            with self.subTest(bottles=bottles):
                p = self.package(bottles)
                if bottles < 6:
                    self.assertEqual(package_label(p), f'{bottles}瓶装')
                    self.assertEqual(package_quantity_text(p), f'{bottles}瓶')
                else:
                    self.assertEqual(package_label(p), f'{bottles // 6}个疗程套餐')
                    self.assertEqual(package_quantity_text(p), f'{bottles // 6}个疗程，共{bottles}瓶')
        self.assertEqual(bottle_quote_text(self.package(1)), SINGLE_BOTTLE_QUOTE)

    def test_recommendation_explanation_quote_and_entry_never_invent_partial_courses(self):
        variants = ((FirstUseState, first_response), (FirstUseState, medication_response),
                    (PurchaseState, consultation_response), (RepurchaseState, repurchase_response))
        for bottles in QUANTITIES:
            for state_type, respond in variants:
                with self.subTest(bottles=bottles, response=respond.__module__):
                    p = self.package(bottles)
                    for stage in ('explain_product', 'offer_package', 'quote_package', 'send_entry'):
                        text = respond(state_type(package=p, stage=stage))
                        self.assertNotIn('None', text)
                        if bottles < 6:
                            self.assertNotIn('个疗程', text)
                    quote = respond(state_type(package=p, stage='quote_package'))
                    compact = ''.join(quote.split())
                    for token in (f'{bottles}瓶', f"{p['total']}元", f"{p['saving']}元"):
                        self.assertIn(token, compact)
                    if respond is not repurchase_response:
                        self.assertIn(f"{p['days']}天", compact)
                        if bottles == 1:
                            self.assertEqual(quote, SINGLE_BOTTLE_QUOTE)
                    if respond is repurchase_response:
                        self.assertIn('25mL', compact)
                        self.assertIn(f"{p['original_total']}元", compact)
                        if p['gift_boxes']:
                            self.assertIn(f"{p['gift_boxes']}盒田七镇痛膏", compact)
                    entry = respond(state_type(package=p, stage='send_entry'))
                    self.assert_entry(entry, p, checks_amount=(respond is not consultation_response or bottles < 6))

    def seed_dialogue(self, flow, harness):
        if flow == 'first_consultation_purchase':
            updates = consultation_fixtures.ConsultationPurchaseTests().unused_updates()
            return harness.delivered(harness.call(updates=updates))
        if flow == 'first_use_other_medication':
            updates = [u('used_before', '没使用过恒古', 'declined'),
                       u('other_medication', '有在用其他的药'),
                       u('medication_name', '通络祛痛膏'),
                       u('medication_orthopedic', '用于骨折恢复')]
            saved = harness.delivered(harness.call(updates=updates))
            saved = harness.call(saved, updates=[u('suitability_inquiry', '那适合我用吗')])
            return harness.delivered(saved)
        return repurchase_fixtures.RepurchaseTests().enter()

    def test_selection_includes_entry_for_each_quantity_and_requires_delivery(self):
        for flow in ('first_consultation_purchase', 'first_use_other_medication',
                     'repurchase_positive_feedback'):
            for bottles in QUANTITIES:
                with self.subTest(flow=flow, bottles=bottles):
                    h = guidance_fixtures.ReplyGuidanceTests()
                    seed = self.seed_dialogue(flow, h)
                    entry = h.call(seed, updates=[u('package_choice', f'先买{bottles}瓶')])
                    p = self.package(bottles)
                    self.assertEqual(entry['sop_id'], flow)
                    self.assertEqual(entry['projection']['stage'], 'send_entry')
                    self.assertEqual(entry['projection']['purchase_package'], p)
                    self.assertIsNone(expected_target(entry))
                    self.assertNotIn('None', entry['reply_text'])
                    self.assertIsNone(entry['projection']['quoted_package'])
                    self.assertIsNone(entry['projection']['link_package'])
                    self.assert_entry(entry['reply_text'], p, owner_script=True)
                    for fact in (f'{bottles}瓶', f"{p['total']}元"):
                        self.assertIn(fact, ''.join(entry['reply_text'].split()))
                    if bottles < 6:
                        self.assertEqual(entry['reply_text'], bottle_entry_text(p))
                        self.assertTrue(h.reply_data(h.runner)['reply_guidance']['body_requests_response'])
                        self.assertFalse(h.reply_data(h.runner)['reply_guidance']['allow_suffix'])
                    sent_entry = h.delivered(entry)
                    self.assertEqual(sent_entry['projection']['link_package'], p['id'])
                    self.assertEqual(sent_entry['projection']['stage'], 'wait_order')
                    if p['courses']:
                        self.assertEqual(sent_entry['projection']['quoted_package'], p['id'])
                    else:
                        self.assertIsNone(sent_entry['projection']['quoted_package'])

    def test_other_medication_direct_bottle_choice_and_link_keep_first_use_shortcut(self):
        for bottles in QUANTITIES:
            with self.subTest(bottles=bottles):
                h = guidance_fixtures.ReplyGuidanceTests()
                updates = [u('used_before', '没使用过恒古', 'declined'),
                           u('other_medication', '有在用其他的药'),
                           u('medication_name', '通络祛痛膏'),
                           u('medication_orthopedic', '用于骨折恢复')]
                seed = h.delivered(h.call(updates=updates))
                entry = h.call(seed, updates=[u('package_choice', f'先买{bottles}瓶'),
                                               u('request_link', '给我链接')])
                self.assertEqual(entry['sop_id'], 'first_use_recommendation')
                self.assertEqual(entry['projection']['stage'], 'send_entry')
                self.assertEqual(entry['projection']['purchase_package'], self.package(bottles))
                self.assertIsNone(entry['projection']['link_package'])
                self.assert_entry(entry['reply_text'], self.package(bottles), owner_script=True)

    def test_price_inquiry_changes_only_answer_quantity(self):
        for bottles in QUANTITIES:
            with self.subTest(bottles=bottles):
                h = guidance_fixtures.ReplyGuidanceTests()
                seed = self.seed_dialogue('first_use_other_medication', h)
                chosen = h.delivered(legacy_quote(h.call(seed, updates=[u('package_choice', '先买12瓶')])))
                answer = h.call(chosen, updates=[u('price_inquiry', f'{bottles}瓶多少钱')])
                self.assertEqual(answer['projection']['stage'], 'price_answer')
                self.assertEqual(answer['projection']['answer_package'], self.package(bottles))
                self.assertEqual(answer['projection']['purchase_package'], self.package(12))
                self.assertEqual(answer['projection']['quoted_package'], 'bottles_12')
                self.assertIsNone(answer['projection']['link_package'])
                self.assertIsNone(expected_target(answer))
                self.assertNotIn(ENTRY, answer['reply_text'])
                received = h.delivered(answer)
                self.assertEqual(received['projection']['purchase_package'], self.package(12))
                self.assertEqual(received['projection']['quoted_package'], 'bottles_12')
                self.assertIsNone(received['projection']['link_package'])


if __name__ == '__main__':
    unittest.main()

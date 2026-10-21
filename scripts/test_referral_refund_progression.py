"""Native-engine regression checks with injected facts; no inference or business IO."""
import asyncio
import copy
import json
import unittest

from reception_test_support import advance
from internet_hospital_sop import (SOP_ID as REFERRAL_ID, OFFER,
                                   GENERAL_ASSESSMENT_OFFER, INTRO, ARCHIVE, BOOKED)
from refund_sop import SOP_ID as REFUND_ID, _boolean, refund_status, _choose
from preventive_care_sop import SOP_ID as PREVENTIVE_ID, reassessment_requested


def fact(field, value, status='answered'):
    return dict(field=field, value=value, evidence=value, status=status, source='current')


class NativeProgressionTests(unittest.TestCase):
    def call(self, sop_id, saved=None, updates=(), action='advance', **extra):
        self.seq = getattr(self, 'seq', 0) + (action != 'delivered')
        binding = (copy.deepcopy(saved['binding']) if action == 'delivered' else
                   dict(scope='synthetic-referral-refund-refused', conversation_id=sop_id,
                        request_id=f'r{self.seq}', through_seq=self.seq))
        payload = dict(sop_id=sop_id, sop_version='1', action=action,
                       saved=copy.deepcopy(saved), binding=binding, has_customer_message=True,
                       analysis=dict(updates=list(updates), control='continue'))
        if action == 'delivered':
            payload['delivery_receipt'] = dict(message_id=f'synthetic-{self.seq}')
        payload.update(extra)
        return asyncio.run(advance(payload))

    def test_model_assessment_offer_is_neutral_and_persists_across_restore(self):
        offer = self.call(REFERRAL_ID, model_routing=dict(
            target_sop_id=REFERRAL_ID, rationale='请医生评估', evidence='先给医生看看', source='current'))
        self.assertEqual(offer['projection']['response_text'], GENERAL_ASSESSMENT_OFFER)
        self.assertEqual(offer['projection']['offer_context'], 'general_assessment')
        self.assertEqual(offer['projection']['question_target'], 'consultation_intent')
        self.assertNotIn('不太适合', offer['projection']['response_text'])
        self.assertNotIn('不清楚', offer['projection']['response_text'])
        premature = self.call(REFERRAL_ID, offer, [fact('consultation_intent', '好')])
        self.assertEqual(premature['projection']['stage'], 'offer_referral')
        offer = self.call(REFERRAL_ID, json.loads(json.dumps(premature)), action='delivered')
        refused = self.call(REFERRAL_ID, offer, [fact('consultation_intent', '先不用', 'declined')])
        self.assertEqual(refused['projection']['stage'], 'declined')
        resumed = self.call(REFERRAL_ID, refused, [fact('consultation_intent', '帮我预约')])
        self.assertEqual(resumed['projection']['response_text'], INTRO)
        intro = self.call(REFERRAL_ID, resumed, action='delivered')
        archive = self.call(REFERRAL_ID, intro, [fact('referral_intro_ack', '了解了')])
        self.assertEqual(archive['projection']['response_text'], ARCHIVE)
        archive = self.call(REFERRAL_ID, archive, action='delivered')
        booked = self.call(REFERRAL_ID, archive, [fact('archive_complete', '资料都填完了')])
        self.assertEqual(booked['projection']['response_text'], BOOKED)
        self.assertEqual(booked['projection']['stage'], 'send_booking')
        finished = self.call(REFERRAL_ID, booked, action='delivered')
        self.assertEqual(finished['projection']['stage'], 'complete')
        self.assertEqual(finished['projection']['offer_context'], 'general_assessment')

    def test_legacy_referral_offer_and_wrong_routing_target_do_not_change(self):
        plain = self.call(REFERRAL_ID)
        self.assertEqual(plain['projection']['response_text'], OFFER)
        self.assertIsNone(plain['projection']['offer_context'])
        wrong = self.call(REFERRAL_ID, model_routing=dict(target_sop_id='first_consultation_purchase'))
        self.assertEqual(wrong['projection']['response_text'], OFFER)

    def test_refused_refund_facts_are_unknown_and_do_not_select_false_branch(self):
        result = self.call(REFUND_ID, updates=[fact('refund_request', '我要退款'),
                           fact('refund_prescription', '处方我不想说', 'refused'),
                           fact('refund_shipped', '发没发我不想说', 'refused')])
        self.assertIsNone(result['projection']['refund_status']['prescription'])
        self.assertIsNone(result['projection']['refund_status']['shipped'])
        self.assertEqual(result['projection']['question_target'], 'refund_received')
        for field, next_target in [('refund_received', 'refund_used'), ('refund_used', 'refund_reason')]:
            result = self.call(REFUND_ID, result, [fact(field, '不想回答', 'refused')])
            self.assertEqual(result['projection']['question_target'], next_target)
        result = self.call(REFUND_ID, result, [fact('refund_reason', '原因不想说', 'refused')])
        self.assertEqual(result['projection']['stage'], 'need_customer_confirmation')
        self.assertIsNone(result['projection']['question_target'])
        self.assertNotEqual(result['projection']['stage'], 'withdrawn')

    def test_refused_reason_does_not_reask_or_infer_damage_from_refusal(self):
        facts = {f['field']: f for f in [fact('refund_request', '我要退款'),
                 fact('refund_reason', '我不想回答是不是破损', 'refused'),
                 fact('refund_prescription', '没开处方', 'declined'),
                 fact('refund_shipped', '没发货', 'declined')]}
        status = refund_status(facts)
        self.assertFalse(status['defect'])
        self.assertEqual(_choose(facts, status), ('need_customer_confirmation', None))
        facts['refund_used'] = fact('refund_used', '吃过三天')
        self.assertEqual(_choose(facts, refund_status(facts)), ('need_customer_confirmation', None))

    def test_refused_discomfort_is_not_absence_of_discomfort(self):
        facts = {f['field']: f for f in [fact('refund_used', '吃了三天'),
                 fact('refund_regret', '我后悔了不想吃'),
                 fact('refund_discomfort', '是否不适不想说', 'refused')]}
        self.assertIsNone(_boolean(facts, 'refund_discomfort'))
        self.assertEqual(_choose(facts, refund_status(facts)), ('need_customer_confirmation', None))
        facts['refund_discomfort'] = fact('refund_discomfort', '没有不舒服', 'declined')
        self.assertEqual(_choose(facts, refund_status(facts)), ('scene_4_regret', None))

    def test_preventive_refusal_does_not_claim_new_symptom_or_withdraw_intent(self):
        seed = dict(slots={'symptoms': fact('symptoms', '没有不舒服')}, sales_facts={
                    'current_discomfort': fact('current_discomfort', '没有不舒服', 'declined'),
                    'preventive_care_intent': fact('preventive_care_intent', '想保健')})
        initial = self.call(PREVENTIVE_ID, inherited_projection=seed)
        for field in ['diagnosis', 'symptoms', 'current_discomfort', 'preventive_care_intent']:
            updated = self.call(PREVENTIVE_ID, initial, [fact(field, '不愿回答', 'refused')])
            self.assertNotEqual(updated['projection']['stage'], 'reassess', field)
            self.assertFalse(reassessment_requested(
                dict(stage='reassess', control='continue'),
                dict(updates=[fact(field, '不愿回答', 'refused')])))


if __name__ == '__main__':
    unittest.main()

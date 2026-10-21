"""Build native SOPEngine envelopes with an injected model boundary and no business I/O."""
import asyncio
import copy
import json
from pathlib import Path

from intake_sop import advance
from reception_agent import handle, VERSION
from test_consultation_purchase_sop import ConsultationPurchaseTests
from test_repurchase_sop import Runner, u


class Recorder(ConsultationPurchaseTests):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.scenario = ''

    def call(self, *args, **kwargs):
        result = super().call(*args, **kwargs)
        self.rows.append(dict(scenario=self.scenario, command=copy.deepcopy(self.payload), result=result))
        return result

    def reply_prepared(self, prepared):
        command = copy.deepcopy(self.payload)
        command.update(action='reply_prepared', prepared=prepared)
        result = asyncio.run(handle(command, Runner()))
        self.rows.append(dict(scenario=self.scenario, command=command, result=result))
        return result


def main():
    recorder = Recorder()
    recorder.scenario = 'quote-gift-confirm'
    quote = recorder.reply_prepared(recorder.enter(action='prepare'))
    recorder.assertEqual(quote['projection']['stage'], 'quote_package')
    quote = recorder.delivered(quote)
    gift = recorder.reply_prepared(recorder.call(quote, updates=[u('price_objection', '还是很贵啊')], action='prepare'))
    recorder.assertEqual(gift['projection']['stage'], 'price_objection')
    gift = recorder.delivered(gift)
    entry = recorder.reply_prepared(recorder.call(gift, updates=[u('quote_confirmation', '试试看吧')], action='prepare'))
    recorder.assertEqual(entry['projection']['stage'], 'send_entry')
    recorder.delivered(entry)

    recorder.scenario = 'other-medication-introduction-to-quote'
    medication = recorder.call(updates=[u('used_before', '没有用过恒古', 'declined'),
                                       u('other_medication', '有在用其他药'), u('medication_name', '药品甲'),
                                       u('medication_orthopedic', '用于骨折恢复')])
    recorder.assertEqual(medication['sop_id'], 'first_use_other_medication')
    medication = recorder.delivered(medication)
    migrated = recorder.reply_prepared(recorder.call(medication, updates=[u('price_inquiry', '多少钱')], action='prepare'))
    recorder.assertEqual(migrated['sop_id'], 'first_consultation_purchase')
    recorder.assertTrue(migrated['projection']['product_introduced'])
    recorder.delivered(migrated)

    recorder.scenario = 'legacy-first-use-delivered-quote-to-objection'
    command = dict(action='advance', binding=dict(scope='synthetic', conversation_id='c1', request_id='legacy-quote', through_seq=0),
                   saved=None, sop_id='first_use_recommendation', sop_version='1', has_customer_message=True,
                   analysis=dict(updates=[u('used_before', '没用过', 'declined'), u('price_inquiry', '多少钱')], control='continue'))
    legacy = asyncio.run(advance(command))
    legacy.update(version=VERSION, agent_state={}, analysis=command['analysis'], reply_text=legacy['projection']['response_text'])
    legacy = recorder.delivered(legacy)
    migrated = recorder.reply_prepared(recorder.call(legacy, updates=[u('price_objection', '还是很贵啊')], action='prepare'))
    recorder.assertEqual(migrated['sop_id'], 'first_consultation_purchase')
    recorder.assertEqual(migrated['projection']['package']['bottles'], 18)
    recorder.assertEqual(migrated['projection']['quoted_package'], 'bottles_18')
    recorder.delivered(migrated)
    path = Path(__file__).resolve().parents[1] / 'outputs/consultation-purchase-20261016/native-boundary.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(status='passed', source='real SOPEngine, injected Runner, no model or business calls',
                                    rows=recorder.rows), ensure_ascii=False, indent=2) + '\n')
    print(f'Native boundary fixture: {len(recorder.rows)} envelopes -> {path}')


if __name__ == '__main__':
    main()

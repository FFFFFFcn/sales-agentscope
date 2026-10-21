"""Cross-language fixtures from the real SOPEngine with injected model outputs."""
import asyncio
import copy
import json
from pathlib import Path

from reception_agent import handle
from test_moderate_feedback_sop import ModerateFeedbackTests
from test_repurchase_sop import Runner, u

OUT = Path(__file__).resolve().parents[1] / 'outputs/moderate-feedback-20261019/native-boundary.json'


class Recorder(ModerateFeedbackTests):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.prior = []
        self.scenario = 'owner-example'

    def call(self, *args, **kwargs):
        if kwargs.get('action') != 'delivered':
            text = kwargs.get('text') or '，'.join(item['value'] for item in kwargs.get('updates', ())) or '收到'
            kwargs['context'] = dict(prior_messages=copy.deepcopy(self.prior), new_customer_message=text,
                                     business_facts={}, analyses={})
        result = super().call(*args, **kwargs)
        self.rows.append(dict(scenario=self.scenario, command=copy.deepcopy(self.payload), result=copy.deepcopy(result)))
        if result.get('reply_text'):
            self.prior.extend([dict(role='user', content=self.payload['context']['new_customer_message']),
                               dict(role='assistant', content=result['reply_text'])])
        return result


def build():
    fixture = Recorder()
    prepared = fixture.enter(action='prepare')
    command = dict(copy.deepcopy(fixture.payload), action='reply_prepared', prepared=prepared)
    first = asyncio.run(handle(command, Runner()))
    fixture.rows.append(dict(scenario=fixture.scenario, command=command, result=copy.deepcopy(first)))
    fixture.prior.extend([dict(role='user', content=command['context']['new_customer_message']),
                          dict(role='assistant', content=first['reply_text'])])
    first = fixture.call(first, action='delivered')
    offer = fixture.call(first, updates=[u('current_discomfort', '我现在还是腰痛不舒服')])
    offer = fixture.call(offer, action='delivered')
    quote = fixture.call(offer, updates=[u('package_acceptance', '那继续吃看看')])
    quote = fixture.call(quote, action='delivered')
    link = fixture.call(quote, updates=[u('quote_confirmation', '好')])
    done = fixture.call(link, action='delivered')
    fixture.call(done, action='delivered')
    fixture.scenario = 'moderate-to-negative'
    fixture.call(first, updates=[u('negative_feedback', '其实没有效果')])
    fixture.scenario = 'moderate-to-refund'
    fixture.call(first, updates=[u('refund_request', '我要退款')])
    fixture.scenario = 'opening-to-moderate'
    fixture.call(updates=[u('recovery_status', '现在还是腰痛'), u('current_discomfort', '现在还是腰痛'),
                          u('usage_feedback', '之前用过恒古，效果一般'), u('used_before', '之前用过恒古'),
                          u('moderate_feedback', '效果一般')],
                 sop_id='repurchase_opening', entry_scenario='repurchase')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dict(status='passed', source='real SOPEngine; injected inference',
                                   business_writes=False, receipts='synthetic', rows=fixture.rows),
                              ensure_ascii=False, indent=2) + '\n')
    transcript = [dict(customer=row['command'].get('context', {}).get('new_customer_message'),
                       advisor=row['result']['reply_text'], stage=row['result']['projection']['stage'])
                  for row in fixture.rows if row['scenario'] == 'owner-example'
                  and row['command']['action'] in ('reply', 'reply_prepared')]
    (OUT.parent / 'dialogue.json').write_text(json.dumps(dict(scope='isolated; injected inference; synthetic receipts',
                                                            turns=transcript), ensure_ascii=False, indent=2) + '\n')
    print(f'PASS: {len(fixture.rows)} native envelopes -> {OUT}')


if __name__ == '__main__':
    build()

"""Real SOPEngine envelopes for the Java refund boundary, with no provider or business I/O."""
import asyncio
import copy
import json
from pathlib import Path

from intake_sop import advance
from reception_agent import handle, VERSION
from test_repurchase_sop import Runner, u


SOURCES = (
    'first_consultation', 'repurchase_positive_feedback', 'repurchase_moderate_feedback', 'consultation_negative_feedback',
    'first_use_recommendation', 'first_use_other_medication', 'internet_hospital_referral',
    'consultation_unknown_diagnosis', 'first_consultation_purchase', 'preventive_care_consultation',
)
REFUND_ID = 'refund_after_sales'


async def build():
    rows = []

    async def record(scenario, command, updates=()):
        result = await handle(command, Runner(updates))
        rows.append(dict(scenario=scenario, command=copy.deepcopy(command), result=copy.deepcopy(result)))
        return result

    for source in SOURCES:
        scenario = f'{source}-to-refund'
        binding = dict(scope='refund-java-native-fixture', conversation_id=source,
                       request_id='source-seed', through_seq=1)
        analysis = dict(updates=[], control='continue', control_evidence=None, optional_question=None)
        # Source scaffolding is created by the real native reducer, not a hand-built run_state.
        saved = await advance(dict(action='advance', binding=binding, saved=None, sop_id=source,
                                   sop_version='1', has_customer_message=True, analysis=analysis))
        saved.update(version=VERSION, agent_state={}, analysis=analysis, reply_text=None)
        binding = dict(binding, request_id='refund-prepare', through_seq=2)
        command = dict(action='prepare', binding=binding, saved=saved, sop_id=source, sop_version='1',
                       has_customer_message=True,
                       context=dict(prior_messages=[], new_customer_message='我要退款',
                                    business_facts={}, analyses={}))
        prepared = await record(scenario, command, [u('refund_request', '我要退款')])
        assert prepared['sop_id'] == REFUND_ID, (source, prepared['sop_id'])
        assert prepared['previous_sop_run']['sop_run_id'] == saved['sop_run_id']
        assert prepared['sop_run_id'] != saved['sop_run_id']
        assert prepared['projection']['fact_basis'] == 'customer_messages'
        assert prepared['projection']['completion_basis'] == 'conversation_only'
        assert prepared['projection']['sales_facts'] == prepared['previous_sop_run']['projection']['sales_facts']
        assert prepared['projection']['slots'] == prepared['previous_sop_run']['projection']['slots']

        reply_command = copy.deepcopy(command)
        reply_command.update(action='reply_prepared', prepared=prepared)
        replied = await record(scenario, reply_command)
        delivery = dict(action='delivered', binding=binding, saved=replied, sop_id=REFUND_ID,
                        sop_version='1', delivery_receipt=dict(message_id=f'm-{source}', seq=3))
        delivered = await record(scenario, delivery)
        assert delivered['sop_run_id'] == replied['sop_run_id']
        assert delivered['previous_sop_run'] == replied['previous_sop_run']

        followup = dict(action='reply', binding=dict(binding, request_id='refund-followup', through_seq=4),
                        saved=delivered, sop_id=REFUND_ID, sop_version='1', has_customer_message=True,
                        context=dict(prior_messages=[dict(role='user', content='我要退款')],
                                     new_customer_message='处方没开，药没发，直接退款', business_facts={}, analyses={}))
        continued = await record(scenario, followup, [u('refund_request', '直接退款'),
                                                     u('refund_prescription', '处方没开', 'declined'),
                                                     u('refund_shipped', '药没发', 'declined'),
                                                     u('refund_insists', '直接退款')])
        assert continued['sop_run_id'] == replied['sop_run_id']
        assert continued['previous_sop_run'] == replied['previous_sop_run']
        assert continued['projection']['question_target'] is None
        assert '款项会原路退回，1-3 个工作日到账' in continued['reply_text']

    return rows


def main():
    rows = asyncio.run(build())
    path = Path(__file__).resolve().parents[1] / 'outputs/refund-sop-implementation-20261018/native-boundary.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(status='passed', source='real SOPEngine; injected Runner; no provider or business calls',
                                    rows=rows), ensure_ascii=False, indent=2) + '\n')
    print(f'Refund native boundary fixture: {len(rows)} envelopes -> {path}')


if __name__ == '__main__':
    main()

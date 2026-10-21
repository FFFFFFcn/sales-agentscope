"""Native-model replay with synthetic SOP identities and no business API access."""
import argparse
import asyncio
import copy
import hashlib
import json
import os
from pathlib import Path

from reception_agent import handle, native_runner
from repurchase_sop import GUIDE, USAGE_GUIDE_TEXT
from test_usage_guide_inquiry import UsageGuideInquiryTests


ROOT = Path(__file__).resolve().parents[1]
FULL_GUIDE = GUIDE['intro'] + '\n\n' + USAGE_GUIDE_TEXT


def scenarios():
    # Synthetic seed builders use an injected analysis/reply boundary only.
    rows = []
    for name, kind, text, expected in (
        ('customer521-question', 'consultation', '收到货怎么吃', 'answer_usage_guide'),
        ('order-report', 'consultation', '好的，已经买了', 'send_usage_guide'),
        ('receipt-report', 'consultation', '我收到货了', 'send_usage_guide'),
        ('first-use-how-to', 'first_use', '怎么喝，要忌口吗', 'answer_usage_guide'),
        ('repurchase-instructions', 'repurchase', '发一下完整服用指南', 'answer_usage_guide'),
        ('medication-how-to', 'medication', '收到货怎么吃', 'answer_usage_guide'),
        ('administration-route', 'consultation', '是涂的吗还是吃的', 'answer_dosage_form'),
    ):
        fixture = UsageGuideInquiryTests()
        saved = fixture.seed(kind)
        saved['agent_state'] = {}
        prior = [dict(role='assistant', content=saved['reply_text'])] if saved.get('reply_text') else []
        if name in ('customer521-question', 'order-report', 'receipt-report', 'medication-how-to'):
            prior = [dict(role='user', content='好的，已经买了'),
                     dict(role='assistant', content='好的，下午6点前的订单当天安排发出，您可以在“我的订单”查看物流。')]
        command = dict(action='prepare', saved=copy.deepcopy(saved), sop_id=saved['sop_id'],
                       sop_version='1', has_customer_message=True,
                       binding=dict(saved['binding'], request_id='usage-model-' + name,
                                    through_seq=saved['binding']['through_seq'] + 1),
                       context=dict(prior_messages=prior, new_customer_message=text,
                                    business_facts={}, analyses={}))
        rows.append(dict(case=name, command=command, expected_stage=expected))
    return rows


async def replay(cases, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    report = dict(status='running',
                  scope='isolated native models; synthetic states and identities; no customer API, delivery, or business writes',
                  source_sha256={name: hashlib.sha256((ROOT / 'scripts' / name).read_bytes()).hexdigest()
                                 for name in ('reception_agent.py', 'intake_sop.py', 'repurchase_sop.py',
                                              'first_use_sop.py', 'other_medication_sop.py',
                                              'reply_guidance.py', 'repurchase_usage_guide.json')}, rows=[])
    def write():
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2))

    semaphore = asyncio.Semaphore(2)

    async def run(case):
        async with semaphore:
            command = case['command']
            row = dict(case=case['case'], customer=command['context']['new_customer_message'], status='running',
                       expected_stage=case['expected_stage'], model_calls=[])
            report['rows'].append(row)
            write()
            async def counted(stage, prompt, data, saved):
                row['model_calls'].append(stage)
                return await native_runner(stage, prompt, data, saved)
            try:
                prepared = await handle(command, counted)
                row.update(analysis=prepared.get('analysis'), analysis_result=prepared.get('analysis_result'),
                           prepared_projection=copy.deepcopy(prepared['projection']))
                write()
                result = await handle(dict(command, action='reply_prepared', prepared=prepared), counted)
                projection = result['projection']
                row.update(stage=projection.get('stage'), reply=result.get('reply_text'),
                           projection=projection, diagnostics=result.get('errors'))
                assert projection.get('stage') == case['expected_stage'], 'wrong SOP stage'
                assert result['sop_run_id'] == command['saved']['sop_run_id'], 'run identity changed'
                assert result['sop_id'] == command['sop_id'], 'SOP identity changed'
                assert projection.get('question_target') is None, 'unexpected business question'
                expected = ('恒古骨伤愈合剂是口服的。' if case['expected_stage'] == 'answer_dosage_form' else FULL_GUIDE)
                assert result['reply_text'] == expected, 'reply differs from full fixed body'
                for field in ('package', 'accepted_package', 'quoted_package', 'link_package'):
                    assert projection.get(field) == command['saved']['projection'].get(field), 'changed ' + field
                assert projection.get('usage_start_time') is None, 'invented usage start time'
                assert projection.get('receipt_reported') is (case['case'] == 'receipt-report'), 'invented receipt'
                state = result['run_state']['steps'][-1]
                state = state.get('purchase_state') or state
                assert not state.get('guide_delivered'), 'draft marked delivered'
                if case['case'] in ('customer521-question', 'first-use-how-to', 'medication-how-to'):
                    fields = {u['field'] for u in prepared['analysis']['updates']
                              if u.get('source', 'current') == 'current' and u['status'] == 'answered'}
                    assert 'usage_guide_inquiry' in fields, 'missing how-to intent'
                    assert not fields.intersection(('dosage_form_inquiry', 'receipt_reported',
                                                    'order_reported', 'usage_started')), 'how-to question became a customer milestone'
                row['status'] = 'passed'
            except Exception as exc:
                row.update(status='failed', error=type(exc).__name__ + ': ' + str(exc))
            write()
            print(json.dumps({key: row.get(key) for key in ('case', 'status', 'stage', 'error')}, ensure_ascii=False), flush=True)

    await asyncio.gather(*(run(case) for case in cases))
    report['status'] = 'passed' if all(row['status'] == 'passed' for row in report['rows']) else 'failed'
    write()
    return report['status'] == 'passed'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT / 'outputs/usage-guide-fix-20261020/model-replay.json')
    args = parser.parse_args()
    if not os.environ.get('DEEPSEEK_API_KEY'):
        os.environ['DEEPSEEK_API_KEY'] = (ROOT / '.secrets/deepseek-api-key').read_text().strip()
    raise SystemExit(0 if asyncio.run(replay(scenarios(), args.output)) else 1)

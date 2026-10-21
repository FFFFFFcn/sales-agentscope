"""Isolated live-model dialogue; synthetic source/receipts, no customer API."""
import asyncio
import copy
import json
from datetime import datetime
from pathlib import Path

from reception_agent import handle
from moderate_feedback_sop import SOP_ID
from repurchase_sop import ENTRY
from test_moderate_feedback_sop import ModerateFeedbackTests
from test_repurchase_sop import u

OUT = Path(__file__).resolve().parents[1] / 'outputs/moderate-feedback-20261019/native-model.json'


def synthetic_source():
    seed = ModerateFeedbackTests()
    updates = [item for item in seed.completed_updates() if item['field'] != 'product_history']
    updates.append(u('product_history', '之前的使用经历记不清', 'unknown'))
    saved = seed.call(updates=updates)
    assert saved['sop_id'] == 'first_consultation' and saved['run_state']['phase'] == 'completed'
    return saved


async def main(saved):
    prior, rows = [], []
    source = 'synthetic completed intake; actual native analysis/reply; synthetic receipts; no business API'
    turns = [('我以前用过恒古骨伤愈合剂，效果一般', 'acknowledge_feedback'),
             ('我现在还是腰痛不舒服', 'offer_package'),
             ('那继续吃看看', 'quote_package'), ('好', 'send_entry')]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    run_key = datetime.now().strftime('%Y%m%d%H%M%S')
    try:
        for seq, (text, expected) in enumerate(turns, 2):
            binding = dict(scope='synthetic', conversation_id='c1',
                           request_id=f'moderate-model-{run_key}-{seq}', through_seq=seq)
            payload = dict(action='prepare', binding=binding, saved=copy.deepcopy(saved),
                           sop_id=saved['sop_id'], sop_version='1', has_customer_message=True,
                           context=dict(prior_messages=copy.deepcopy(prior), new_customer_message=text))
            prepared = await handle(payload)
            result = await handle(dict(payload, action='reply_prepared', prepared=prepared))
            row = dict(customer=text, expected=expected, sop_id=result['sop_id'], stage=result['projection']['stage'],
                       reply=result['reply_text'], analysis=result['analysis'], run_id=result['sop_run_id'])
            rows.append(row)
            OUT.write_text(json.dumps(dict(status='running', source=source, business_writes=False, turns=rows),
                                      ensure_ascii=False, indent=2) + '\n')
            assert result['sop_id'] == SOP_ID and row['stage'] == expected, row
            if expected == 'offer_package':
                assert '24天2疗程' in row['reply'] and '852' not in row['reply']
                assert not any(item['field'] in ('safety_issue', 'negative_feedback') and item['status'] == 'answered'
                               for item in row['analysis']['updates']), row
            if expected == 'quote_package':
                assert all(token in row['reply'] for token in ('12瓶', '24天', '852元', '216元', '1盒田七镇痛膏'))
                assert ENTRY not in row['reply']
            if expected == 'send_entry':
                assert ENTRY in row['reply'] and '2个疗程' in row['reply']
            saved = await handle(dict(payload, action='delivered', sop_id=result['sop_id'], saved=result,
                                      delivery_receipt=dict(message_id=f'synthetic-moderate-{seq}', seq=seq)))
            prior.extend([dict(role='user', content=text), dict(role='assistant', content=row['reply'])])
            print(f'PASS turn {seq - 1}: {expected}', flush=True)
    except Exception as exc:
        OUT.write_text(json.dumps(dict(status='failed', source=source, business_writes=False,
                                       error_type=type(exc).__name__, error=str(exc), turns=rows),
                                  ensure_ascii=False, indent=2) + '\n')
        raise
    OUT.write_text(json.dumps(dict(status='passed', source=source, business_writes=False, turns=rows),
                              ensure_ascii=False, indent=2) + '\n')
    print(f'PASS: {len(rows)} actual model turns -> {OUT}')


if __name__ == '__main__':
    asyncio.run(main(synthetic_source()))

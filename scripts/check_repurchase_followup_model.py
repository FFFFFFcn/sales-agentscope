"""Isolated native-model follow-up check; synthetic receipts, no business writes."""
import asyncio
import contextlib
import json
import sys
from pathlib import Path
from reception_agent import handle
from test_repurchase_followup import RepurchaseFollowupTests
from repurchase_sop import ENTRY

OUT = Path('outputs/repurchase-followup-20261016/model-check.json')

async def main():
    fixture = RepurchaseFollowupTests()
    saved = await asyncio.to_thread(fixture.enter, current_symptoms=False)
    prior = [dict(role='user', content=fixture.payload['context']['new_customer_message']),
             dict(role='assistant', content=saved['reply_text'])]
    saved = await asyncio.to_thread(fixture.call, saved, action='delivered')
    rows = []
    cases = [('上次买了1个疗程', 'collect_duration'),
             ('实际吃了12天', 'collect_current_condition'),
             ('我现在还是腰痛不舒服', 'collect_feedback'),
             ('有没有改善，我也说不清楚', 'offer_package'),
             ('那继续吃看看', 'quote_package'), ('好', 'send_entry')]
    for seq, (text, expected) in enumerate(cases, 1):
        binding = dict(scope=saved['binding']['scope'], conversation_id=saved['binding']['conversation_id'],
                       request_id=f'isolated-followup-{seq}', through_seq=seq + 100)
        command = dict(action='prepare', binding=binding, saved=saved, sop_id=saved['sop_id'], sop_version='1',
                       has_customer_message=True, context=dict(prior_messages=prior, new_customer_message=text))
        prepared = await handle(command)
        result = await handle(dict(command, action='reply_prepared', prepared=prepared))
        rows.append(dict(customer=text, reply=result['reply_text'], analysis=result['analysis'],
                         projection=result['projection'], sop_run_id=result['sop_run_id']))
        OUT.write_text(json.dumps(dict(status='running', scope='native model; synthetic intake and receipts; no business writes', rows=rows), ensure_ascii=False, indent=2))
        assert result['projection']['stage'] == expected, f'{seq}: {result["projection"]["stage"]} != {expected}'
        if seq == 1:
            assert 'used_duration' not in result['projection']['sales_facts'], 'Purchased quantity is not actual use duration'
        if seq == 3:
            assert result['projection']['sales_facts'].get('negative_feedback', {}).get('status') != 'answered'
        if seq == 6:
            assert ENTRY in result['reply_text']
        saved = await handle(dict(action='delivered', binding=binding, saved=result, sop_id=result['sop_id'], sop_version='1',
                                  delivery_receipt=dict(message_id=f'isolated-followup-{seq}', synthetic=True)))
        prior.extend([dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])])
        print(f'turn {seq}: {expected}', file=sys.stderr, flush=True)
    OUT.write_text(json.dumps(dict(status='passed', scope='native model; synthetic intake and receipts; no business writes', rows=rows,
                                   final_projection=saved['projection']), ensure_ascii=False, indent=2))
    return dict(status='passed', turns=len(rows), output=str(OUT))

if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        result = asyncio.run(main())
    print(json.dumps(result, ensure_ascii=False))

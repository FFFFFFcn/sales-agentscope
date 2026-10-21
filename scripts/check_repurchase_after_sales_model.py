"""Isolated native-model dialogue through shipping, receipt and usage-time recording."""
import asyncio
import contextlib
import json
from pathlib import Path
import sys
from reception_agent import handle, native_runner
from repurchase_sop import ORDER_ENTRY, USAGE_GUIDE_TEXT


async def main():
    saved, prior, rows = None, [], []
    cases = [
        ('膝盖酸痛半年了，相关疾病不清楚，目前没用药。之前用过恒古骨伤愈合剂，效果很好，已经吃了两个疗程，现在想再买。', 'offer_package'),
        ('买好了，什么时候发货', 'send_usage_guide'),
        ('收到货怎么吃', 'answer_usage_guide'),
        ('收到了', 'send_usage_guide'),
        ('今天早上开始吃的', 'usage_time_recorded')]
    output = Path('outputs/repurchase-after-sales-model-check.json')
    output.parent.mkdir(exist_ok=True)
    for seq, (text, expected) in enumerate(cases, 1):
        binding = dict(scope='isolated-after-sales-model', conversation_id='synthetic-after-sales-20261015',
                       request_id=f'after-sales-model-{seq}', through_seq=seq)
        payload = dict(action='prepare', binding=binding, saved=saved,
                       sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                       has_customer_message=True, context=dict(prior_messages=prior, new_customer_message=text))
        calls = []
        async def record(stage, prompt, data, state):
            raw, restored = await native_runner(stage, prompt, data, state)
            calls.append(dict(stage=stage, output=raw))
            raw_path = Path(f'outputs/repurchase-after-sales-turn-{seq}-{stage}.json')
            raw_path.write_text(json.dumps(dict(output=raw), ensure_ascii=False, indent=2))
            return raw, restored
        prepared = await handle(payload, record)
        final = await handle(dict(payload, action='reply_prepared', prepared=prepared,
                                  context=dict(payload['context'], business_facts={}, analyses={})), record)
        rows.append(dict(customer=text, reply=final['reply_text'], projection=final['projection'],
                         sop_run_id=final['sop_run_id'], calls=calls))
        output.write_text(json.dumps(dict(status='running', rows=rows), ensure_ascii=False, indent=2))
        actual = final['projection'].get('stage', final['projection'].get('outcome'))
        if actual != expected:
            raise AssertionError(f'Turn {seq}: expected {expected}, got {actual}')
        if seq == 2 and ORDER_ENTRY not in final['reply_text']:
            raise AssertionError('Missing exact order lookup entry')
        if expected in ('send_usage_guide', 'answer_usage_guide') and USAGE_GUIDE_TEXT not in final['reply_text']:
            raise AssertionError('Missing complete usage guide')
        saved = await handle(dict(action='delivered', binding=binding, saved=final,
                                  sop_id=final['sop_id'], sop_version='1', has_customer_message=True,
                                  delivery_receipt=dict(message_id=f'synthetic-after-sales-{seq}', synthetic=True)))
        prior += [dict(role='user', content=text), dict(role='assistant', content=final['reply_text'])]
        print(json.dumps(dict(turn=seq, stage=expected), ensure_ascii=False), file=sys.stderr, flush=True)
    assert saved['projection']['usage_start_time']['value'] in cases[-1][0]
    assert saved['projection']['usage_guide_status'] == 'sent'
    output.write_text(json.dumps(dict(status='passed', scope='isolated native models and synthetic receipts; no business writes',
                                     rows=rows, final_projection=saved['projection']), ensure_ascii=False, indent=2))
    return dict(status='passed', turns=len(rows), output=str(output))


if __name__ == '__main__':
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result = asyncio.run(main())
    except Exception as exc:
        print(json.dumps(dict(status='failed', error_type=type(exc).__name__), ensure_ascii=False))
        raise SystemExit(1)
    print(json.dumps(result, ensure_ascii=False))

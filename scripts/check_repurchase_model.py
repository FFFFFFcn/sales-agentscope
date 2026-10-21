"""Isolated native-model acceptance: no customer API, no channel sending, no shared state writes."""
import asyncio
import contextlib
import json
from pathlib import Path
import sys
from reception_agent import handle, native_runner
from repurchase_sop import ENTRY, SOP_ID


async def main():
    rows, saved, prior = [], None, []
    messages = ['膝盖酸痛半年了，相关疾病不清楚，目前没用药。之前用过恒古骨伤愈合剂，效果很好，已经吃了两个疗程，现在想再买。',
                '那继续吃看看', '好']
    start = 1
    if '--resume' in sys.argv:
        saved = json.loads(Path('outputs/repurchase-model-turn-1-saved.json').read_text())
        rows = json.loads(Path('outputs/repurchase-sop-model-check.json').read_text())['rows'][:1]
        prior = [dict(role='user', content=rows[0]['customer']), dict(role='assistant', content=rows[0]['reply'])]
        start = 2
    for seq, text in enumerate(messages[start - 1:], start):
        async def recording_runner(stage, prompt, data, saved_state):
            raw, state = await native_runner(stage, prompt, data, saved_state)
            path = Path(f'outputs/repurchase-model-turn-{seq}-{stage}.json')
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(dict(input=data, output=raw), ensure_ascii=False, indent=2))
            return raw, state
        binding = dict(scope='isolated-repurchase-model', conversation_id='synthetic-repurchase-20261015',
                       request_id=f'model-{seq}', through_seq=seq)
        payload = dict(action='prepare', binding=binding, saved=saved,
                       sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                       has_customer_message=True,
                       context=dict(prior_messages=prior, new_customer_message=text))
        prepared = await handle(payload, recording_runner)
        joined = dict(payload, action='reply_prepared', prepared=prepared,
                      context=dict(payload['context'], business_facts={}, analyses={}))
        result = await handle(joined, recording_runner)
        expected = ('offer_package', 'quote_package', 'send_entry')[seq - 1]
        row = dict(customer=text, reply=result['reply_text'], sop_id=result['sop_id'],
                   sop_run_id=result['sop_run_id'], projection=result['projection'],
                   analysis=prepared['analysis'], transition=result.get('transition'))
        rows.append(row)
        output = Path('outputs/repurchase-sop-model-check.json')
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(dict(status='running', rows=rows), ensure_ascii=False, indent=2))
        if result['sop_id'] != SOP_ID or result['projection']['stage'] != expected:
            raise AssertionError(f'Turn {seq}: expected {expected}, got {result["projection"].get("stage", result["projection"]["outcome"])}')
        if seq == 3 and ENTRY not in result['reply_text']:
            raise AssertionError('Missing exact purchase entry')
        saved = await handle(dict(action='delivered', binding=binding, saved=result,
                                  sop_id=result['sop_id'], sop_version='1', has_customer_message=True,
                                  delivery_receipt=dict(message_id=f'isolated-receipt-{seq}', synthetic=True)))
        Path(f'outputs/repurchase-model-turn-{seq}-saved.json').write_text(json.dumps(saved, ensure_ascii=False, indent=2))
        prior += [dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])]
        print(json.dumps(dict(turn=seq, sop_id=result['sop_id'], stage=expected), ensure_ascii=False), file=sys.stderr, flush=True)
    output.write_text(json.dumps(dict(status='passed', scope='isolated native models; synthetic delivery receipts; no customer business writes',
                                    rows=rows, final_projection=saved['projection']), ensure_ascii=False, indent=2))
    return dict(status='passed', turns=len(rows), output=str(output))


if __name__ == '__main__':
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result = asyncio.run(main())
    except Exception as exc:
        print(json.dumps(dict(status='failed', error_type=type(exc).__name__,
                              error=str(exc) if isinstance(exc, (ValueError, AssertionError)) else 'native model failure'), ensure_ascii=False))
        raise SystemExit(1)
    print(json.dumps(result, ensure_ascii=False))

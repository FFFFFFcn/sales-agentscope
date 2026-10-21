"""Native short-reply regression after a synthetic natural detour; no business writes."""
import asyncio
import contextlib
import copy
import json
from pathlib import Path
import sys

from reception_agent import handle
from test_repurchase_sop import RepurchaseTests
from test_natural_reception import RoutingRunner

OUT = Path('outputs/natural-reception-20261016/short-detour-check.json')


async def main():
    fixture = RepurchaseTests()
    offered = await asyncio.to_thread(fixture.enter)
    original_customer = fixture.payload['context']['new_customer_message']
    saved = await asyncio.to_thread(fixture.call, offered, action='delivered')
    prior = [dict(role='user', content=original_customer), dict(role='assistant', content=offered['reply_text'])]
    rows = []
    def write(status):
        OUT.write_text(json.dumps(dict(status=status,
                      scope='synthetic state and receipts; native model for short replies; no business writes',
                      rows=rows), ensure_ascii=False, indent=2))
    cases = [('今天真累', 'seed'), ('好', 'native'), ('继续聊电影吧，我想看点轻松的喜剧', 'native')]
    try:
        for index, (text, kind) in enumerate(cases, 1):
            binding = dict(scope=saved['binding']['scope'], conversation_id=saved['binding']['conversation_id'],
                           request_id=f'short-detour-{index}', through_seq=200 + index)
            command = dict(action='prepare', binding=binding, saved=saved, sop_id=saved['sop_id'],
                           sop_version='1', has_customer_message=True,
                           context=dict(prior_messages=copy.deepcopy(prior), new_customer_message=text))
            runner = RoutingRunner(mode='natural', text='先歇口气吧。') if kind == 'seed' else None
            prepared = await handle(command, runner)
            result = await handle(dict(command, action='reply_prepared', prepared=prepared), runner)
            rows.append(dict(customer=text, reply=result['reply_text'], analysis=result['analysis'],
                             conversation_state=result['conversation_state']))
            write('running')
            assert result['conversation_state']['mode'] == 'natural', result['analysis']
            assert not any(u['field'] in ('package_acceptance', 'quote_confirmation', 'request_link')
                           for u in result['analysis']['updates']), result['analysis']
            assert result['projection']['stage'] == saved['projection']['stage']
            assert not any(word in result['reply_text'] for word in ('套餐', '#小程序', '疗程'))
            saved = await handle(dict(action='delivered', binding=binding, saved=result,
                                 sop_id=result['sop_id'], sop_version='1',
                                 delivery_receipt=dict(message_id=binding['request_id'], synthetic=True)))
            prior.extend([dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])])
            print(f'turn {index}: natural', file=sys.stderr, flush=True)
        write('passed')
    except Exception:
        write('failed')
        raise
    return dict(status='passed', native_turns=2, output=str(OUT))


if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        result = asyncio.run(main())
    print(json.dumps(result, ensure_ascii=False))

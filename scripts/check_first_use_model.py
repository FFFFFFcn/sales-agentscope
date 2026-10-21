"""Isolated native-model check; synthetic receipts and no customer API calls."""
import asyncio
import contextlib
import json
from pathlib import Path
import sys
from reception_agent import handle, native_runner
from first_use_sop import SOP_ID, ENTRY
from repurchase_sop import USAGE_GUIDE_TEXT


async def main():
    saved, prior, rows = None, [], []
    turns = [
        ('膝盖酸痛半年，医院确诊骨关节炎，受凉会加重，没有晨僵，没有旧伤，走路有点受影响，目前没有用药，也没有用过恒古骨伤愈合剂，想请你推荐用药。', 'introduce_product'),
        ('我可以吃的是吧', 'explain_product'),
        ('3个疗程多少钱', 'quote_package'),
        ('太贵了，我先用1个疗程看看吧', 'quote_package'),
        ('好的', 'send_entry'),
        ('买好了，什么时候发货', 'send_usage_guide'),
        ('收到货怎么吃', 'answer_usage_guide'),
        ('收到货了，今天已经开始吃了', 'send_usage_guide'),
        ('继续', 'usage_time_recorded')]
    output = Path('outputs/first-use-sop-model-check.json')
    for seq, (text, expected) in enumerate(turns, 1):
        binding = dict(scope='isolated-first-use', conversation_id='first-use-model-20261015', request_id=f'first-use-{seq}', through_seq=seq)
        payload = dict(action='prepare', binding=binding, saved=saved,
                       sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                       has_customer_message=True, context=dict(prior_messages=prior, new_customer_message=text))
        prepared = await handle(payload)
        result = await handle(dict(payload, action='reply_prepared', prepared=prepared,
                                   context=dict(payload['context'], business_facts={}, analyses={})))
        rows.append(dict(customer=text, reply=result['reply_text'], analysis=prepared['analysis'], projection=result['projection'], sop_id=result['sop_id']))
        output.write_text(json.dumps(dict(status='running', rows=rows), ensure_ascii=False, indent=2))
        assert result['sop_id'] == SOP_ID, result['sop_id']
        assert result['projection']['stage'] == expected, (seq, result['projection']['stage'], expected)
        if expected == 'send_entry':
            assert ENTRY in result['reply_text']
        if expected in ('send_usage_guide', 'answer_usage_guide'):
            assert USAGE_GUIDE_TEXT in result['reply_text']
            assert '开始使用时间' in result['reply_text']
        saved = await handle(dict(action='delivered', binding=binding, saved=result, sop_id=SOP_ID,
                                  sop_version='1', has_customer_message=True,
                                  delivery_receipt=dict(message_id=f'synthetic-first-use-{seq}', synthetic=True)))
        prior += [dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])]
        print(json.dumps(dict(turn=seq, stage=expected)), file=sys.stderr, flush=True)
    output.write_text(json.dumps(dict(status='passed', scope='isolated native model; synthetic delivery; no customer business writes', rows=rows), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        asyncio.run(main())

"""Isolated native-model acceptance: synthetic history/receipts, no customer API."""
import asyncio
import copy
import json
from pathlib import Path
from reception_agent import handle
from consultation_purchase_sop import SOP_ID, ENTRY

OUT = Path('outputs/consultation-purchase-20261016/native-model.json')


async def main():
    prior, rows, saved = [], [], None
    turns = [
        ('我膝盖走路痛2个多月了，医院确诊骨关节炎，没有受凉加重，没有晨僵，没有旧伤，走路有影响，目前理疗、贴药膏，没用过恒古骨伤愈合剂，想了解一下这个药。', 'introduce_product'),
        ('这个贵吗', 'quote_package'),
        ('还是很贵啊', 'price_objection'),
        ('试试看吧', 'send_entry'),
        ('知道了', 'wait_order'),
    ]
    for seq, (text, expected) in enumerate(turns, 1):
        binding = dict(scope='isolated-consultation-purchase', conversation_id='purchase-model-20261016',
                       request_id=f'consultation-purchase-model-{seq}', through_seq=seq)
        payload = dict(action='prepare', binding=binding, saved=saved,
                       sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                       has_customer_message=True, context=dict(prior_messages=prior, new_customer_message=text))
        prepared = await handle(payload)
        result = await handle(dict(payload, action='reply_prepared', prepared=prepared))
        rows.append(dict(customer=text, expected=expected, sop_id=result['sop_id'],
                         stage=result['projection']['stage'], reply=result['reply_text'],
                         analysis=result['analysis'], run_id=result['sop_run_id']))
        OUT.write_text(json.dumps(dict(status='running', turns=rows), ensure_ascii=False, indent=2))
        assert result['sop_id'] == SOP_ID, rows[-1]
        assert result['projection']['stage'] == expected, rows[-1]
        if expected == 'quote_package':
            assert all(s in result['reply_text'] for s in ('2个疗程', '12瓶', '24天', '852元', '216元'))
        if expected == 'price_objection':
            assert '1盒田七镇痛膏' in result['reply_text']
            assert '852' not in result['reply_text'] and '口服处方药' not in result['reply_text']
        if expected == 'send_entry':
            assert ENTRY in result['reply_text'] and '852' not in result['reply_text']
        receipt = dict(message_id=f'synthetic-purchase-message-{seq}', seq=seq)
        saved = await handle(dict(payload, action='delivered', sop_id=result['sop_id'], saved=result,
                                  delivery_receipt=receipt))
        prior += [dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])]
    OUT.write_text(json.dumps(dict(status='passed', business_writes=False, receipts='synthetic', turns=rows), ensure_ascii=False, indent=2))
    print(f'PASS: {len(rows)} native model turns; {OUT}')


if __name__ == '__main__':
    asyncio.run(main())

"""Native-model acceptance for the configured medication-to-after-sales dialogue."""
import asyncio
import contextlib
import json
import sys
from pathlib import Path
from reception_agent import handle
from other_medication_sop import SOP_ID, ASK_TEXT
from first_use_sop import ENTRY
from repurchase_sop import USAGE_GUIDE_TEXT

OUTPUT = Path(__file__).resolve().parents[1] / 'outputs/other-medication-extension-20261018/model-check.json'


async def scenario(case, medicine):
    prior, saved, rows = [], None, []
    turns = [
        ('没使用过恒古骨伤愈合剂，有在用其他的药。', 'ask_medication'),
        (medicine, 'introduce_orthopedic' if case == 'orthopedic' else 'introduce_unrelated'),
        ('我可以吃的是吧', 'explain_product'),
        ('3个疗程多少钱', 'quote_package'),
        ('太贵了，我先用1个疗程看看吧', 'quote_package'),
        ('好的', 'send_entry'),
        ('买好了，什么时候发货', 'send_usage_guide'),
        ('收到货怎么吃', 'answer_usage_guide'),
        ('收到货了', 'send_usage_guide'),
    ]
    for seq, (text, expected) in enumerate(turns, 1):
        binding = dict(scope='synthetic', conversation_id=f'medication-extension-{case}',
                       request_id=f'medication-extension-{case}-{seq}', through_seq=seq)
        result = await handle(dict(action='reply', binding=binding, saved=saved,
                                   sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                                   has_customer_message=True, context=dict(prior_messages=prior,
                                   new_customer_message=text, business_facts={}, analyses={})))
        rows.append(dict(case=case, turn=seq, expected=expected, result=result))
        assert result['sop_id'] == SOP_ID, (case, seq, result['sop_id'])
        assert result['projection']['stage'] == expected, (case, seq, result['projection']['stage'], expected)
        if seq == 1:
            assert result['reply_text'] == ASK_TEXT
        if seq == 3:
            assert '九味药材' in result['reply_text'] and '3个疗程' in result['reply_text']
        if seq == 4:
            assert all(x in result['reply_text'] for x in ('36天', '18瓶', '1278元', '324元'))
        if seq == 5:
            assert all(x in result['reply_text'] for x in ('12天', '6瓶', '456元', '78元'))
        if seq == 6:
            assert ENTRY in result['reply_text'] and '1个疗程' in result['reply_text']
        if expected in ('send_usage_guide', 'answer_usage_guide'):
            assert USAGE_GUIDE_TEXT in result['reply_text']
            assert '开始使用时间' in result['reply_text']
        saved = await handle(dict(action='delivered', binding=binding, saved=result, sop_id=SOP_ID,
                                  sop_version='1', has_customer_message=True,
                                  delivery_receipt=dict(message_id=f'synthetic-{case}-{seq}', synthetic=True)))
        prior += [dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])]
        print(json.dumps(dict(case=case, turn=seq, stage=expected)), file=sys.stderr, flush=True)
    assert saved['projection']['usage_guide_status'] == 'sent'
    return rows


async def main():
    rows = []
    for case, medicine in [('orthopedic', '现在在吃盐酸氨基葡萄糖片，是治疗膝关节的问题。'),
                           ('unrelated', '现在在吃氯雷他定片，是治疗过敏的。')]:
        try:
            rows.extend(await scenario(case, medicine))
        except Exception as failure:
            OUTPUT.write_text(json.dumps(dict(status='failed', failed_case=case, error_type=type(failure).__name__,
                                              rows=rows), ensure_ascii=False, indent=2))
            raise
    OUTPUT.write_text(json.dumps(dict(status='passed', scope='synthetic native model and receipts; no customer business writes',
                                      rows=rows), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        asyncio.run(main())

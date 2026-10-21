"""Isolated native-model checks, synthetic conversations and delivery receipts."""
import asyncio
import contextlib
import json
from pathlib import Path
import sys
from reception_agent import handle
from other_medication_sop import SOP_ID, ASK_TEXT, ORTHOPEDIC_TEXT, UNRELATED_TEXT, SCOPE_TEXT


async def main():
    root = Path(__file__).resolve().parents[1]
    output = root / 'outputs/other-medication-extension-20261018/intro-model-check.json'
    cases = [
        ('orthopedic', [('没使用过恒古骨伤愈合剂，有在用其他的药。', 'ask_medication', ASK_TEXT),
                        ('现在在吃盐酸氨基葡萄糖片，是治疗膝关节的问题。', 'introduce_orthopedic', ORTHOPEDIC_TEXT + '\n\n' + SCOPE_TEXT),
                        ('我再看一下药盒。', 'wait_customer', None)]),
        ('unrelated', [('没有用过恒古骨伤愈合剂，目前在吃氯雷他定片治疗过敏。', 'introduce_unrelated', UNRELATED_TEXT + '\n\n' + SCOPE_TEXT)]),
        ('unclear', [('没用过恒古骨伤愈合剂，现在在用其他的药，但药名我不记得了。', 'wait_medication', None)]),
    ]
    rows = []
    try:
        for case, turns in cases:
            saved, prior = None, []
            for seq, (text, expected, configured) in enumerate(turns, 1):
                binding = dict(scope='synthetic', conversation_id='medication-model-' + case,
                               request_id=f'medication-model-{case}-{seq}', through_seq=seq)
                result = await handle(dict(action='reply', binding=binding, saved=saved,
                                           sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                                           has_customer_message=True, context=dict(prior_messages=prior,
                                           new_customer_message=text, business_facts={}, analyses={})))
                rows.append(dict(case=case, turn=seq, expected=expected, result=result))
                assert result['sop_id'] == SOP_ID, (case, result['sop_id'])
                assert result['projection']['stage'] == expected, (case, seq, result['projection']['stage'])
                if configured:
                    assert result['reply_text'] == configured
                saved = await handle(dict(action='delivered', binding=binding, saved=result, sop_id=SOP_ID,
                                          sop_version='1', has_customer_message=True,
                                          delivery_receipt=dict(message_id=f'synthetic-medication-{case}-{seq}', synthetic=True)))
                prior += [dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])]
                print(json.dumps(dict(case=case, turn=seq, stage=expected)), file=sys.stderr, flush=True)
    except Exception:
        output.write_text(json.dumps(dict(status='failed', rows=rows), ensure_ascii=False, indent=2))
        raise
    output.write_text(json.dumps(dict(status='passed', scope='isolated native model; synthetic receipts; no customer business writes', rows=rows), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        asyncio.run(main())

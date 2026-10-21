"""Native model check with synthetic conversations/receipts; no customer business writes."""
import asyncio
import copy
import json
from pathlib import Path
from reception_agent import handle
from preventive_care_sop import SOP_ID, ENTRY

OUT = Path('outputs/preventive-care-20261016/native-model.json')
FIXTURES = OUT.with_name('native-fixtures.json')


async def main():
    if OUT.exists():
        import time
        stamp = time.time_ns()
        OUT.rename(OUT.with_name(f'native-model-{stamp}.json'))
        if FIXTURES.exists():
            FIXTURES.rename(FIXTURES.with_name(f'native-fixtures-{stamp}.json'))
    rows, fixtures = [], []

    def save(status):
        OUT.write_text(json.dumps(dict(status=status, business_writes=False, receipts='synthetic', rows=rows), ensure_ascii=False, indent=2))
        FIXTURES.write_text(json.dumps(fixtures, ensure_ascii=False, indent=2))

    async def call(command):
        result = await handle(command)
        fixtures.append(dict(command=copy.deepcopy(command), result=copy.deepcopy(result)))
        return result

    async def dialogue(name, turns):
        saved, prior = None, []
        for seq, (text, expected_sop, expected_stage) in enumerate(turns, 1):
            command = dict(action='prepare', sop_id=saved['sop_id'] if saved else 'first_consultation',
                           sop_version='1', saved=saved,
                           binding=dict(scope='synthetic-preventive-care', conversation_id=name,
                                        request_id=f'{name}-{seq}', through_seq=seq),
                           context=dict(prior_messages=copy.deepcopy(prior), new_customer_message=text))
            prepared = await call(command)
            result = await call(dict(command, action='reply_prepared', prepared=prepared))
            row = dict(case=name, customer=text, sop_id=result['sop_id'], projection=result['projection'],
                       analysis=result['analysis'], reply=result['reply_text'])
            rows.append(row)
            save('running')
            assert result['sop_id'] == expected_sop, row
            if expected_stage:
                assert result['projection'].get('stage') == expected_stage, row
            if result['sop_id'] == 'first_consultation' and seq == 1:
                assert result['asked_target'] == 'preventive_care_intent', row
            if expected_stage == 'quote_package':
                assert all(x in result['reply_text'] for x in ('1个疗程', '6瓶', '12天', '456元', '78元')), row
                assert ENTRY not in result['reply_text'], row
            if expected_stage == 'send_entry':
                assert ENTRY in result['reply_text'] and '医生' in result['reply_text'], row
                assert result['projection']['prescription_status'] == 'unknown', row
            saved = await call(dict(command, action='delivered', sop_id=result['sop_id'], saved=result,
                                    delivery_receipt=dict(message_id=f'synthetic-{name}-{seq}')))
            prior += [dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])]

    try:
        await dialogue('confirmation', [
            ('我现在身体没有任何不舒服。', 'first_consultation', None),
            ('是的', SOP_ID, 'introduce_product'),
            ('好的，了解了', SOP_ID, 'explain_suitability'),
            ('1个疗程多少钱', SOP_ID, 'quote_package'),
            ('好', SOP_ID, 'explain_suitability'),
            ('把预约开方的链接发我，我先让医生评估', SOP_ID, 'send_entry'),
            ('知道了', SOP_ID, 'wait_assessment'),
            ('其实最近膝盖有点酸痛，想咨询这个问题', 'first_consultation', None),
        ])
        boundaries = [
            ('我没有不舒服，只想预防保健，增强体质。', True),
            ('我没有疾病。', False),
            ('我妈妈没有不舒服，只想预防保健。', False),
            ('如果没有症状，只想保健能不能吃？', False),
            ('我膝盖痛，不是为了保健。', False),
        ]
        for i, (text, expected) in enumerate(boundaries):
            command = dict(action='prepare', sop_id='first_consultation', sop_version='1', saved=None,
                           binding=dict(scope='synthetic-preventive-care', conversation_id=f'boundary-{i}',
                                        request_id=f'boundary-{i}-1', through_seq=1),
                           context=dict(prior_messages=[], new_customer_message=text))
            result = await call(command)
            rows.append(dict(case='boundary', customer=text, expected_entry=expected,
                             sop_id=result['sop_id'], analysis=result['analysis']))
            save('running')
            assert (result['sop_id'] == SOP_ID) == expected, rows[-1]
        save('passed')
        print(f'PASS: 8 dialogue turns and 5 boundaries; {OUT}')
    except Exception:
        save('failed')
        raise


if __name__ == '__main__':
    asyncio.run(main())

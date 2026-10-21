"""Native-model acceptance with synthetic conversations and message receipts."""
import asyncio
import copy
import json
from pathlib import Path
from reception_agent import handle
from unknown_diagnosis_sop import SOP_ID, OFFER, INTRO, ARCHIVE, BOOKED

OUT = Path('outputs/unknown-diagnosis-model-check.json')
FIXTURES = Path('outputs/unknown-diagnosis-model-fixtures.json')


async def main():
    if OUT.exists():
        import time
        OUT.rename(OUT.with_name(f'unknown-diagnosis-model-check-{time.time_ns()}.json'))
    rows, fixtures, history, saved = [], [], [], None

    def save(status):
        OUT.write_text(json.dumps(dict(status=status, business_writes=False, receipts='synthetic', rows=rows),
                                  ensure_ascii=False, indent=2))
        FIXTURES.write_text(json.dumps(fixtures, ensure_ascii=False, indent=2))

    async def call(payload):
        result = await handle(payload)
        fixtures.append(dict(command=copy.deepcopy(payload), result=copy.deepcopy(result)))
        return result

    try:
        # Begin in intake, then answer its actually delivered diagnosis question.
        turns = [('我膝盖酸痛半年了。', None, None),
                 ('不知道', 'offer_referral', OFFER),
                 ('可以的', 'send_doctor_intro', INTRO),
                 ('好的', 'collect_archive', ARCHIVE),
                 ('已填完回复', 'send_booking', BOOKED)]
        for seq, (text, stage, expected) in enumerate(turns, 1):
            payload = dict(action='prepare', sop_id=saved['sop_id'] if saved else 'first_consultation',
                           sop_version='1', saved=saved,
                           binding=dict(scope='synthetic-unknown-diagnosis-model', conversation_id='dialogue',
                                        request_id=f'r{seq}', through_seq=seq),
                           context=dict(prior_messages=history, new_customer_message=text))
            prepared = await call(payload)
            result = await call(dict(payload, action='reply_prepared', prepared=prepared))
            rows.append(dict(case='dialogue', customer=text, sop_id=result['sop_id'],
                             projection=result['projection'], analysis=result['analysis'], reply=result['reply_text']))
            save('running')
            if stage is None:
                assert result['sop_id'] == 'first_consultation' and result['asked_target'] == 'diagnosis', rows[-1]
            else:
                assert result['sop_id'] == SOP_ID and result['projection']['stage'] == stage, rows[-1]
                assert result['reply_text'] == expected, rows[-1]
            history += [dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])]
            saved = await call(dict(action='delivered', sop_id=result['sop_id'], sop_version='1', saved=result,
                                    binding=result['binding'], delivery_receipt=dict(message_id=f'synthetic-{seq}')))
        assert saved['run_state']['phase'] == 'completed'
        assert saved['projection']['completion_basis'] == 'conversation_only'

        boundaries = [('我不知道自己是什么病，就是膝盖疼。', True),
                      ('没检查过，不清楚是什么问题。', True),
                      ('我膝盖疼。', False), ('我怀疑是腰突，还没确诊。', False),
                      ('我妈妈不知道是什么病。', False), ('我不想说是什么病。', False),
                      ('没有确诊。', False), ('不知道', False),
                      ('医院确诊骨关节炎。', False)]

        async def boundary(index, text, should_enter):
            payload = dict(action='prepare', sop_id='first_consultation', sop_version='1', saved=None,
                           binding=dict(scope='synthetic-unknown-diagnosis-model', conversation_id=f'boundary-{index}',
                                        request_id='r1', through_seq=1),
                           context=dict(prior_messages=[], new_customer_message=text))
            result = await call(payload)
            row = dict(case='boundary', customer=text, expected_entry=should_enter,
                       sop_id=result['sop_id'], analysis=result['analysis'])
            rows.append(row)
            save('running')
            assert (result['sop_id'] == SOP_ID) == should_enter, row

        checks = await asyncio.gather(*(boundary(i, text, expected) for i, (text, expected) in enumerate(boundaries)),
                                      return_exceptions=True)
        for check in checks:
            if isinstance(check, BaseException):
                raise check
        save('passed')
        print(f'PASS: 5 dialogue turns, 9 boundaries; {OUT}')
    except Exception:
        save('failed')
        raise


if __name__ == '__main__':
    asyncio.run(main())

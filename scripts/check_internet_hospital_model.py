"""Synthetic native-model acceptance; no business customer/booking calls."""
import asyncio
import contextlib
import json
from pathlib import Path
import sys
from reception_agent import handle
from internet_hospital_sop import SOP_ID, INTRO, ARCHIVE, BOOKED

OUTPUT = Path('outputs/internet-hospital-referral-model-check.json')

async def main():
    if OUTPUT.exists():
        import time
        OUTPUT.rename(OUTPUT.with_name(f'internet-hospital-referral-model-check-{time.time_ns()}.json'))
    rows = []
    history = []
    saved = None
    try:
        for seq, (text, stage, expected) in enumerate([
            ('我想看胃炎，医院确诊的，这次主要想调理胃炎。', 'offer_referral', None),
            ('好的，帮我预约', 'send_doctor_intro', INTRO),
            ('好的，了解了', 'collect_archive', ARCHIVE),
            ('已填完回复', 'send_booking', BOOKED),
        ], 1):
            payload = dict(action='reply', sop_id=saved['sop_id'] if saved else 'first_consultation',
                           sop_version='1', saved=saved,
                           binding=dict(scope='synthetic-referral-model', conversation_id='flow', request_id=f'r{seq}', through_seq=seq),
                           context=dict(prior_messages=history, new_customer_message=text, business_facts={}, analyses={}))
            result = await handle(payload)
            rows.append(dict(case='dialogue', customer=text, sop_id=result['sop_id'],
                             stage=result['projection'].get('stage', result['projection']['outcome']), reply=result['reply_text'], analysis=result['analysis'], projection=result['projection']))
            OUTPUT.parent.mkdir(parents=True, exist_ok=True)
            OUTPUT.write_text(json.dumps(dict(status='running', rows=rows), ensure_ascii=False, indent=2))
            assert result['sop_id'] == SOP_ID and result['projection']['stage'] == stage, rows[-1]
            if expected:
                assert result['reply_text'] == expected
            history += [dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])]
            saved = await handle(dict(action='delivered', sop_id=SOP_ID, sop_version='1', saved=result,
                                      binding=result['binding'], delivery_receipt=dict(message_id=f'synthetic-{seq}')))
        assert saved['run_state']['phase'] == 'completed'
        cases = ['医生确诊是骨关节炎，这次就看膝盖的骨关节炎。',
                 '我也不知道是什么病，就是膝盖疼。',
                 '我有腰突也有胃炎。', '我怀疑是胃炎，还没确诊。']
        async def classify(index, text):
            result = await handle(dict(action='prepare', sop_id='first_consultation', sop_version='1', saved=None,
                                       binding=dict(scope='synthetic-referral-model', conversation_id=f'boundary-{index}', request_id='r1', through_seq=1),
                                       context=dict(prior_messages=[], new_customer_message=text)))
            row = dict(case='boundary', customer=text, sop_id=result['sop_id'], analysis=result['analysis'])
            expected_id = 'consultation_unknown_diagnosis' if index == 1 else 'first_consultation'
            assert result['sop_id'] == expected_id, row
            return row
        rows.extend(await asyncio.gather(*(classify(i, t) for i, t in enumerate(cases))))
        OUTPUT.write_text(json.dumps(dict(status='passed', completed_phase=saved['run_state']['phase'], rows=rows), ensure_ascii=False, indent=2))
    except Exception as exc:
        OUTPUT.write_text(json.dumps(dict(status='failed', failure_type=type(exc).__name__, rows=rows), ensure_ascii=False, indent=2))
        raise

if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        asyncio.run(main())
    print(str(OUTPUT))

"""Isolated model conversation, synthetic receipts, no business API calls."""
import asyncio
import contextlib
import json
import sys
from pathlib import Path
from reception_agent import handle
from negative_feedback_sop import SOP_ID, DOCTOR_INTRODUCTION, DOCTOR_INTRODUCTION_MESSAGE, DOCTOR_INTRODUCTION_IMAGE

OUTPUT = Path('outputs/doctor-intro-image-20261018/model-check.json')

async def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    saved, prior, rows = None, [], []
    cases = [
        ('我之前用过恒古骨伤愈合剂，效果不好', None),
        ('膝盖酸痛半年了，相关疾病记不清，目前没用药。受凉劳累不会加重，没有晨僵，没有旧伤，不影响活动。', 'collect_used_when'),
        ('一年前，吃了一个月', 'collect_feedback_detail'),
        ('吃了头晕，也没有好', 'check_current_discomfort'),
        ('现在没有头晕了', 'invite_consultation'),
        ('问诊需要钱吗', 'invite_consultation'),
        ('好的，帮我安排', 'send_doctor_intro'),
        ('好的', 'collect_archive'),
        ('已填完', 'archive_ack'),
        ('好的', 'send_consultation_entry'),
        ('收到', 'wait_consultation'),
    ]
    if '--sequence-only' in sys.argv:
        cases = cases[:2]
    try:
        for seq, (text, expected) in enumerate(cases, 1):
            binding = dict(scope='isolated-negative-sequence', conversation_id='synthetic-negative-sequence-20261015',
                           request_id=f'negative-{seq}', through_seq=seq)
            payload = dict(action='prepare', binding=binding, saved=saved, sop_version='1',
                           sop_id=saved['sop_id'] if saved else 'first_consultation',
                           has_customer_message=True, context=dict(prior_messages=prior, new_customer_message=text))
            prepared = await handle(payload)
            result = await handle(dict(payload, action='reply_prepared', prepared=prepared))
            rows.append(dict(customer=text, expected=expected, reply=result['reply_text'],
                             sop_id=result['sop_id'], sop_run_id=result['sop_run_id'],
                             projection=result['projection'], analysis=prepared['analysis']))
            OUTPUT.write_text(json.dumps(dict(status='running', rows=rows), ensure_ascii=False, indent=2))
            actual = result['projection'].get('stage')
            print(json.dumps(dict(turn=seq, stage=actual), ensure_ascii=False), file=sys.stderr, flush=True)
            assert result['sop_id'] == (SOP_ID if expected else 'first_consultation'), result['sop_id']
            if expected:
                assert result['previous_sop_run']['run_state']['phase'] == 'completed'
                assert result['previous_sop_run']['projection']['outcome'] in ('complete', 'incomplete')
            else:
                assert result['run_state']['phase'] == 'awaiting'
                assert 'transition' not in result
            assert actual == expected, f'turn {seq}: {actual} != {expected}'
            if expected == 'send_doctor_intro':
                assert result['reply_text'] == DOCTOR_INTRODUCTION_MESSAGE
                assert result['projection']['doctor_intro_text'] == DOCTOR_INTRODUCTION_MESSAGE
                assert result['projection']['doctor_intro_image'] == DOCTOR_INTRODUCTION_IMAGE
                assert DOCTOR_INTRODUCTION not in result['reply_text']
            saved = await handle(dict(action='delivered', binding=binding, saved=result,
                                     sop_id=result['sop_id'], sop_version='1', has_customer_message=True,
                                     delivery_receipt=dict(message_id=f'synthetic-{seq}', synthetic=True)))
            prior += [dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])]
        status = 'passed'
    except Exception as exc:
        OUTPUT.write_text(json.dumps(dict(status='failed', error=str(exc), rows=rows), ensure_ascii=False, indent=2))
        raise
    OUTPUT.write_text(json.dumps(dict(status=status, scope='isolated models and synthetic delivery receipts', rows=rows,
                                      final_projection=saved['projection']), ensure_ascii=False, indent=2))
    return dict(status=status, turns=len(rows), output=str(OUTPUT))

if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        result = asyncio.run(main())
    print(json.dumps(result, ensure_ascii=False))

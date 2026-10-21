"""Synthetic consultation archive replay with native models and no business API."""
import argparse
import asyncio
import copy
import json
from pathlib import Path

from reception_agent import handle
from test_consultation_archive import BRANCHES, ConsultationArchiveTests

DETAILS = '35岁 女 骨折 无过敏'
PHONE = '13900001234'


async def check(seeds, output):
    document = dict(status='running', business_writes=False, receipts='synthetic', cases=[])

    def save():
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n')

    async def turn(saved, context, seq, name, expected):
        binding = {**saved['binding'], 'request_id': 'archive-model-' + name, 'through_seq': seq}
        command = dict(action='prepare', binding=binding, sop_id=saved['sop_id'], sop_version='1',
                       saved=copy.deepcopy(saved), has_customer_message=True, context=context)
        prepared = await handle(command)
        result = await handle({**command, 'action': 'reply_prepared', 'prepared': prepared})
        projection = result['projection']
        row = dict(case=name, sop_id=result['sop_id'], stage=projection['stage'],
                   expected=expected, reply=result['reply_text'],
                   archive_missing=projection.get('archive_missing'),
                   archive_completion_status=projection.get('archive_completion_status'),
                   analysis=prepared.get('analysis'), metadata_errors=prepared.get('metadata', {}).get('errors'),
                   prepared_command=command, prepared=prepared, result=result)
        document['cases'].append(row)
        save()
        assert projection['stage'] == expected, f'{name}: {projection["stage"]} != {expected}'
        assert prepared.get('analysis_result', {}).get('projection_status') == 'projected', name
        assert isinstance(result.get('reply_text'), str) and result['reply_text'].strip(), name
        assert projection['response_text'] in result['reply_text'], f'{name}: missing configured reply'
        if expected == 'collect_archive':
            assert projection['archive_missing'] == ['archive_phone'], name
            assert '手机号' in result['reply_text'], name
            assert all(label not in result['reply_text'] for label in ('年龄', '性别', '症状', '过敏史')), name
        else:
            assert projection['archive_completion_status'] == 'details_received', name
            facts = projection['sales_facts']
            assert all(facts[field]['status'] == 'answered' for field in
                       ('archive_age', 'archive_gender', 'archive_phone', 'archive_symptoms', 'archive_allergies')), name
            assert facts['archive_allergies']['value'] == '无过敏', name
        row['status'] = 'passed'
        save()
        print(f'PASS {name}: {expected}', flush=True)
        return result

    try:
        seed = seeds['internet_hospital_referral']
        context = dict(prior_messages=[dict(role='assistant', seq=100, content=seed['projection']['response_text'])],
                       new_customer_message=DETAILS)
        partial = await turn(seed, context, 101, 'partial-only-phone-missing', 'collect_archive')
        receipt = dict(message_id='synthetic-archive-partial', seq=102, synthetic=True)
        saved = await handle(dict(action='delivered', binding=partial['binding'], sop_id=partial['sop_id'],
                                 sop_version='1', saved=partial, delivery_receipt=receipt,
                                 delivery_text=partial['reply_text']))
        context = dict(prior_messages=[dict(role='user', seq=101, content=DETAILS),
                                       dict(role='assistant', seq=102, content=partial['reply_text'])],
                       new_customer_message=PHONE)
        await turn(saved, context, 103, 'phone-completes-archive', 'send_booking')

        for sop_id in BRANCHES:
            expected = 'archive_ack' if sop_id == 'consultation_negative_feedback' else 'send_booking'
            seed = seeds[sop_id]
            prior = [dict(role='assistant', seq=100, content=seed['projection']['response_text']),
                     dict(role='user', seq=101, message_id='synthetic-archive-details', content=DETAILS)]
            pending = dict(seq=101, message_id='synthetic-archive-details', role='customer', content=DETAILS)
            context = dict(prior_messages=prior, new_customer_message=PHONE,
                           interrupted_customer_messages=[pending],
                           unanswered_customer_messages=[pending, dict(seq=102, role='customer', content=PHONE)])
            result = await turn(seed, context, 102, 'interrupted-' + sop_id, expected)
            updates = result['analysis']['updates']
            assert all(u['source'] == 'prior:1' for u in updates if u['field'] in
                       ('archive_age', 'archive_gender', 'archive_symptoms', 'archive_allergies')), sop_id
        document['status'] = 'passed'
    except Exception as exc:
        document['status'] = 'failed'
        document['error'] = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        save()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('outputs/consultation-archive-model-check.json'))
    args = parser.parse_args()
    seeds = {sop_id: ConsultationArchiveTests().archive(sop_id) for sop_id in BRANCHES}
    asyncio.run(check(seeds, args.output))

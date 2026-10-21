"""Real-model follow-up after synthetic delivery; no customer business APIs."""
import asyncio
import argparse
import copy
import hashlib
import json
from pathlib import Path
import time

from reception_agent import handle, native_runner
from sop_routing import MODEL_ROUTING_PROMPT, MODEL_ROUTING_VERSION
from test_repurchase_sop import Runner, u


ROOT = Path('outputs/sop-progression-fix-20261019')
OUT = ROOT / 'followup-model-replay.json'
FIXTURES = ROOT / 'followup-model-fixtures.json'
ORIGIN = ROOT / 'model-replay.json'


async def main(resume=False):
    ROOT.mkdir(parents=True, exist_ok=True)
    for path in (OUT, FIXTURES):
        if path.exists() and not resume:
            path.rename(path.with_name(f'{path.stem}-{time.time_ns()}{path.suffix}'))
    origin = json.loads(ORIGIN.read_text())
    source_row = next(row for row in origin['rows'] if row['case'] == 'legacy_478_soft_negative')
    document = dict(status='running', evidence_kind='real model analysis/reply follow-up',
                    customer_api_calls=False, business_writes=False, receipts='synthetic',
                    routing_version=MODEL_ROUTING_VERSION, origin=str(ORIGIN),
                    origin_sha256=hashlib.sha256(ORIGIN.read_bytes()).hexdigest(), rows=[])
    fixtures = dict(rows=[])
    if resume and OUT.exists() and FIXTURES.exists():
        document = json.loads(OUT.read_text())
        fixtures = json.loads(FIXTURES.read_text())
        document['status'] = 'running'

    def save():
        OUT.write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n')
        FIXTURES.write_text(json.dumps(fixtures, ensure_ascii=False, indent=2) + '\n')

    async def recorded(command, runner=None):
        result = await handle(command, runner) if runner else await handle(command)
        fixtures['rows'].append(dict(command=copy.deepcopy(command), result=copy.deepcopy(result)))
        return result

    for index, name in enumerate(('introduction_to_package', 'active_medication_refusal_to_doctor'), 1):
        existing = next((row for row in document['rows'] if row['case'] == name), None)
        if existing and existing['status'] == 'passed':
            continue
        if existing:
            document.setdefault('previous_attempts', []).append(existing)
            document['rows'].remove(existing)
        row = dict(case=name, status='running', model_calls=[])
        document['rows'].append(row)
        save()
        try:
            if index == 1:
                seed = copy.deepcopy(source_row['reply_prepared']['result'])
                source_context = source_row['reply_prepared']['command']['context']
                history = copy.deepcopy(source_context['prior_messages']) + [
                    dict(role='user', content=source_context['new_customer_message']),
                    dict(role='assistant', content=seed['reply_text'])]
                text = '了解了'
                row['source_kind'] = 'previous real-model product introduction, synthetic scope'
                row['source'] = copy.deepcopy(seed)
            else:
                updates = [u('used_before', '没用过恒古', 'declined'),
                           u('other_medication', '正在用其他药'), u('medication_name', '药品甲'),
                           u('medication_orthopedic', '药物用途不方便说', 'refused')]
                seed_text = '，'.join(update['value'] for update in updates)
                seed_command = dict(action='reply', sop_id='first_consultation', sop_version='1',
                                    saved=None, has_customer_message=True,
                                    binding=dict(scope='isolated-sop-progression-followup',
                                                 conversation_id=name, request_id='medication-assessment-seed',
                                                 through_seq=1),
                                    context=dict(prior_messages=[], new_customer_message=seed_text))
                seed = await recorded(seed_command, Runner(updates))
                assert seed['projection']['stage'] == 'assess_medication', seed['projection']
                history = [dict(role='user', content=seed_text),
                           dict(role='assistant', content=seed['reply_text'])]
                text = '药物用途我不方便说了，你看怎么帮我'
                row.update(source_kind='synthetic native medication assessment with refused purpose',
                           seed_command=copy.deepcopy(seed_command), source=copy.deepcopy(seed))
            delivery = dict(action='delivered', sop_id=seed['sop_id'], sop_version='1',
                            saved=seed, binding=copy.deepcopy(seed['binding']),
                            delivery_receipt=dict(message_id=f'synthetic-followup-source-{index}',
                                                  seq=seed['binding']['through_seq'] + 1, synthetic=True))
            saved = await recorded(delivery)
            row['delivery'] = dict(command=copy.deepcopy(delivery), result=copy.deepcopy(saved))
            binding = dict(scope=seed['binding']['scope'], conversation_id=seed['binding']['conversation_id'],
                           request_id=f'progression-followup-{index}-model',
                           through_seq=seed['binding']['through_seq'] + 2)
            command = dict(action='prepare', sop_id=saved['sop_id'], sop_version='1',
                           saved=saved, binding=binding, has_customer_message=True,
                           context=dict(prior_messages=history, new_customer_message=text))

            async def model(stage, prompt, data, state):
                assert stage != 'analysis' or MODEL_ROUTING_PROMPT in prompt
                call = dict(stage=stage, model='deepseek-flash' if stage == 'analysis' else 'deepseek-v4-pro',
                            prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                            has_model_routing_prompt=MODEL_ROUTING_PROMPT in prompt)
                row['model_calls'].append(call)
                save()
                result, next_state = await native_runner(stage, prompt, data, state)
                call['raw_structured_output'] = copy.deepcopy(result)
                save()
                return result, next_state

            started = time.monotonic()
            prepared = await recorded(command, model)
            row['prepare'] = dict(command=copy.deepcopy(command), result=copy.deepcopy(prepared))
            save()
            reply_command = dict(command, action='reply_prepared', prepared=prepared)
            result = await recorded(reply_command, model)
            row.update(reply_prepared=dict(command=copy.deepcopy(reply_command), result=copy.deepcopy(result)),
                       customer=text, sop_id=result['sop_id'], stage=result['projection']['stage'],
                       routing_decision=copy.deepcopy(result['analysis'].get('routing_decision')),
                       analysis=copy.deepcopy(result['analysis']), customer_visible_reply=result['reply_text'],
                       asked_target=result['asked_target'], elapsed_seconds=round(time.monotonic() - started, 2))
            assert prepared['prepared_binding'] == binding, 'Prepared binding changed'
            if index == 1:
                assert result['sop_id'] == 'first_consultation_purchase', row['sop_id']
                assert row['stage'] == 'quote_package', row['stage']
                assert all(token in result['reply_text'] for token in ('12瓶', '852元')), result['reply_text']
            else:
                assert row['routing_decision']['target_sop_id'] == 'internet_hospital_referral', row['routing_decision']
                assert row['sop_id'] == 'internet_hospital_referral', row['sop_id']
                assert row['stage'] == 'offer_referral', row['stage']
                assert row['asked_target'] == 'consultation_intent', row['asked_target']
                assert '医生' in result['reply_text'] and '可以吗' in result['reply_text'], result['reply_text']
                assert '不冲突' not in result['reply_text'], result['reply_text']
                assert '有需要随时' not in result['reply_text'], result['reply_text']
            row['status'] = 'passed'
        except Exception as exc:
            row.update(status='failed', error_type=type(exc).__name__, error=str(exc))
        save()
        print(json.dumps({key: row.get(key) for key in (
            'case', 'status', 'sop_id', 'stage', 'routing_decision', 'elapsed_seconds', 'error')},
            ensure_ascii=False), flush=True)
    document['status'] = 'passed' if all(row['status'] == 'passed' for row in document['rows']) else 'failed'
    save()
    print(f"{document['status'].upper()}: {OUT}; {FIXTURES}", flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--resume', action='store_true', help='Reuse passed cases and retry unfinished setup')
    asyncio.run(main(parser.parse_args().resume))

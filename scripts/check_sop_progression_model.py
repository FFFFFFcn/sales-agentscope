"""Isolated final-turn model routing replay; synthetic state and receipts only."""
import asyncio
import argparse
import copy
import hashlib
import json
from pathlib import Path
import time

from reception_agent import handle, native_runner, Analysis
from sop_routing import MODEL_ROUTING_PROMPT, MODEL_ROUTING_VERSION
from test_repurchase_sop import Runner, u


OUT_DIR = Path('outputs/sop-progression-fix-20261019')
OUT = OUT_DIR / 'model-replay.json'
FIXTURES = OUT_DIR / 'native-model-fixtures.json'


def clone(value):
    return copy.deepcopy(value)


async def main(resume=False):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for path in (OUT, FIXTURES):
        if path.exists() and not resume:
            path.rename(path.with_name(f'{path.stem}-{time.time_ns()}{path.suffix}'))
    document = dict(status='running', scope='isolated-sop-progression-model',
                    evidence_kind='synthetic native seed; real model analysis and reply on final turn',
                    customer_api_calls=False, business_writes=False, receipts='synthetic seed only',
                    routing_version=MODEL_ROUTING_VERSION,
                    analysis_status_schema=Analysis.model_json_schema()['$defs']['Update']['properties']['status'],
                    seed_note='Optional intake facts are synthetic test setup, not facts from customer 478.',
                    rows=[])
    fixtures = dict(rows=[])
    if resume and OUT.exists() and FIXTURES.exists():
        document = json.loads(OUT.read_text())
        fixtures = json.loads(FIXTURES.read_text())
        document['status'] = 'running'

    def save():
        OUT.write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n')
        FIXTURES.write_text(json.dumps(fixtures, ensure_ascii=False, indent=2) + '\n')

    async def recorded(command, runner=None):
        result = await handle(command, runner) if runner is not None else await handle(command)
        fixtures['rows'].append(dict(command=clone(command), result=clone(result)))
        return result

    cases = [
        dict(name='unused_soft_negative', customer='没有哦', target='product_history',
             question='您之前有没有用过恒古骨伤愈合剂呢？',
             expected_sops=['first_consultation_purchase'], expected_stage='introduce_product'),
        dict(name='history_refused', customer='不想透露这个', target='product_history',
             question='您之前有没有用过恒古骨伤愈合剂呢？',
             expected_sops=['internet_hospital_referral'], expected_stage='offer_referral'),
        dict(name='diagnosis_soft_unknown', customer='不知道哦', target='diagnosis',
             question='您之前有没有被诊断过骨关节炎、腰椎间盘突出、骨折或者类风湿这类问题？',
             expected_sops=['consultation_unknown_diagnosis', 'internet_hospital_referral'],
             expected_stage='offer_referral'),
        dict(name='legacy_478_soft_negative', customer='没有哦', target='product_history', legacy=True,
             question='好的，目前没有用药的话，那再问一下，您之前有没有用过恒古骨伤愈合剂呢？',
             expected_sops=['first_consultation_purchase'], expected_stage='introduce_product'),
    ]
    for index, case in enumerate(cases, 1):
        if resume and any(row['case'] == case['name'] for row in document['rows']):
            continue
        row = dict(case=case['name'], customer=case['customer'], status='running',
                   expected_sops=case['expected_sops'], expected_stage=case['expected_stage'], model_calls=[])
        document['rows'].append(row)
        save()
        try:
            values = dict(location='腿痛', duration='一个星期', symptoms='酸痛',
                          medication='没有用药', aggravation='受凉不会加重', morning_stiffness='没有晨僵',
                          old_injury='没有旧伤', mobility='活动不受影响')
            if case['target'] == 'product_history':
                values['diagnosis'] = '没有相关病史'
            else:
                values['product_history'] = '以前没用过恒古骨伤愈合剂'
            updates = [u(field, value) for field, value in values.items()]
            if case['target'] == 'diagnosis':
                updates.append(u('used_before', values['product_history'], 'declined'))
            seed_text = '，'.join(values.values())
            seed_prior = []
            if case.get('legacy'):
                seed_prior = [
                    dict(role='assistant', content='方便简单说下哪里不舒服、疼痛多久、有没有相关疾病？'),
                    dict(role='user', content='腿痛'),
                    dict(role='assistant', content='方便说下这个腿痛有多久了吗？'),
                    dict(role='user', content='一个星期了'),
                    dict(role='assistant', content='腿痛是酸痛、刺痛，还是会有麻木、发僵的感觉？'),
                    dict(role='user', content='酸痛'),
                    dict(role='assistant', content='您之前有没有被诊断过骨关节炎、腰椎间盘突出、骨折或者类风湿这类问题？'),
                    dict(role='user', content='没有哦'),
                    dict(role='assistant', content='那您现在有没有正在用的药，像止痛贴、膏药或者其他口服药之类的呀？'),
                ]
                updates = [dict(u(field, value, status), source=source)
                           for field, value, status, source in (
                               ('location', '腿痛', 'answered', 'prior:1'),
                               ('duration', '一个星期了', 'answered', 'prior:3'),
                               ('symptoms', '酸痛', 'answered', 'prior:5'),
                               ('diagnosis', '没有哦', 'declined', 'prior:7'),
                               ('medication', '没有用药', 'answered', 'current'))]
                seed_text = '没有用药'
            binding = dict(scope='isolated-sop-progression-model', conversation_id=case['name'],
                           request_id=f'progression-{index}-seed', through_seq=1)
            seed_command = dict(action='reply', binding=binding, sop_id='first_consultation',
                                sop_version='1', saved=None, has_customer_message=True,
                                context=dict(prior_messages=seed_prior, new_customer_message=seed_text))
            seed = await recorded(seed_command, Runner(updates, text=case['question']))
            assert seed['sop_id'] == 'first_consultation', seed['sop_id']
            assert seed['asked_target'] == case['target'], seed['projection']
            if case.get('legacy'):
                assert seed['projection']['slots']['diagnosis']['status'] == 'declined', seed['projection']
                row['legacy_seed_status'] = 'diagnosis=declined; no optional intake facts supplied'
            receipt = dict(message_id=f'synthetic-progression-{index}-seed', seq=2, synthetic=True)
            delivery = dict(action='delivered', binding=clone(binding), sop_id=seed['sop_id'],
                            sop_version='1', saved=seed, delivery_receipt=receipt)
            saved = await recorded(delivery)
            row['seed'] = dict(command=clone(seed_command), result=clone(seed),
                               delivery_command=clone(delivery), delivered=clone(saved))
            history = seed_prior + [dict(role='user', content=seed_text),
                       dict(role='assistant', content=case['question'])]
            command = dict(action='prepare', binding=dict(scope=binding['scope'],
                           conversation_id=binding['conversation_id'], request_id=f'progression-{index}-model',
                           through_seq=3), saved=clone(saved), sop_id=saved['sop_id'], sop_version='1',
                           has_customer_message=True,
                           context=dict(prior_messages=history, new_customer_message=case['customer']))

            async def model(stage, prompt, data, state):
                if stage == 'analysis':
                    assert MODEL_ROUTING_PROMPT in prompt, 'Model routing prompt missing'
                entry = dict(stage=stage, prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                             model='deepseek-flash' if stage == 'analysis' else 'deepseek-v4-pro',
                             has_model_routing_prompt=MODEL_ROUTING_PROMPT in prompt)
                row['model_calls'].append(entry)
                save()
                result, next_state = await native_runner(stage, prompt, data, state)
                entry['raw_structured_output'] = clone(result)
                save()
                return result, next_state

            started = time.monotonic()
            prepared = await recorded(command, model)
            row['prepare'] = dict(command=clone(command), result=clone(prepared))
            save()
            reply_command = dict(command, action='reply_prepared', prepared=clone(prepared))
            result = await recorded(reply_command, model)
            row.update(reply_prepared=dict(command=clone(reply_command), result=clone(result)),
                       sop_id=result['sop_id'], stage=result['projection']['stage'],
                       routing_decision=clone(result['analysis'].get('routing_decision')),
                       analysis=clone(result['analysis']), slots=clone(result['projection'].get('slots')),
                       customer_visible_reply=result['reply_text'], asked_target=result['asked_target'],
                       elapsed_seconds=round(time.monotonic() - started, 2))
            assert row['routing_decision'], 'Real analysis did not submit a routing decision'
            assert result['sop_id'] in case['expected_sops'], row['sop_id']
            assert row['stage'] == case['expected_stage'], row['stage']
            assert prepared['prepared_binding'] == command['binding'], 'Prepared binding changed'
            if case['target'] == 'product_history':
                expected_status = 'refused' if case['name'] == 'history_refused' else 'answered'
                assert row['slots']['product_history']['status'] == expected_status, row['slots']
            else:
                assert row['slots']['diagnosis']['status'] == 'unknown', row['slots']
            if result['sop_id'] != 'first_consultation_purchase':
                assert result['asked_target'] == 'consultation_intent', row['asked_target']
                assert '医生' in result['reply_text'], result['reply_text']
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
    parser.add_argument('--resume', action='store_true', help='Keep recorded cases and run only new cases')
    asyncio.run(main(parser.parse_args().resume))

"""Real model + SOPEngine refund replay in isolated conversations; no business I/O."""
import asyncio
import contextlib
import copy
import datetime
import json
from pathlib import Path
import sys
import time
import uuid

from reception_agent import api_key, handle, native_runner
from refund_sop import QUESTIONS, SOP_ID, SCRIPTS


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'outputs/refund-sop-implementation-20261018/model-replay.json'
MAX_CONCURRENCY = 3


def turn(customer, stage, *, calm=False, correction=False):
    expected = SCRIPTS[stage] if stage in SCRIPTS else QUESTIONS[stage.removeprefix('clarify_')]
    return dict(customer=customer, expected_stage=stage,
                expected_reply=(SCRIPTS['calm'] + '\n\n' if calm else '') + expected,
                expected_calm=calm, correction=correction)


CASES = [
    ('scene_1_v1', [turn('我想退款。处方还没有开，药品也还没有发货，套餐不合适，我愿意再考虑一下。', 'scene_1_v1')]),
    ('scene_1_v2', [turn('处方还没开，药品还没发货。我坚决要退款，不再考虑了。', 'scene_1_v2')]),
    ('scene_2_v1', [turn('医生已经给我开好了处方，药品还没发货。我想退款，担心不对症，愿意听你讲清楚。', 'scene_2_v1')]),
    ('scene_2_v2', [turn('处方已经开好，药品还没发货，我坚决要退款，别再劝我。', 'scene_2_v2')]),
    ('scene_3_v1', [turn('药品已经收到，包装还没有拆封。我想退款，担心不适合自己，愿意听你说明。', 'scene_3_v1')]),
    ('scene_3_v2', [turn('药已经签收，包装还没拆封，我要退款。我非常生气，对你们的服务强烈不满！', 'scene_3_v2', calm=True)]),
    ('scene_4_no_effect', [turn('这款药我已经拆封并吃了三天，服用后没效果，原来的疼痛没有改善，没有出现新的不舒服，我想退款。', 'scene_4_no_effect')]),
    ('scene_4_discomfort', [turn('药已经拆封，我吃了三天，吃完有一点胃不舒服，因此要退款。', 'scene_4_discomfort')]),
    ('scene_4_price', [turn('药已经签收拆封，我也吃了两天，发现别处更便宜，觉得买贵了，我想退款。', 'scene_4_price')]),
    ('scene_4_regret', [turn('药已拆封，我已经服用了两天，没有任何服用不适，就是单纯后悔不想继续吃，想退款。', 'scene_4_regret')]),
    ('scene_5', [turn('我是青光眼患者，之前不知道不能服用就下单了，药品还未出库，我想退款。', 'scene_5')]),
    ('scene_6_v1', [turn('我想退款，因为收到的药品漏发了两瓶。我愿意先了解处理方式。', 'scene_6_v1')]),
    ('scene_6_v2', [turn('收到的药有两瓶破损，其他药瓶完整，我坚决要退款，不要补发。', 'scene_6_v2')]),
    ('calm_preserves_scene_1_v1', [turn('我现在非常生气！处方还没开，药还没发货，我想退款，暂时还愿意再考虑一下。', 'scene_1_v1', calm=True)]),
    ('multi_turn_without_receipts', [
        turn('我要退款。', 'clarify_refund_received'),
        turn('药还没有发货，处方也还没有开。', 'scene_1_v1'),
        turn('我不接受挽留，坚决退款，直接给我退。', 'scene_1_v2'),
    ]),
    ('customer_corrects_prescription', [
        turn('我想退款，处方没有开，药还没发货。', 'scene_1_v1'),
        turn('刚才说错了，医生实际已经开好了处方，药仍然没发货，我想退款，先听你解释。', 'scene_2_v1', correction=True),
    ]),
]


async def main():
    api_key()  # Native runtime reads the existing project credential; never serialize it.
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.rename(OUT.with_name(f'model-replay-{time.time_ns()}.json'))
    started = time.perf_counter()
    run_id = uuid.uuid4().hex[:12]
    rows = []
    case_results = {}
    semaphore = asyncio.Semaphore(MAX_CONCURRENCY)

    def summary(status):
        scripts = sorted({row['expected_stage'] for row in rows
                          if row['status'] == 'passed' and row['expected_stage'] in SCRIPTS})
        expected_scripts = sorted(set(SCRIPTS) - {'calm'})
        return dict(status=status, elapsed_seconds=round(time.perf_counter() - started, 3),
                    cases=len(CASES), cases_finished=len(case_results),
                    cases_passed=sum(value == 'passed' for value in case_results.values()),
                    turns_planned=sum(len(turns) for _, turns in CASES),
                    turns_passed=sum(row['status'] == 'passed' for row in rows),
                    turns_failed=sum(row['status'] == 'failed' for row in rows),
                    turns_skipped=sum(row['status'] == 'skipped' for row in rows),
                    scripts_expected=expected_scripts, scripts_passed=scripts,
                    all_thirteen_scripts_verified=scripts == expected_scripts,
                    calm_prefix_verified=any(row['status'] == 'passed' and row['expected_calm'] for row in rows),
                    no_receipt_multi_turn_verified=case_results.get('multi_turn_without_receipts') == 'passed',
                    current_prescription_correction_verified=case_results.get('customer_corrects_prescription') == 'passed')

    def save(status='running'):
        OUT.write_text(json.dumps(dict(
            status=status, run_id=run_id, created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            scope='isolated synthetic conversations; real DeepSeek analysis and reply models; real SOPEngine',
            models=dict(analysis='deepseek-flash', reply='deepseek-v4-pro'),
            max_concurrent_cases=MAX_CONCURRENCY, business_api_calls=False, customer_store_writes=False,
            business_operation_receipts=False, transport_delivery_receipts=False,
            summary=summary(status), cases=case_results, rows=rows,
        ), ensure_ascii=False, indent=2) + '\n')

    async def dialogue(name, turns):
        async with semaphore:
            saved, prior = None, []
            for index, spec in enumerate(turns, 1):
                binding = dict(scope='isolated-refund-model', conversation_id=f'{run_id}-{name}',
                               request_id=f'{run_id}-{name}-{index}', through_seq=index)
                command = dict(action='prepare', sop_id=saved['sop_id'] if saved else 'first_consultation',
                               sop_version='1', saved=copy.deepcopy(saved), binding=binding,
                               has_customer_message=True,
                               context=dict(prior_messages=copy.deepcopy(prior), new_customer_message=spec['customer']))
                row = dict(case=name, turn=index, binding=binding, customer=spec['customer'],
                           expected_stage=spec['expected_stage'], expected_reply=spec['expected_reply'],
                           expected_calm=spec['expected_calm'], status='running', phase='prepare',
                           analysis=None, analysis_raw=None, reply=None, stage=None, elapsed_seconds=0,
                           model_calls=[])
                rows.append(row)
                save()
                turn_started = time.perf_counter()

                async def observed_native(stage, prompt, data, state):
                    call_started = time.perf_counter()
                    call = dict(stage=stage, model='deepseek-flash' if stage == 'analysis' else 'deepseek-v4-pro',
                                status='running', elapsed_seconds=0)
                    row['model_calls'].append(call)
                    try:
                        raw, next_state = await native_runner(stage, prompt, data, state)
                        if stage == 'analysis':
                            row['analysis_raw'] = copy.deepcopy(raw)
                        else:
                            row['reply_raw'] = copy.deepcopy(raw)
                        call['status'] = 'passed'
                        return raw, next_state
                    except Exception as exc:
                        call.update(status='failed', error_type=type(exc).__name__, error=str(exc))
                        raise
                    finally:
                        call['elapsed_seconds'] = round(time.perf_counter() - call_started, 3)
                        row['elapsed_seconds'] = round(time.perf_counter() - turn_started, 3)
                        save()

                try:
                    prepared = await asyncio.wait_for(handle(command, observed_native), timeout=180)
                    row.update(analysis=copy.deepcopy(prepared['analysis']),
                               stage=prepared['projection'].get('stage'),
                               prepared_projection=copy.deepcopy(prepared['projection']),
                               sop_id=prepared['sop_id'], sop_run_id=prepared['sop_run_id'], phase='reply_prepared')
                    save()
                    result = await asyncio.wait_for(handle(dict(command, action='reply_prepared', prepared=prepared),
                                                           observed_native), timeout=180)
                    projection = result['projection']
                    row.update(analysis=copy.deepcopy(result['analysis']), reply=result['reply_text'],
                               stage=projection.get('stage'), projection=copy.deepcopy(projection),
                               sop_id=result['sop_id'], sop_run_id=result['sop_run_id'],
                               asked_target=result.get('asked_target'), phase='assertions')
                    assert result['sop_id'] == SOP_ID, 'Expected refund SOP entry'
                    assert projection['stage'] == spec['expected_stage'], 'Unexpected refund branch'
                    assert result['reply_text'] == spec['expected_reply'], 'Actual reply differs from complete approved text'
                    assert projection['response_text'] == spec['expected_reply'], 'Projection differs from approved text'
                    assert projection['fact_basis'] == 'customer_messages', 'Customer messages must determine facts'
                    assert projection['completion_basis'] == 'conversation_only', 'Business receipt must not gate completion'
                    assert not projection['deliveries'], 'This replay must progress without transport receipts'
                    if spec['expected_stage'] in SCRIPTS:
                        assert spec['expected_stage'] in projection['completed_nodes'], 'Output did not complete the node'
                    if spec['expected_calm']:
                        assert 'calm' in projection['completed_nodes'], 'Calm prefix output was not recorded'
                    else:
                        assert not result['reply_text'].startswith(SCRIPTS['calm']), 'Unexpected calm prefix'
                    if saved is not None:
                        assert result['sop_run_id'] == saved['sop_run_id'], 'Refund continuation replaced its run identity'
                        assert result['previous_sop_run'] == saved['previous_sop_run'], 'Refund continuation changed its source archive'
                    if spec['correction']:
                        fact = projection['sales_facts']['refund_prescription']
                        assert fact['status'] == 'answered', 'Current prescribed correction was not applied'
                        assert fact['source'] == 'current' and fact['request_id'] == binding['request_id'], 'Correction must cite this customer turn'
                        assert fact['evidence'] in spec['customer'] and fact['value'] in fact['evidence'], 'Correction evidence must retain customer text'
                        assert any(old['status'] == 'declined' for old in fact.get('history', [])), 'Earlier not-prescribed evidence was not preserved'
                    saved = result
                    prior.extend([dict(role='user', content=spec['customer']),
                                  dict(role='assistant', content=result['reply_text'])])
                    row.update(status='passed', phase='complete')
                except Exception as exc:
                    row.update(status='failed', failure_phase=row['phase'], error_type=type(exc).__name__, error=str(exc))
                    for attr in ('validation_code', 'failure_field', 'update_index'):
                        if hasattr(exc, attr):
                            row[attr] = getattr(exc, attr)
                    case_results[name] = 'failed'
                finally:
                    row['elapsed_seconds'] = round(time.perf_counter() - turn_started, 3)
                    save()
                    print(f"{name} turn {index}: {row['status']} stage={row['stage']} {row['elapsed_seconds']} s", file=sys.stderr, flush=True)
                if row['status'] == 'failed':
                    for skipped_index, skipped in enumerate(turns[index:], index + 1):
                        rows.append(dict(case=name, turn=skipped_index, customer=skipped['customer'],
                                         expected_stage=skipped['expected_stage'], expected_reply=skipped['expected_reply'],
                                         expected_calm=skipped['expected_calm'], status='skipped',
                                         reason='Prior turn failed; dependent continuation was not executed'))
                    save()
                    return
            case_results[name] = 'passed'
            save()

    save()
    await asyncio.gather(*(dialogue(name, turns) for name, turns in CASES))
    status = 'passed' if all(value == 'passed' for value in case_results.values()) and len(case_results) == len(CASES) else 'failed'
    save(status)
    return dict(**summary(status), output=str(OUT))


if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        result = asyncio.run(main())
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result['status'] == 'passed' else 1)

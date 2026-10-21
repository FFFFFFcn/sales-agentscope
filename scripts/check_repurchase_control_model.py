"""Read-only isolated replay of saved reception input. Never sync/send or alter a job."""
import argparse
import asyncio
import contextlib
import copy
import hashlib
import json
from pathlib import Path
import sys
import uuid
from reception_agent import handle, native_runner
from repurchase_sop import ENTRY


async def run(request):
    store = Path('.agentscope/web-store.json')
    before = hashlib.sha256(store.read_bytes()).hexdigest()
    state = json.loads(store.read_text())
    job = next(c['jobs'][request] for c in state['business_customers'].values() if request in c.get('jobs', {}))
    source_job_hash = hashlib.sha256(json.dumps(job, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    payload = copy.deepcopy(job['reception_prepare_input'])
    original_binding = copy.deepcopy(payload['binding'])
    payload['binding']['request_id'] = 'isolated-control-fix-' + uuid.uuid4().hex
    records = []
    async def record(stage, prompt, data, saved):
        raw, agent = await native_runner(stage, prompt, data, saved)
        records.append(dict(stage=stage, control_policy=data.get('control_policy'), output=raw))
        return raw, agent
    prepared = await handle(payload, record)
    if prepared['analysis']['control'] != 'continue' or prepared['analysis']['control_evidence'] is not None:
        raise AssertionError('Usage-course answer must be continue/null')
    if prepared['projection']['stage'] != 'offer_package':
        raise AssertionError('Usage-course answer did not advance to package offer')
    if prepared['sop_run_id'] != payload['saved']['sop_run_id']:
        raise AssertionError('Unexpected new repurchase run')
    final = await handle(dict(payload, action='reply_prepared', prepared=prepared,
                              context=dict(payload['context'], business_facts={}, analyses={})), record)
    if ENTRY in final['reply_text']:
        raise AssertionError('Offer must not skip to purchase entry')
    current = json.loads(store.read_text())
    original_job = next(c['jobs'][request] for c in current['business_customers'].values() if request in c.get('jobs', {}))
    after_job_hash = hashlib.sha256(json.dumps(original_job, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if after_job_hash != source_job_hash:
        raise AssertionError('Original failed job changed during isolated replay')
    report = dict(status='passed', scope='isolated native model replay; no customer writes or delivery',
                  source_binding=original_binding, replay_binding=payload['binding'],
                  original_job_unchanged=True,
                  store_hash_before=before, store_hash_after=hashlib.sha256(store.read_bytes()).hexdigest(),
                  analysis=prepared['analysis'], model_stages=records, sop_run_id=final['sop_run_id'],
                  projection=final['projection'], reply=final['reply_text'])
    target = Path('outputs/repurchase-control-fix-model-check.json')
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    target.chmod(0o600)
    return dict(status='passed', stage=final['projection']['stage'],
                control=prepared['analysis']['control'], output=str(target))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', required=True)
    args = parser.parse_args()
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result = asyncio.run(run(args.request))
    except Exception as exc:
        print(json.dumps(dict(status='failed', error_type=type(exc).__name__), ensure_ascii=False))
        raise SystemExit(1)
    print(json.dumps(result, ensure_ascii=False))

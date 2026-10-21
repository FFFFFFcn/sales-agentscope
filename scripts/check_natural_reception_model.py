"""Native model + real SOPEngine, synthetic conversations/receipts, no business writes."""
import asyncio
import contextlib
import copy
import json
from pathlib import Path
import sys

from reception_agent import handle
from test_reception_agent import Runner, update
from test_repurchase_sop import RepurchaseTests

OUT = Path('outputs/natural-reception-20261016/model-check.json')


async def deliver(saved):
    return await handle(dict(action='delivered', saved=saved, binding=saved['binding'],
                             sop_id=saved['sop_id'], sop_version='1',
                             delivery_receipt=dict(message_id=saved['binding']['request_id'], synthetic=True)))


async def main():
    rows = []
    def save(status):
        OUT.write_text(json.dumps(dict(status=status, scope='native model; synthetic receipts; no business writes',
                                       rows=rows), ensure_ascii=False, indent=2))

    async def turn(saved, prior, text, mode, seq):
        binding = dict(scope='isolated-natural-model', conversation_id=saved['binding']['conversation_id'],
                       request_id=f'natural-model-{seq}', through_seq=seq + 100)
        # Retain fixture scope so native state ownership checks remain active.
        binding['scope'] = saved['binding']['scope']
        command = dict(action='prepare', binding=binding, saved=copy.deepcopy(saved),
                       sop_id=saved['sop_id'], sop_version='1', has_customer_message=True,
                       context=dict(prior_messages=copy.deepcopy(prior), new_customer_message=text))
        prepared = await handle(command)
        result = await handle(dict(command, action='reply_prepared', prepared=prepared))
        row = dict(customer=text, reply=result['reply_text'], analysis=result['analysis'],
                   conversation_state=result.get('conversation_state'), projection=result['projection'],
                   sop_id=result['sop_id'], sop_run_id=result['sop_run_id'])
        rows.append(row)
        save('running')
        assert result['conversation_state']['mode'] == mode, (text, result['analysis'])
        if mode == 'natural':
            assert result['sop_run_id'] == saved['sop_run_id']
            for key in ('asked', 'optional_asked_count', 'stage', 'outcome'):
                assert result['projection'].get(key) == saved['projection'].get(key), key
            assert result['asked_target'] is None
            assert result['projection']['question_target'] is None
            assert not any(token in result['reply_text'] for token in
                           ('疼多久', '疼痛多久', '疼了多久', '不舒服多久', '几个疗程', '套餐', '#小程序'))
        delivered = await deliver(result)
        if mode == 'natural':
            assert delivered['run_state'] == result['run_state']
        prior.extend([dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])])
        print(f'turn {seq}: {mode}', file=sys.stderr, flush=True)
        return delivered

    seed = dict(action='reply', binding=dict(scope='isolated-natural-model', conversation_id='intake',
                request_id='intake-seed', through_seq=1), saved=None, sop_id='first_consultation', sop_version='1',
                has_customer_message=True, context=dict(prior_messages=[], new_customer_message='膝盖酸痛'))
    saved = await handle(seed, Runner([update('location', '膝盖')]))
    saved['reply_text'] = '疼多久了？'
    saved = await deliver(saved)
    prior = [dict(role='user', content='膝盖酸痛'), dict(role='assistant', content='疼多久了？')]
    for seq, text in enumerate(('最近工作太忙，都顾不上自己', '回家还得照顾孩子，真没自己的时间',
                                '周末想放松一下，你觉得看电影怎么样', '好，那我先看看有什么电影'), 1):
        saved = await turn(saved, prior, text, 'natural', seq)
        assert saved['conversation_state']['held_question'] == 'duration'
        assert saved['projection']['slots']['duration']['status'] == 'missing'
    saved = await turn(saved, prior, '接着说刚才的情况吧，你问我疼多久来着', 'sop', 5)
    assert saved['asked_target'] == 'duration'
    saved = await turn(saved, prior, '差不多半年了', 'sop', 6)
    assert '半年' in saved['projection']['slots']['duration']['value']

    fixture = RepurchaseTests()
    offered = await asyncio.to_thread(fixture.enter)
    prior = [dict(role='user', content=fixture.payload['context']['new_customer_message']),
             dict(role='assistant', content=offered['reply_text'])]
    saved = await deliver(offered)
    old_package = saved['projection']['package']
    for seq, text in enumerate(('刚刚领导又找我加班，今天真累', '嗯，我先去吃个饭'), 7):
        saved = await turn(saved, prior, text, 'natural', seq)
        assert saved['projection']['package'] == old_package
        assert saved['projection']['sales_facts'].get('package_acceptance') is None
        assert saved['projection']['sales_facts'].get('quote_confirmation') is None
    saved = await turn(saved, prior, '刚才那个12瓶的套餐我觉得可以', 'sop', 9)
    assert saved['projection']['stage'] == 'quote_package'
    save('passed')
    return dict(status='passed', turns=len(rows), output=str(OUT))


if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        result = asyncio.run(main())
    print(json.dumps(result, ensure_ascii=False))

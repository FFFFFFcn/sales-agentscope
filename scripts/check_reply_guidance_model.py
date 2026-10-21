"""Isolated dialogue replay: native models, synthetic states and delivery receipts."""
import asyncio
import copy
import hashlib
import json
from pathlib import Path
import sys

from agentscope.state import AgentState
from intake_sop import FIELDS, OPTIONAL
from reception_agent import handle, native_runner
from reply_guidance import has_question
from test_repurchase_sop import u


OUT = Path('outputs/reply-continuation-20261019')


class SeedRunner:
    def __init__(self, updates=(), mode='sop', control='continue'):
        self.updates, self.mode, self.control = list(updates), mode, control

    async def __call__(self, stage, prompt, data, saved):
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            raw = dict(updates=self.updates, control=self.control,
                       control_evidence=data['new_customer_message'] if self.control != 'continue' else None,
                       optional_question=None, turn_mode=self.mode,
                       turn_evidence=data['new_customer_message'])
        else:
            projection = data['projection']
            text = projection.get('response_text') or {
                'medication': '您现在有没有在用药呢？',
                'product_history': '您之前有没有用过恒古骨伤愈合剂呢？',
            }.get(projection.get('question_target'), '已收到。')
            raw = dict(text=text, asked_target=projection.get('question_target'))
        return raw, state.model_dump(mode='json')


def command(case, seq, text, saved=None, prior=()):
    return dict(action='prepare', saved=copy.deepcopy(saved),
                binding=dict(scope='isolated-reply-guidance', conversation_id=case,
                             request_id=f'{case}-{seq}', through_seq=seq),
                sop_id=saved['sop_id'] if saved else 'first_consultation', sop_version='1',
                has_customer_message=True,
                context=dict(prior_messages=copy.deepcopy(list(prior)), new_customer_message=text))


async def seed(cmd, runner):
    result = await handle(dict(cmd, action='reply'), runner)
    receipt = dict(message_id=cmd['binding']['request_id'] + '-synthetic', synthetic=True)
    return await handle(dict(cmd, action='delivered', saved=result, sop_id=result['sop_id'],
                             delivery_receipt=receipt))


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    selected = set(sys.argv[1:])
    document = dict(scope='isolated native models; synthetic states and receipts; no customer business writes',
                    status='running', rows=[],
                    source_sha256={name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest()
                                   for name in ('reception_agent.py', 'reply_guidance.py', 'conversation_policy.py')})

    def write():
        (OUT / 'model-replay.json').write_text(json.dumps(document, ensure_ascii=False, indent=2))

    async def replay(case, cmd, prepare_runner=None, expected_sop=None, expected_stage=None,
                     expect_question=None):
        if selected and case not in selected:
            return None
        row = dict(case=case, customer=cmd['context']['new_customer_message'], status='running')
        document['rows'].append(row)
        write()
        prepared = await handle(cmd, prepare_runner)
        result = await handle(dict(cmd, action='reply_prepared', prepared=prepared))
        row.update(sop_id=result['sop_id'], stage=result['projection'].get('stage'),
                   question_target=result['projection'].get('question_target'),
                   asked_target=result.get('asked_target'), reply=result['reply_text'],
                   transition=result.get('transition'), analysis=prepared['analysis'],
                   prior_projection=prepared.get('previous_sop_run', {}).get('projection'),
                   projection=result['projection'])
        write()
        if expected_sop is not None:
            assert result['sop_id'] == expected_sop, row
        if expected_stage is not None:
            assert result['projection'].get('stage') == expected_stage, row
        if expect_question is not None:
            assert has_question(result['reply_text']) == expect_question, row
        if case.startswith('source-'):
            assert result['transition']['reason'] == 'first_use_introduction', row
            for name in ('recommendation_intent', 'package_choice', 'package_acceptance', 'quote_confirmation'):
                assert name not in result['projection']['sales_facts'], row
            assert result['projection']['accepted_package'] is None, row
            assert not result['projection']['product_introduced'], row
            assert not any(phrase in result['reply_text'] for phrase in
                           ('上下楼梯', '久坐起身', '符合您', '适合您服用')), row
        row['status'] = 'passed'
        write()
        print(json.dumps(dict(case=case, status='passed', sop_id=result['sop_id'],
                              stage=result['projection'].get('stage')), ensure_ascii=False), flush=True)
        return result

    try:
        values = ['腿痛', '一个星期了', '酸痛', '没有', '没有']
        updates = [u(f, value, 'declined' if f == 'diagnosis' else 'answered')
                   for f, value in zip(FIELDS[:-1], values)]
        first = command('source-465', 1, '，'.join(item['value'] for item in updates))
        saved = await seed(first, SeedRunner(updates))
        await replay('source-465', command('source-465', 2, '没有', saved,
                     [dict(role='user', content=first['context']['new_customer_message']),
                      dict(role='assistant', content='您之前有没有用过恒古骨伤愈合剂呢？')]),
                     expected_sop='first_consultation_purchase', expected_stage='introduce_product')

        values = ['腰有点不舒服', '差不多三个月', '主要是酸痛', '医院说是腰椎间盘突出']
        updates = [u(f, value) for f, value in zip(FIELDS[:4], values)]
        updates += [u(f, value) for f, value in zip(OPTIONAL,
                     ['受凉没有加重', '没有晨僵', '以前没有受过伤', '活动没有受影响'])]
        first = command('source-469', 1, '，'.join(item['value'] for item in updates))
        saved = await seed(first, SeedRunner(updates))
        skipped = command('source-469', 2, '那三个疗程能用多少天？', saved)
        saved = await seed(skipped, SeedRunner())
        await replay('source-469', command('source-469', 3, '以前没有用过。', saved,
                     [dict(role='user', content=first['context']['new_customer_message']),
                      dict(role='assistant', content='您之前有没有用过恒古骨伤愈合剂呢？')]),
                     expected_sop='first_consultation_purchase', expected_stage='introduce_product')

        # Unknown use history stays unknown. Explicit price inquiry enters its
        # existing answer path; the follow-up must not select a purchase package.
        values = ['膝盖', '2个多月', '走路痛', '没有确诊', '没有用药', '本品使用经历不清楚']
        updates = [u(f, v, 'unknown' if f == 'product_history' else 'answered') for f, v in zip(FIELDS, values)]
        updates += [u(f, f'{f}没有') for f in OPTIONAL]
        updates += [u('used_before', '本品使用经历不清楚', 'unknown'), u('price_inquiry', '两个疗程多少钱')]
        cmd = command('null-price-answer', 1, '，'.join(item['value'] for item in updates))
        result = await replay('null-price-answer', cmd, SeedRunner(updates),
                             expected_sop='first_consultation_purchase', expected_stage='price_answer')
        if result is not None:
            assert result['asked_target'] is None and result['projection']['accepted_package'] is None
            assert result['projection']['quoted_package'] is None
            assert '852' in result['reply_text']

        cmd = command('null-duration-answer', 1, '一个疗程能用多少天？')
        await replay('null-duration-answer', cmd, SeedRunner([u('package_duration_inquiry', '一个疗程能用多少天？')]))

        cmd = command('natural-topic', 1, '最近工作有点忙，晚上总想着明天的事情。')
        result = await replay('natural-topic', cmd, SeedRunner(mode='natural'))
        if result is not None:
            assert result['asked_target'] is None
            assert not any(token in result['reply_text'] for token in ('套餐', '恒古', '疗程'))

        cmd = command('explicit-stop', 1, '今天先不聊了，再见。')
        await replay('explicit-stop', cmd, SeedRunner(control='stop'), expect_question=False)
        document['status'] = 'passed'
    except Exception as exc:
        document.update(status='failed', error=str(exc))
        raise
    finally:
        write()
        lines = [document['scope'], '']
        for row in document['rows']:
            lines += [row['case'], '客户：' + row['customer'], '回复：' + row.get('reply', '尚未生成'), '']
        (OUT / 'dialogue-review.txt').write_text('\n'.join(lines))


if __name__ == '__main__':
    asyncio.run(main())

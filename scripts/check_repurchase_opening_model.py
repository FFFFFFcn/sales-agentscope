"""Native-model opening replay with synthetic conversations and delivery receipts."""
import asyncio
import copy
import json
from pathlib import Path

from reception_agent import handle, native_runner

OUT = Path('outputs/repurchase-opening-20261019')
WELCOME = ('您好！欢迎老朋友😊我是您的健康顾问。\n'
           '看到您之前选购过咱们筋骨相关产品，想了解下您现在恢复得怎么样？\n'
           '目前还有哪里不舒服吗？有没有继续在用产品？\n'
           '我帮您看看是否需要续用，老客户有专属复购套餐。')


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    commands, rows = [], []
    stages = []

    def save(status):
        (OUT / 'native-commands.json').write_text(json.dumps(commands, ensure_ascii=False, indent=2))
        (OUT / 'native-stages.json').write_text(json.dumps(stages, ensure_ascii=False, indent=2))
        (OUT / 'native-model.json').write_text(json.dumps(dict(
            status=status, scope='isolated synthetic conversations; no customer business writes',
            delivery_receipts='synthetic', rows=rows), ensure_ascii=False, indent=2))

    async def call(command):
        async def recording_runner(stage, prompt, data, saved_state):
            raw, state = await native_runner(stage, prompt, data, saved_state)
            stages.append(dict(binding=copy.deepcopy(command['binding']), stage=stage,
                               input=copy.deepcopy(data), output=copy.deepcopy(raw)))
            save('running')
            return raw, state
        result = await asyncio.wait_for(handle(command, recording_runner), timeout=90)
        commands.append(dict(command=copy.deepcopy(command), result=copy.deepcopy(result)))
        return result

    async def dialogue(name, scenario, turns):
        saved = None
        prior = [dict(role='assistant', content=WELCOME, seq=1)]
        for index, (text, expected_sop, expected_target, expected_stage) in enumerate(turns, 1):
            command = dict(action='prepare', sop_id=saved['sop_id'] if saved else 'repurchase_opening',
                           sop_version='1', entry_scenario=scenario, saved=saved,
                           binding=dict(scope='isolated-repurchase-opening', conversation_id=name,
                                        request_id=f'{name}-{index}', through_seq=index * 2),
                           has_customer_message=True,
                           welcome_receipt=dict(message_id=f'synthetic-{name}-welcome'),
                           context=dict(prior_messages=copy.deepcopy(prior), new_customer_message=text))
            prepared = await call(command)
            result = await call(dict(command, action='reply_prepared', prepared=prepared))
            row = dict(case=name, scenario=scenario, customer=text, reply=result['reply_text'],
                       sop_id=result['sop_id'], sop_run_id=result['sop_run_id'],
                       projection=result['projection'], analysis=prepared['analysis'],
                       transition=result.get('transition'))
            rows.append(row)
            save('running')
            assert result['sop_id'] == expected_sop, row
            if expected_target:
                assert result['asked_target'] == expected_target, row
            if expected_stage:
                assert result['projection'].get('stage') == expected_stage, row
            if result['sop_id'] == 'repurchase_opening':
                assert 'location' not in result['projection']['asked'], row
            if name == 'positive' and index == 1:
                assert 'positive_feedback' not in result['projection']['sales_facts'], row
                assert 'negative_feedback' not in result['projection']['sales_facts'], row
            if name == 'negative' and index == 1:
                assert 'negative_feedback' not in result['projection']['sales_facts'], row
            saved = await call(dict(command, action='delivered', sop_id=result['sop_id'], saved=result,
                                    delivery_receipt=dict(message_id=f'synthetic-{name}-{index}', synthetic=True)))
            prior.extend([dict(role='user', content=text, seq=index * 2),
                          dict(role='assistant', content=result['reply_text'], seq=index * 2 + 1)])
            print(json.dumps(dict(case=name, turn=index, sop=result['sop_id'],
                                  target=result['asked_target'], stage=result['projection'].get('stage')),
                             ensure_ascii=False), flush=True)

    try:
        await dialogue('positive', 'repurchase', [
            ('我服用了你们的产品一段时间了', 'repurchase_opening', 'recovery_status', None),
            ('现在腰部比之前恢复了一些，不过走路时还是有点酸痛。', 'repurchase_opening', 'usage_feedback', None),
            ('之前服用恒古后感觉疼痛有缓解，效果挺好的。', 'repurchase_positive_feedback', 'used_courses', 'collect_courses'),
            ('上次买了一个疗程', 'repurchase_positive_feedback', 'used_duration', 'collect_duration'),
            ('实际服用了12天', 'repurchase_positive_feedback', 'package_acceptance', 'offer_package'),
        ])
        await dialogue('negative', 'outside_cycle', [
            ('现在膝盖还是疼，恢复得不明显。', 'repurchase_opening', 'usage_feedback', None),
            ('以前服用过恒古骨伤愈合剂，但没有任何改善，效果不好。', 'consultation_negative_feedback', None, None),
        ])
    except Exception:
        save('failed')
        raise
    save('passed')
    print(json.dumps(dict(status='passed', turns=len(rows), output=str(OUT / 'native-model.json')), ensure_ascii=False))


if __name__ == '__main__':
    asyncio.run(main())

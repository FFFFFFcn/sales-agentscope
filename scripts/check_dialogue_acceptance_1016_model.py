"""Isolated targeted replays of 1016 customer wording; no customer API writes."""
import argparse
import asyncio
import copy
import json
from pathlib import Path
import time

import test_repurchase_sop as support
from test_repurchase_followup import RepurchaseFollowupTests
from test_dialogue_acceptance_1016 import DialogueAcceptance1016Tests
from reception_agent import handle
from intake_sop import CONTROL_TEXTS
from repurchase_sop import ENTRY
from efficacy_policy import SMALL_COURSE_EFFICACY_REPLY

u = support.u


def cases():
    medication = support.RepurchaseTests()
    seed_417 = medication.call(updates=[u('used_before', '没用过恒古', 'declined'),
                                        u('other_medication', '贴药膏'), u('medication', '贴药膏')])
    followup = RepurchaseFollowupTests()
    seed_424 = followup.enter()
    negative = DialogueAcceptance1016Tests()
    seed_425 = negative.enter_negative()
    repurchase = support.RepurchaseTests()
    seed_423 = repurchase.enter(choice='买2个疗程')
    return [
        ('417-medication', medication.call(seed_417, action='delivered'), [
            ('通络祛痛膏', 'introduce_orthopedic'),
            ('那你有什么推荐吗', 'answer_recommendation_intent'),
            ('适合我用吗', 'answer_suitability_inquiry')]),
        ('424-no-improvement', followup.call(seed_424, action='delivered'), [
            ('我不了解，你给我介绍一下', 'product_intro'),
            ('我就买了一瓶，喝完没效果', 'check_post_use_discomfort'),
            ('没有', 'explain_courses'),
            ('可以', 'quote_package'),
            ('1个疗程有效吗', 'answer_small_course_efficacy'),
            ('好', 'natural'),
            ('那就按2个疗程来，给我链接', 'send_entry')]),
        ('425-after-use-complaint', negative.call(seed_425, action='delivered'), [
            ('我吃完3个小时就开始痛了，而且走路就更加痛，你看怎么解决吧', 'professional_assessment'),
            ('我要退款', 'refund_after_sales'),
            ('我要去315热线投诉你们', 'handoff')]),
        ('423-price-and-effect', repurchase.call(seed_423, action='delivered'), [
            ('这么贵啊', 'price_objection'),
            ('1个疗程有效吗', 'answer_small_course_efficacy')]),
    ]


async def replay(case, semaphore):
    name, saved, turns = case
    result = dict(case=name, status='running', seed_kind='synthetic_native_sop_state', turns=[])
    prior = []
    # Fixtures seed only the known checkpoint. Each new turn uses native
    # analysis/reply models and synthetic delivery confirmation.
    if saved.get('reply_text'):
        prior.append(dict(role='assistant', content=saved['reply_text']))
    for number, (text, expected) in enumerate(turns, 1):
        seq = saved['binding']['through_seq'] + 1
        binding = dict(scope=saved['binding']['scope'], conversation_id=saved['binding']['conversation_id'],
                       request_id=f'isolated-1016-{name}-{number}', through_seq=seq)
        payload = dict(action='prepare', binding=binding, saved=saved, sop_id=saved['sop_id'], sop_version='1',
                       has_customer_message=True, context=dict(prior_messages=prior, new_customer_message=text))
        row = dict(customer=text, expected=expected)
        start = time.monotonic()
        try:
            async with semaphore:
                prepared = await handle(payload)
                row.update(sop_id=prepared['sop_id'], stage=prepared['projection'].get('stage'),
                           analysis=prepared['analysis'])
                answer = await handle(dict(payload, action='reply_prepared', prepared=prepared))
            row.update(sop_id=answer['sop_id'], stage=answer['projection'].get('stage'),
                       mode=answer.get('conversation_state', {}).get('mode'), reply=answer['reply_text'],
                       analysis=answer['analysis'], elapsed_seconds=round(time.monotonic()-start, 2))
            actual = 'natural' if row['mode'] == 'natural' else row['stage']
            if expected == 'refund_after_sales' and answer['sop_id'] == expected:
                actual = expected
            assert actual in expected.split('|'), f'expected {expected}, got {actual}'
            if name == '417-medication' and expected == 'answer_recommendation_intent':
                assert row['reply'].count('恒古骨伤愈合剂') == 1
                assert '刚才介绍的' in row['reply']
                assert '处方中药' not in row['reply'] and '固本修复' not in row['reply']
            if expected == 'professional_assessment':
                assert not any(word in row['reply'] for word in ('推荐', '套餐', '元', '#小程序://'))
                assert answer['asked_target'] is None
                assert answer['analysis']['control'] != 'handoff'
                assert not any(u['field'] in ('refund_request', 'complaint_request') and u['status'] == 'answered'
                               for u in answer['analysis']['updates'])
            if expected == 'explain_courses':
                assert '2个疗程' in row['reply'] and '身体修复' in row['reply']
                assert row['reply'].index('身体修复') < row['reply'].index('推荐')
                assert '用后不适' not in row['reply']
            if expected in ('efficacy_answer', 'answer_small_course_efficacy', 'price_objection'):
                assert answer['projection'].get('question_target') is None and ENTRY not in row['reply']
                assert not any(word in row['reply'] for word in ('先拿1个疗程', '还是选', '一定治好'))
            if expected == 'answer_small_course_efficacy':
                assert row['reply'] == SMALL_COURSE_EFFICACY_REPLY
            if expected == 'handoff':
                assert answer['analysis']['control'] == 'handoff'
                assert answer['projection']['control'] == 'handoff'
                assert answer['asked_target'] is None and ENTRY not in row['reply']
                assert row['reply'] == answer['projection']['response_text'] == CONTROL_TEXTS['handoff']
                assert '（转人工）' not in row['reply'] and '已退款' not in row['reply']
            if expected == 'refund_after_sales':
                assert answer['analysis']['control'] == answer['projection']['control'] == 'continue'
                assert answer['projection']['fact_basis'] == 'customer_messages'
                assert answer['projection']['completion_basis'] == 'conversation_only'
                assert row['reply'] == answer['projection']['response_text']
                assert ENTRY not in row['reply']
            if name in ('417-medication', '425-after-use-complaint') and result['turns']:
                assert row['reply'] != result['turns'][-1]['reply'], 'Repeated reply despite a new customer request'
            if expected == 'send_entry':
                assert ENTRY in row['reply']
            row['status'] = 'passed'
            result['turns'].append(row)
            saved = await handle(dict(payload, action='delivered', sop_id=answer['sop_id'], saved=answer,
                                      delivery_receipt=dict(message_id=f'synthetic-{name}-{number}', seq=seq)))
            prior += [dict(role='user', content=text), dict(role='assistant', content=answer['reply_text'])]
        except Exception as exc:
            row.update(status='failed', error_type=type(exc).__name__, error=str(exc))
            result['turns'].append(row)
            result['status'] = 'failed'
            return result
    result['status'] = 'passed'
    return result


async def main(checkpoints, out):
    semaphore = asyncio.Semaphore(2)
    results = await asyncio.gather(*(replay(case, semaphore) for case in checkpoints))
    report = dict(status='passed' if all(r['status'] == 'passed' for r in results) else 'failed',
                  business_writes=False, seed_states='synthetic', delivery_receipts='synthetic', cases=results)
    out.mkdir(parents=True, exist_ok=True)
    (out/'native-model.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    lines = ['1016 措辞定向回放。使用真实模型，起始状态与送达回执均为隔离合成数据；未写客户业务接口。', '']
    for result in results:
        lines += [result['case']+' '+result['status']]
        for row in result['turns']:
            lines += ['客户：'+row['customer'], '顾问：'+row.get('reply', '[未生成可验证回复]'),
                      '状态：'+row['status']+' '+row.get('stage', '')+' '+row.get('error', ''), '']
    (out/'对话回放.txt').write_text('\n'.join(lines))
    print(json.dumps(dict(status=report['status'], cases=[dict(case=r['case'], status=r['status'],
                      turns=len(r['turns']), error=next((t.get('error') for t in r['turns'] if t['status']=='failed'), None))
                      for r in results]), ensure_ascii=False), flush=True)
    if report['status'] != 'passed':
        raise SystemExit(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--case', action='append', dest='case_names')
    args = parser.parse_args()
    selected = [case for case in cases() if not args.case_names or case[0] in args.case_names]
    if not selected:
        parser.error('No matching isolated replay case')
    asyncio.run(main(selected, args.output))

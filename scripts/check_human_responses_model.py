"""Replay owner scripts with native models and synthetic SOP conversations.

Only the configured model provider is contacted. There are no business API,
customer-store, real-message, order, deployment, or production-delivery calls.
Synthetic intermediate receipts are explicitly marked and retain the actual
generated assistant body for the next turn's independent model observation.
"""

import argparse
import asyncio
import copy
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time

from human_response_templates import render_human_response
from reception_agent import api_key, handle, native_runner
from repurchase_sop import CATALOG, CATALOG_FACTS, ENTRY, GUIDE, USAGE_GUIDE_TEXT
from test_consultation_purchase_sop import ConsultationPurchaseTests
from test_human_response_integration import HumanResponseIntegrationTests


ROOT = Path(__file__).resolve().parents[1]
SCOPE = 'isolated-human-responses-native-model'
FILES = ('reception_agent.py', 'human_response_policy.py', 'human_response_templates.py',
         'package_recommendation_policy.py', 'reply_guidance.py', 'conversation_policy.py',
         'intake_sop.py', 'repurchase_sop.py', 'first_use_sop.py',
         'consultation_purchase_sop.py', 'delivery_observations.py')
FULL_GUIDE = GUIDE['intro'] + '\n\n' + USAGE_GUIDE_TEXT


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def serializable(value):
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, 'model_dump'):
        return value.model_dump(mode='json')
    return value


def current_updates(result):
    return {item['field']: item for item in (result.get('analysis') or {}).get('updates', [])
            if item.get('source', 'current') == 'current'}


def seed(case_id, intro=False):
    if intro:
        fixture = ConsultationPurchaseTests()
        saved = fixture.call(updates=fixture.unused_updates(), action='prepare')
        prior = [dict(role='user', content=fixture.payload['context']['new_customer_message'])]
    else:
        saved = HumanResponseIntegrationTests().seed('repurchase_positive_feedback')
        prior = [dict(role='user', content=(
            '以前用过恒古，之前用后有所改善，这次想再买，上次买过1个疗程，实际用了12天，现在有轻微腰酸。'))]
    saved = copy.deepcopy(saved)
    saved['agent_state'] = {}
    saved['binding'].update(scope=SCOPE, conversation_id=f'human-model-{case_id}',
                            request_id=f'human-model-{case_id}-seed')
    return saved, prior


def cases():
    return [
        dict(case='default-two-and-introduction', intro=True, turns=[
            dict(text='我现在就是轻微腰酸，没有反复，先介绍一下这个产品。', courses=2,
                 scenes=['product_intro'], no_purchase=True, no_recurrence=True),
            dict(text='好', courses=2, scenes=['product_intro_confirmation'], no_purchase=True),
            dict(text='这些成分我了解了，请继续解释它们是怎么通补结合、治标和固本的。', courses=2,
                 scenes=['product_explanation'], no_purchase=True),
            dict(text='好', courses=2, scenes=[], no_purchase=True, short_topic_ack=True),
        ]),
        dict(case='mild-recurrence-three', turns=[
            dict(text='现在腰部只是轻微酸痛，不过总是好一阵又发作，这次想继续买，推荐什么套餐？',
                 courses=3, fact='reported_recurrence', no_purchase=True),
        ]),
        dict(case='reported-old-injury-three', turns=[
            dict(text='医生说这是陈旧骨伤，这次想继续调理，推荐什么套餐？',
                 courses=3, fact='reported_old_injury', no_purchase=True),
        ]),
        dict(case='explicit-one-over-recurrence', turns=[
            dict(text='腰痛会反复，不过我这次先买1个疗程。', courses=1,
                 fact='reported_recurrence', scenes=['two_course_price'], selected=True),
        ]),
        dict(case='general-price-overview', turns=[
            dict(text='这个药品多少钱，有哪些价格档位？', scenes=['price_overview'],
                 overview=True, no_purchase=True),
        ]),
        dict(case='advantages-and-three-course-price', turns=[
            dict(text='这个药比别的药好在哪里？3个疗程多少钱？',
                 scenes=['product_advantages', 'two_course_price'], price_courses=3,
                 preserve_package=True, no_purchase=True),
        ]),
        dict(case='gift-and-complete-usage-guide', turns=[
            dict(text='田七镇痛膏是做什么用的？另外主药具体怎么服用，完整指南也发我。',
                 scenes=['gift_intro'], guide=True, preserve_package=True, no_purchase=True),
        ]),
        dict(case='efficacy-body-and-one-hook', turns=[
            dict(text='这个药有效吗，一个疗程能治好吗？', scenes=['efficacy_answer'],
                 hook=True, preserve_package=True, no_purchase=True),
        ]),
    ]


class Replay:
    def __init__(self, destination, reuse_case=None):
        self.destination = destination
        self.destination.mkdir(parents=True, exist_ok=True)
        self.reuse_case = (json.loads(reuse_case.read_text()) if reuse_case else None)
        self.secret = api_key()
        self.report = dict(
            status='running', started_at=utc_now(), scope=SCOPE,
            evidence='native model calls with synthetic conversations and intermediate receipts only',
            concurrency=2, analysis_model='deepseek-flash', reply_model='deepseek-v4-pro',
            credential_available=bool(self.secret),
            source_sha256={name: hashlib.sha256((ROOT / 'scripts' / name).read_bytes()).hexdigest()
                           for name in FILES}, cases=[])
        self.save_report()

    def clean(self, value):
        encoded = json.dumps(value, ensure_ascii=False, indent=2, default=serializable)
        return encoded.replace(self.secret, '[redacted]') if self.secret else encoded

    def save_report(self):
        self.report['updated_at'] = utc_now()
        (self.destination / 'report.json').write_text(self.clean(self.report))

    def save_case(self, row):
        case_dir = self.destination / row['case']
        case_dir.mkdir(exist_ok=True)
        (case_dir / 'replay.json').write_text(self.clean(row))
        dialogue = [f"Case: {row['case']}", f"Status: {row['status']}",
                    'Scope: isolated model replay; synthetic customer and receipts', '']
        for turn in row.get('turns', []):
            dialogue.extend([f"Turn {turn['turn']} customer", turn['customer'], '',
                             f"Turn {turn['turn']} assistant", turn.get('reply') or '[no reply]', '',
                             f"Checks: {turn.get('status', 'running')}"])
            if turn.get('errors'):
                dialogue.append(json.dumps(turn['errors'], ensure_ascii=False))
            dialogue.append('')
        if row.get('error'):
            dialogue.extend(['Failure', row['error'], ''])
        (case_dir / 'dialogue.txt').write_text('\n'.join(dialogue).replace(self.secret, '[redacted]'))
        self.save_report()

    def require(self, row, condition, label):
        row['checks'].append(dict(check=label, passed=bool(condition)))
        if not condition:
            raise AssertionError(label)

    def verify(self, row, specification, before, prepared, result, reply_data):
        projection = result['projection']
        self.require(row, prepared.get('analysis') is not None, 'structured analysis is available')
        self.require(row, not prepared.get('metadata', {}).get('errors'), 'analysis and native projection have no errors')
        self.require(row, not result.get('metadata', {}).get('errors'), 'reply and prepared replay have no errors')
        self.require(row, result['engine'] == 'agentscope.sop.SOPEngine', 'native SOP engine is used')
        self.require(row, result['sop_run_id'] == prepared['sop_run_id'], 'prepared run identity is preserved')
        self.require(row, result['run_state'] == prepared['run_state'], 'reply generation does not advance native state')
        self.require(row, [call['stage'] for call in row['model_boundary']] == ['analysis', 'reply'],
                     'prepare analyzes once and reply_prepared only replies')
        human = result.get('human_response')
        scenes = specification.get('scenes')
        if scenes or scenes is None:
            self.require(row, isinstance(human, dict), 'specified owner body is selected')
            selected = human.get('scene_ids') or [human['scene_id']]
            self.require(row, not scenes or all(scene in selected for scene in scenes), 'all requested owner scenes are selected')
            body = human['body']
            self.require(row, reply_data['specified_reply']['body'] == body, 'native runner receives the complete specified body')
            opening, found, suffix = result['reply_text'].partition(body)
            self.require(row, bool(found) and result['reply_text'].count(body) == 1,
                         'reply preserves the complete specified body verbatim once')
            self.require(row, not opening or human.get('contextual_opening')
                         and opening in ('是的，', '对的，', '是的哈，'),
                         'only an optional contextual acknowledgement precedes the body')
            catalog = reply_data['catalog']
            package = (reply_data['projection'].get('answer_package')
                       or reply_data['projection'].get('purchase_package')
                       or reply_data['projection'].get('package'))
            for scene in selected:
                expected = render_human_response(scene, package=package, catalog=catalog, entry=ENTRY)
                self.require(row, expected in body, f'{scene} owner script is complete with current catalog facts')
            row['hook'] = suffix.strip()
            guidance = reply_data['reply_guidance']
            if guidance.get('allow_suffix'):
                hook = suffix.strip()
                self.require(row, bool(hook), 'one contextual hook is present after the entire body')
                self.require(row, '\n' not in hook, 'hook is a single paragraph')
                self.require(row, len(re.findall(r'[？?]', hook)) <= 1, 'hook has at most one question')
                self.require(row, len(re.findall(r'[。！？!?]', hook)) <= 1, 'hook is one sentence')
            else:
                self.require(row, not suffix, 'closed or self-contained body has no extra hook')
            if specification.get('hook'):
                self.require(row, bool(row['hook']), 'efficacy answer has one contextual hook')
        facts = projection.get('sales_facts', {})
        updates = current_updates(result)
        if 'courses' in specification:
            expected = next(package for package in CATALOG if package.get('courses') == specification['courses'])
            self.require(row, projection.get('purchase_package') == expected, f"selected recommendation is catalog {specification['courses']} courses")
        if specification.get('fact'):
            fact = updates.get(specification['fact'], {})
            self.require(row, fact.get('status') == 'answered', f"{specification['fact']} is grounded in current customer text")
            self.require(row, bool(fact.get('evidence')) and fact['evidence'] in row['customer'], 'recommendation evidence is continuous customer text')
        if specification.get('no_recurrence'):
            self.require(row, facts.get('reported_recurrence', {}).get('status') != 'answered', 'no affirmative recurrence is invented')
        if specification.get('selected'):
            self.require(row, updates.get('package_choice', {}).get('status') == 'answered', 'explicit customer choice is extracted')
            self.require(row, projection.get('accepted_package') == 'bottles_6', 'explicit one-course choice takes priority')
        if specification.get('no_purchase'):
            self.require(row, not any(updates.get(field, {}).get('status') == 'answered'
                                     for field in ('package_choice', 'package_acceptance', 'quote_confirmation')),
                         'inquiry or short topic acknowledgement does not become purchase confirmation')
            for field in ('accepted_package', 'quoted_package', 'link_package'):
                self.require(row, projection.get(field) == before['projection'].get(field), f'{field} is unchanged')
        if specification.get('preserve_package'):
            self.require(row, projection.get('purchase_package') == before['projection'].get('purchase_package'), 'answer preserves the purchase package')
        if specification.get('overview'):
            compact = re.sub(r'\s+', '', result['reply_text'])
            for courses in (None, 1, 2, 3):
                item = next(package for package in CATALOG if package.get('courses') == courses)
                self.require(row, f"{item['total']}元" in compact, f'price overview contains catalog price for {courses} courses')
        if specification.get('price_courses'):
            expected = next(package for package in CATALOG if package.get('courses') == specification['price_courses'])
            self.require(row, projection.get('answer_package') == expected, 'explicit price question uses its own catalog quantity')
        if specification.get('guide'):
            self.require(row, FULL_GUIDE in result['reply_text'], 'complete original usage guide is retained')
            state = result['run_state']['steps'][0]
            state = state.get('purchase_state') or state
            self.require(row, not state.get('guide_delivered'), 'generated guide is not marked as delivered')
        if specification.get('short_topic_ack'):
            self.require(row, ENTRY not in result['reply_text'], 'short topic reply does not send a purchase entry')

    async def run_case(self, specification, semaphore):
        async with semaphore:
            row = dict(case=specification['case'], status='running', started_at=utc_now(), turns=[])
            self.report['cases'].append(row)
            if self.reuse_case and self.reuse_case['case'] == row['case']:
                saved = copy.deepcopy(self.reuse_case['synthetic_seed'])
                prior = copy.deepcopy(self.reuse_case['turns'][0]['command']['context']['prior_messages'])
                row['retry_of_case'] = self.reuse_case['case']
            else:
                saved, prior = await asyncio.to_thread(seed, row['case'], intro=specification.get('intro', False))
            row['synthetic_seed'] = copy.deepcopy(saved)
            delivered_messages = []
            self.save_case(row)
            try:
                for number, turn_spec in enumerate(specification['turns'], 1):
                    before = copy.deepcopy(saved)
                    turn = dict(turn=number, customer=turn_spec['text'], status='running',
                                checks=[], model_boundary=[], started_at=utc_now())
                    row['turns'].append(turn)
                    sequence = saved['binding']['through_seq'] + 1
                    binding = dict(saved['binding'], request_id=f"human-model-{row['case']}-{number}", through_seq=sequence)
                    command = dict(action='prepare', binding=binding, saved=copy.deepcopy(saved),
                                   sop_id=saved['sop_id'], sop_version='1', has_customer_message=True,
                                   context=dict(prior_messages=copy.deepcopy(prior),
                                                delivered_advisor_messages=copy.deepcopy(delivered_messages),
                                                new_customer_message=turn_spec['text'], business_facts={}, analyses={}))
                    turn['command'] = copy.deepcopy(command)
                    reply_data = None

                    async def counted(stage, prompt, data, state):
                        nonlocal reply_data
                        boundary = dict(stage=stage, prompt=prompt, data=copy.deepcopy(data),
                                        state_before=copy.deepcopy(state), started_at=utc_now(),
                                        provider_invoked=(stage == 'analysis' or not data.get('specified_reply')
                                                          or data.get('reply_guidance', {}).get('allow_suffix', False)))
                        turn['model_boundary'].append(boundary)
                        if stage == 'reply':
                            reply_data = copy.deepcopy(data)
                        self.save_case(row)
                        started = time.monotonic()
                        raw, next_state = await native_runner(stage, prompt, data, state)
                        boundary.update(elapsed_seconds=round(time.monotonic() - started, 3),
                                        output=serializable(raw), state_after=copy.deepcopy(next_state))
                        self.save_case(row)
                        return raw, next_state

                    prepared = await handle(command, counted)
                    turn['prepared'] = copy.deepcopy(prepared)
                    self.save_case(row)
                    result = await handle(dict(command, action='reply_prepared', prepared=prepared), counted)
                    turn.update(result=copy.deepcopy(result), reply=result.get('reply_text'),
                                errors=copy.deepcopy(result.get('metadata', {}).get('errors', [])))
                    self.save_case(row)
                    self.verify(turn, turn_spec, before, prepared, result, reply_data)
                    turn['status'] = 'passed'
                    if number < len(specification['turns']):
                        receipt = dict(message_id=f"synthetic-human-{row['case']}-{number}", seq=sequence, synthetic=True)
                        delivery = dict(action='delivered', binding=binding, saved=result,
                                        sop_id=result['sop_id'], sop_version='1', has_customer_message=True,
                                        delivery_receipt=receipt, delivery_text=result['reply_text'])
                        saved = await handle(delivery)
                        turn['synthetic_receipt_command'] = delivery
                        turn['synthetic_receipt_result'] = copy.deepcopy(saved)
                        delivered_messages.append(dict(message_id=receipt['message_id'], seq=sequence,
                            content=result['reply_text'], request_id=binding['request_id'],
                            sop_run_id=result['sop_run_id'], binding=copy.deepcopy(binding),
                            delivery_receipt=copy.deepcopy(receipt)))
                    else:
                        saved = result
                    prior.extend([dict(role='user', content=turn_spec['text']),
                                  dict(role='assistant', content=result['reply_text'])])
                    self.save_case(row)
                row['status'] = 'passed'
            except Exception as exc:
                row['status'] = 'failed'
                row['error'] = (type(exc).__name__ + ': ' + str(exc)).replace(self.secret, '[redacted]')
                if row['turns']:
                    row['turns'][-1]['status'] = 'failed'
            row['finished_at'] = utc_now()
            self.save_case(row)
            print(json.dumps(dict(case=row['case'], status=row['status'], error=row.get('error')),
                             ensure_ascii=False), flush=True)

    async def run(self, specifications):
        semaphore = asyncio.Semaphore(2)
        await asyncio.gather(*(self.run_case(specification, semaphore) for specification in specifications))
        self.report.update(status='passed' if all(row['status'] == 'passed' for row in self.report['cases']) else 'failed',
                           finished_at=utc_now())
        self.save_report()
        return self.report['status'] == 'passed'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path,
                        default=ROOT / 'outputs/sop-human-answers-20261020-01/model-replay/attempt-01')
    parser.add_argument('--cases', nargs='*')
    parser.add_argument('--reuse-case', type=Path,
                        help='Reuse a previous case seed and original prior messages for an identical-input retry')
    args = parser.parse_args()
    selected = [case for case in cases() if not args.cases or case['case'] in args.cases]
    if not selected:
        raise SystemExit('No replay case selected')
    replay = Replay(args.output, args.reuse_case)
    print(json.dumps(dict(credential_available=replay.report['credential_available'],
                          cases=len(selected), concurrency=2, output=str(args.output)), ensure_ascii=False), flush=True)
    raise SystemExit(0 if asyncio.run(replay.run(selected)) else 1)

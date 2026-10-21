"""Isolated native-model purchase-question replay with synthetic delivery receipts.

The customer455 case copies customer utterances from the already saved diagnosis.
Its bindings, generated replies and delivery receipts are all isolated. The other
cases start from synthetic SOP snapshots. No customer business API is called.
"""
import argparse
import asyncio
import contextlib
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

from agentscope.sop import SOPRunState
from agentscope.state import AgentState

from first_use_sop import SOP_ID as FIRST_USE_ID
from intake_sop import FIELDS, OPTIONAL, REGISTRY
from other_medication_sop import SOP_ID as MEDICATION_ID
from reception_agent import handle, native_runner
from repurchase_sop import CATALOG, ENTRY, SOP_ID as REPURCHASE_ID


ROOT = Path(__file__).resolve().parents[1]
SCOPE = 'isolated-purchase-questions-model'
CONVERSATIONS = {'customer455': 'purchase-questions-customer455-isolated'}
MILESTONES = ('offered_package', 'quoted_package', 'accepted_package',
              'link_package', 'general_entry_delivered', 'after_sales_started',
              'shipping_answered', 'guide_delivered', 'receipt_reported',
              'usage_start_time')


def update(field, value, status='answered'):
    return dict(field=field, status=status, value=value, evidence=value, source='current')


def purchase_state(saved):
    state = saved['run_state']['steps'][0]
    return state.get('purchase_state') or state


def milestone_snapshot(saved):
    state = purchase_state(saved)
    return dict(package_id=(state.get('package') or {}).get('id'),
                **{name: copy.deepcopy(state.get(name, False if name == 'general_entry_delivered' else None))
                   for name in MILESTONES})


def current_updates(result):
    return {item['field']: item for item in result['analysis']['updates']
            if item.get('source', 'current') == 'current'}


def compact(text):
    return re.sub(r'\s+', '', text)


class SeedRunner:
    """Only builds declared synthetic fixtures; no native model call."""

    def __init__(self, updates):
        self.updates = updates

    async def __call__(self, stage, prompt, data, saved):
        state = AgentState.model_validate(saved) if saved else AgentState()
        if stage == 'analysis':
            result = dict(updates=self.updates, control='continue',
                          control_evidence=None, optional_question=None)
        else:
            result = dict(text=data['projection']['response_text'],
                          asked_target=data['projection']['question_target'])
        return result, state.model_dump(mode='json')


class Replay:
    def __init__(self, output, cases):
        self.output = output
        self.boundary_output = output.with_name('native-boundary.json')
        self.boundary = dict(status='running', rows=[])
        self.document = dict(
            status='running',
            scope='isolated native model; synthetic bindings, snapshots and delivery receipts; no customer business writes',
            cases=cases,
            source_sha256={name: hashlib.sha256((ROOT / 'scripts' / name).read_bytes()).hexdigest()
                           for name in ('reception_agent.py', 'intake_sop.py', 'repurchase_sop.py',
                                        'first_use_sop.py', 'other_medication_sop.py',
                                        'consultation_purchase_sop.py')},
            seeds=[], rows=[],
        )
        self.active = None
        self.write()

    def write(self):
        self.output.write_text(json.dumps(self.document, ensure_ascii=False, indent=2))

    def record_boundary(self, command, result):
        self.boundary['rows'].append(dict(command=copy.deepcopy(command), result=copy.deepcopy(result)))
        self.write_boundary()

    def write_boundary(self):
        self.boundary_output.write_text(json.dumps(self.boundary, ensure_ascii=False, indent=2))

    def check(self, row, condition, label):
        if not condition:
            raise AssertionError(f"{row['case']} turn {row['turn']}: {label}")
        row['assertions'].append(label)

    async def turn(self, case, seq, text, saved, prior, expected=None, verify=None):
        row = dict(case=case, turn=seq, customer=text, expected_stage=expected,
                   before_sop_id=saved['sop_id'] if saved else 'first_consultation',
                   before_sop_run_id=saved['sop_run_id'] if saved else None,
                   before_projection=copy.deepcopy(saved['projection']) if saved else None,
                   assertions=[], model_calls=[])
        self.active = dict(case=case, turn=seq)
        self.document['rows'].append(row)
        self.write()
        binding = dict(scope=SCOPE, conversation_id=CONVERSATIONS.get(case, f'purchase-questions-{case}'),
                       request_id=f'purchase-questions-{case}-{seq}', through_seq=seq)
        context = dict(prior_messages=copy.deepcopy(prior), new_customer_message=text,
                       business_facts={}, analyses={})
        payload = dict(action='prepare', binding=binding, saved=copy.deepcopy(saved),
                       sop_id=saved['sop_id'] if saved else 'first_consultation',
                       sop_version='1', has_customer_message=True, context=context)

        async def counted_native(stage, prompt, data, state):
            row['model_calls'].append(stage)
            return await native_runner(stage, prompt, data, state)

        prepared = await handle(payload, counted_native)
        self.record_boundary(payload, prepared)
        row.update(analysis=copy.deepcopy(prepared['analysis']),
                   prepared_projection=copy.deepcopy(prepared['projection']),
                   prepared_sop_run_id=prepared['sop_run_id'])
        self.write()
        self.check(row, row['model_calls'] == ['analysis'], 'prepare performs one analysis call')
        reply_command = dict(payload, action='reply_prepared', prepared=prepared)
        result = await handle(reply_command, counted_native)
        self.record_boundary(reply_command, result)
        row.update(reply=result['reply_text'], sop_id=result['sop_id'],
                   sop_run_id=result['sop_run_id'], projection=copy.deepcopy(result['projection']),
                   conversation_state=copy.deepcopy(result.get('conversation_state', {})),
                   run_state=copy.deepcopy(result['run_state']))
        self.write()
        self.check(row, row['model_calls'] == ['analysis', 'reply'],
                   'reply_prepared does not repeat analysis')
        self.check(row, result['sop_run_id'] == prepared['sop_run_id'], 'prepared run identity preserved')
        if expected is not None:
            self.check(row, result['projection'].get('stage') == expected,
                       f'expected stage {expected}')
        if verify:
            verify(row, result)
        delivery_command = dict(action='delivered', binding=binding, saved=result,
                                sop_id=result['sop_id'], sop_version='1',
                                has_customer_message=True,
                                delivery_receipt=dict(message_id=f'synthetic-{case}-{seq}', synthetic=True))
        delivered = await handle(delivery_command)
        self.record_boundary(delivery_command, delivered)
        row.update(delivered_projection=copy.deepcopy(delivered['projection']),
                   delivered_run_state=copy.deepcopy(delivered['run_state']))
        self.check(row, delivered['sop_run_id'] == result['sop_run_id'],
                   'synthetic delivery preserves run identity')
        self.check(row, all(snapshot['projection'].get(field, 'unverified') in ('unknown', 'unverified')
                            for snapshot in (result, delivered)
                            for field in ('order_status', 'payment_status')),
                   'replay does not assert an order or payment')
        self.write()
        prior.extend([dict(role='user', content=text),
                      dict(role='assistant', content=result['reply_text'])])
        print(json.dumps(dict(case=case, turn=seq, stage=result['projection'].get('stage'),
                              assertions=len(row['assertions'])), ensure_ascii=False),
              file=sys.stderr, flush=True)
        return delivered, result

    def assert_question(self, row, result, field, bottles, days=None, total=None):
        updates = current_updates(result)
        self.check(row, field in updates and updates[field]['status'] == 'answered',
                   f'{field} extracted from current utterance')
        self.check(row, updates[field]['value'] == row['customer'],
                   'question value preserves the complete original utterance')
        self.check(row, not any(name in updates and updates[name]['status'] == 'answered'
                               for name in ('package_choice', 'package_acceptance', 'quote_confirmation')),
                   'question does not select or accept a package or confirm a quote')
        answer = compact(result['reply_text'])
        self.check(row, f'{bottles}瓶' in answer, f'answer includes {bottles} bottles')
        if days is not None:
            self.check(row, f'{days}天' in answer, f'answer includes {days} catalog days')
        if total is not None:
            self.check(row, f'{total}元' in answer, f'answer includes {total} yuan')
        self.check(row, ENTRY not in result['reply_text'], 'pure question does not repeat purchase entry')
        self.check(row, result['projection']['question_target'] is None,
                   'pure question does not ask another purchase question')


async def customer455(replay):
    """Six real-model purchase turns after a declared original-fact synthetic seed."""
    case = 'customer455'
    saved, prior = await customer455_seed(replay)
    intake_slots = copy.deepcopy(saved['projection']['slots'])
    purchase_run = saved['sop_run_id']

    def general_entry(row, result):
        projection = result['projection']
        replay.check(row, ENTRY in result['reply_text'], 'general purchase entry is complete')
        replay.check(row, projection.get('accepted_package') is None
                     and projection.get('link_package') is None,
                     'unselected entry does not accept or bind the recommended package')
        replay.check(row, projection.get('general_entry_delivered') is not True,
                     'generated general entry is not marked delivered before its receipt')
        replay.check(row, not any(x in compact(result['reply_text']) for x in
                                 ('选择3个疗程', '选择18瓶', '核对18瓶、1278元')),
                     'general entry does not require the default package')
    saved, _ = await replay.turn(case, 1, '怎么购买呢', saved, prior, 'send_general_entry', general_entry)
    replay.check(replay.document['rows'][-1], saved['projection'].get('general_entry_delivered') is True,
                 'general entry is marked delivered only after its synthetic receipt')
    baseline = milestone_snapshot(saved)
    replay.write()

    for seq, text in ((2, '三个疗程可以吃多久'), (3, '我问3个疗程可以吃多久')):
        def duration(row, result):
            replay.assert_question(row, result, 'package_duration_inquiry', 18, days=36)
            replay.check(row, milestone_snapshot(result) == baseline,
                         'duration answer preserves package and purchase milestones')
        saved, _ = await replay.turn(case, seq, text, saved, prior, 'answer_package_duration', duration)
        replay.check(replay.document['rows'][-1], milestone_snapshot(saved) == baseline,
                     'duration answer receipt does not advance purchase milestones')
        replay.write()

    def price(row, result):
        replay.assert_question(row, result, 'price_inquiry', 6, total=456)
        replay.check(row, milestone_snapshot(result) == baseline,
                     'price inquiry preserves recommended package and milestones')
    saved, _ = await replay.turn(case, 4, '1个疗程多少钱', saved, prior, 'price_answer', price)
    replay.check(replay.document['rows'][-1], milestone_snapshot(saved) == baseline,
                 'price answer receipt does not record a delivered quote')
    replay.write()

    def acknowledgment(row, result):
        replay.check(row, result.get('conversation_state', {}).get('mode') == 'natural',
                     'acknowledgment responds to the latest answer')
        replay.check(row, ENTRY not in result['reply_text'],
                     'acknowledgment does not send a purchase entry')
        replay.check(row, not any(current_updates(result).get(name, {}).get('status') == 'answered'
                                 for name in ('package_choice', 'package_acceptance', 'quote_confirmation')),
                     'acknowledgment does not accept the older package or quote')
        replay.check(row, milestone_snapshot(result) == baseline,
                     'acknowledgment does not advance purchase milestones')
    saved, _ = await replay.turn(case, 5, '好的', saved, prior, verify=acknowledgment)

    def selected_entry(row, result):
        projection = result['projection']
        replay.check(row, current_updates(result).get('package_choice', {}).get('status') == 'answered',
                     'explicit purchase quantity is selected')
        replay.check(row, projection.get('accepted_package') == 'bottles_6',
                     'explicit selection accepts six bottles')
        answer = compact(result['reply_text'])
        replay.check(row, ENTRY in result['reply_text'] and '6瓶' in answer and '456元' in answer,
                     'selected entry includes complete link and selected quantity and price')
    saved, _ = await replay.turn(case, 6, '那先买1个疗程，发我链接', saved, prior, 'send_entry', selected_entry)
    row = replay.document['rows'][-1]
    replay.check(row, saved['projection'].get('link_package') == 'bottles_6',
                 'selected entry receipt binds six bottles')
    replay.check(row, saved['sop_run_id'] == purchase_run or (
                     saved['sop_id'] == FIRST_USE_ID
                     and saved.get('previous_sop_run', {}).get('sop_run_id') == purchase_run),
                 'purchase continues its valid native SOP run')
    replay.check(row, saved['projection']['slots'] == intake_slots, 'purchase answers preserve original intake')
    replay.write()


async def customer455_seed(replay):
    """Grounded synthetic native state; the seven intake turns are not model tests."""
    case = 'customer455'
    source = ROOT / 'outputs/customer-455-sop-diagnosis-20261018/messages.json'
    data = json.loads(source.read_text())
    selected = sorted((item for item in data['items'] if 1 <= item['seq'] <= 15),
                      key=lambda item: item['seq'])
    assert [item['seq'] for item in selected] == list(range(1, 16))
    prior = [dict(role='user' if item['role'] == 'customer' else 'assistant', content=item['content'])
             for item in selected]
    assert prior[-2] == dict(role='user', content='没用过')
    assert prior[-1]['role'] == 'assistant' and '恒古骨伤愈合剂' in prior[-1]['content']
    context_prior = prior[:-2]
    origins = {item['content']: f'prior:{index}' for index, item in enumerate(context_prior)
               if item['role'] == 'user'}

    def grounded(field, text, status='answered'):
        item = update(field, text, status)
        item['source'] = 'current' if text == '没用过' else origins[text]
        return item

    medication = '目前在贴万通筋骨贴'
    updates = [grounded('location', '我腰不舒服'), grounded('duration', '一个月了'),
               grounded('symptoms', '很酸痛'), grounded('diagnosis', '有去看过 说是有点腰突'),
               grounded('old_injury', '是的扭到了'), grounded('medication', medication),
               grounded('product_history', '没用过'), grounded('used_before', '没用过', 'declined'),
               grounded('other_medication', medication), grounded('medication_name', medication),
               grounded('medication_orthopedic', medication)]
    binding = dict(scope=SCOPE, conversation_id=CONVERSATIONS[case],
                   request_id='purchase-questions-customer455-seed', through_seq=0)
    command = dict(action='reply', binding=binding, saved=None,
                   sop_id='first_consultation', sop_version='1', has_customer_message=True,
                   context=dict(prior_messages=context_prior, new_customer_message='没用过',
                                business_facts={}, analyses={}))
    result = await handle(command, SeedRunner(updates))
    delivery = dict(action='delivered', binding=binding, saved=result,
                    sop_id=result['sop_id'], sop_version='1',
                    delivery_receipt=dict(message_id='synthetic-customer455-seed', synthetic=True))
    saved = await handle(delivery)
    assert saved['sop_id'] == MEDICATION_ID
    assert saved['projection']['stage'] == 'introduce_orthopedic'
    assert saved['projection']['product_introduced'] is True
    assert saved['projection']['sales_facts']['used_before']['status'] == 'declined'
    assert saved['projection'].get('accepted_package') is None
    replay.document['seeds'].append(dict(
        case=case,
        evidence_kind='synthetic native SOPEngine state from previously captured original facts; injected grounded analysis/reply and synthetic receipt; intake is not a real-model replay',
        source_file=str(source), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        original_history_through_seq=15, original_history=prior,
        seed_command=command, seed_result=result, seed_delivery_command=delivery,
        saved=copy.deepcopy(saved)))
    replay.write()
    return json.loads(json.dumps(saved, ensure_ascii=False)), prior


async def synthetic_seed(replay, case, repeat=False):
    values = ['腰部', '一个月', '很酸痛', '腰椎间盘突出', '没有在用其他药',
              '以前用过恒古骨伤愈合剂' if repeat else '没用过恒古骨伤愈合剂']
    updates = [update(field, value) for field, value in zip(FIELDS, values)]
    updates += [update(field, f'{field}没有') for field in OPTIONAL]
    if repeat:
        updates += [update('used_before', '以前用过恒古骨伤愈合剂'),
                    update('positive_feedback', '上次用了效果好'),
                    update('repurchase_intent', '这次想复购'), update('used_courses', '上次买了1个疗程')]
    else:
        updates += [update('used_before', '没用过恒古骨伤愈合剂', 'declined'),
                    update('recommendation_intent', '想了解你们推荐的药')]
    text = '，'.join(item['value'] for item in updates)
    binding = dict(scope=SCOPE, conversation_id=f'purchase-questions-{case}',
                   request_id=f'purchase-questions-{case}-seed', through_seq=0)
    saved = await handle(dict(action='reply', binding=binding, saved=None,
                              sop_id='first_consultation', sop_version='1',
                              has_customer_message=True,
                              context=dict(prior_messages=[], new_customer_message=text,
                                           business_facts={}, analyses={})), SeedRunner(updates))
    saved = await handle(dict(action='delivered', binding=binding, saved=saved,
                              sop_id=saved['sop_id'], sop_version='1',
                              delivery_receipt=dict(message_id=f'synthetic-{case}-seed', synthetic=True)))
    if not repeat:
        # Model a pre-fix snapshot: the default package link was delivered even
        # though the customer never explicitly selected that package.
        step = saved['run_state']['steps'][0]
        package = copy.deepcopy(next(p for p in CATALOG if p['bottles'] == 18))
        step.update(stage='wait_order', package=package, link_package=package['id'],
                    offered_package=None, quoted_package=None, accepted_package=None,
                    pending_action=None, pending_question=None, resume_stage=None,
                    answer_package=None, product_introduced=True)
        saved['projection'] = REGISTRY[(saved['sop_id'], '1')].project(
            SOPRunState.model_validate(saved['run_state']))
        # Build the current projection before removing this newly introduced
        # field from both halves of the legacy snapshot. The actual handler
        # restores the old JSON through its registered typed SOP state.
        step.pop('general_entry_delivered', None)
        saved['projection'].pop('general_entry_delivered', None)
        saved['agent_state'] = {}
        saved['conversation_state'] = dict(mode='sop', held_question=None)
        saved['reply_text'] = '您按页面提示操作即可，有不清楚的地方随时告诉我。'
        saved['asked_target'] = None
    saved = json.loads(json.dumps(saved, ensure_ascii=False))
    replay.document['seeds'].append(dict(
        case=case,
        evidence_kind='synthetic native SOP fixture with injected seed analysis/reply and synthetic receipt',
        legacy_fields_removed=[] if repeat else ['general_entry_delivered'],
        saved=copy.deepcopy(saved)))
    replay.write()
    return saved, [dict(role='user', content=text),
                   dict(role='assistant', content=saved.get('reply_text') or saved['projection']['response_text'])]


async def legacy_wait_order(replay):
    case = 'legacy_wait_order'
    saved, prior = await synthetic_seed(replay, case)
    before, run_id = milestone_snapshot(saved), saved['sop_run_id']

    def verify(row, result):
        replay.assert_question(row, result, 'package_duration_inquiry', 18, days=36)
        replay.check(row, result['sop_run_id'] == run_id, 'legacy snapshot keeps its run identity')
        replay.check(row, milestone_snapshot(result) == before, 'legacy answer preserves prior milestones')
    delivered, _ = await replay.turn(case, 1, '我问3个疗程可以吃多久', saved, prior,
                                     'answer_package_duration', verify)
    replay.check(replay.document['rows'][-1], milestone_snapshot(delivered) == before,
                 'legacy answer receipt does not accept a package or repeat a link')
    replay.write()


async def repurchase(replay):
    case = 'repurchase'
    saved, prior = await synthetic_seed(replay, case, repeat=True)
    assert saved['sop_id'] == REPURCHASE_ID
    before, run_id = milestone_snapshot(saved), saved['sop_run_id']

    def verify(row, result):
        replay.assert_question(row, result, 'package_duration_inquiry', 18, days=36)
        replay.check(row, result['sop_run_id'] == run_id, 'repurchase answer keeps its run identity')
        replay.check(row, milestone_snapshot(result) == before,
                     'inquiry about three courses does not change the two-course recommendation')
    delivered, _ = await replay.turn(case, 1, '三个疗程可以吃多久', saved, prior,
                                     'answer_package_duration', verify)
    replay.check(replay.document['rows'][-1], milestone_snapshot(delivered) == before,
                 'repurchase answer receipt does not advance purchase milestones')
    replay.write()


async def main(args):
    cases = args.case or ['customer455', 'legacy_wait_order', 'repurchase']
    output = args.output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    replay = Replay(output, cases)
    try:
        for case in cases:
            await globals()[case](replay)
    except Exception as failure:
        replay.document.update(status='failed', failed_at=replay.active,
                               error_type=type(failure).__name__)
        replay.boundary['status'] = 'failed'
        replay.write_boundary()
        if isinstance(failure, AssertionError):
            replay.document['failed_assertion'] = str(failure)
        replay.write()
        raise
    replay.document.update(status='passed', turns=len(replay.document['rows']))
    replay.boundary['status'] = 'passed'
    replay.write_boundary()
    replay.write()
    return dict(status='passed', turns=len(replay.document['rows']), output=str(output),
                native_boundary=str(replay.boundary_output))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--case', action='append', choices=['customer455', 'legacy_wait_order', 'repurchase'])
    args = parser.parse_args()
    with contextlib.redirect_stdout(sys.stderr):
        result = asyncio.run(main(args))
    print(json.dumps(result, ensure_ascii=False))

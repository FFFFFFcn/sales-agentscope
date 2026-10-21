"""Export real Python SOPEngine envelopes for the Java protocol acceptance check."""
import asyncio
import copy
import json
from pathlib import Path
from reception_agent import handle
from test_repurchase_sop import Runner, u

async def main():
    rows, history, saved = [], [], None
    turns = [[u('diagnosis', '我不知道是什么病', 'unknown'), u('diagnosis_unknown', '我不知道是什么病')],
             [u('consultation_intent', '好的')], [u('referral_intro_ack', '了解了')],
             [u('archive_complete', '填完了')]]
    async def call(command, runner=None):
        result = await handle(command, runner)
        rows.append(dict(command=copy.deepcopy(command), result=copy.deepcopy(result)))
        return result
    for seq, updates in enumerate(turns, 1):
        text = '，'.join(x['value'] for x in updates)
        command = dict(action='prepare', sop_id=saved['sop_id'] if saved else 'first_consultation',
                       sop_version='1', saved=saved,
                       binding=dict(scope='synthetic-unknown-diagnosis-protocol', conversation_id='fixture', request_id=f'r{seq}', through_seq=seq),
                       context=dict(prior_messages=history, new_customer_message=text, business_facts={}, analyses={}))
        prepared = await call(command, Runner(updates))
        command.update(action='reply_prepared', prepared=prepared)
        result = await call(command, Runner())
        history += [dict(role='user', content=text), dict(role='assistant', content=result['reply_text'])]
        saved = await call(dict(action='delivered', sop_id=result['sop_id'], sop_version='1',
                                binding=result['binding'], saved=result, delivery_receipt=dict(message_id=f'synthetic-{seq}')))
    assert saved['run_state']['phase'] == 'completed'
    path = Path('outputs/unknown-diagnosis-native-fixtures.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    print(str(path))

if __name__ == '__main__':
    asyncio.run(main())

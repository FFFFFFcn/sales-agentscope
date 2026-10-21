"""Shared, customer-evidenced archive collection for consultation flows."""

ARCHIVE_LABELS = {
    'archive_age': '年龄',
    'archive_gender': '性别',
    'archive_phone': '手机号',
    'archive_symptoms': '想调理的症状',
    'archive_allergies': '过敏史（没有请填写“无”）',
}
ARCHIVE_FIELDS = tuple(ARCHIVE_LABELS)


def archive_fact(state, field):
    fact = state.sales_facts.get(field)
    if fact is None and field == 'archive_symptoms':
        fact = state.inherited_slots.get('symptoms')
    return fact or {}


def has_evidence(fact):
    value, evidence = fact.get('value'), fact.get('evidence')
    return (isinstance(value, str) and bool(value.strip())
            and isinstance(evidence, str) and value in evidence)


def archive_missing(state):
    # Unknown and refused are answers to retain, not requests to repeat.
    return [field for field in ARCHIVE_FIELDS
            if archive_fact(state, field).get('status') not in ('answered', 'unknown', 'refused')
            or not has_evidence(archive_fact(state, field))]


def archive_details_complete(state):
    return all(archive_fact(state, field).get('status') == 'answered'
               and has_evidence(archive_fact(state, field)) for field in ARCHIVE_FIELDS)


def archive_request(state, initial_text=None):
    missing = archive_missing(state)
    if len(missing) == len(ARCHIVE_FIELDS) and initial_text is not None:
        return initial_text
    if not missing:
        return '已收到您提供的资料，暂时不清楚或不方便提供的内容也已记录。'
    if len(missing) == 1:
        return '已收到您提供的资料，请再补充一下' + ARCHIVE_LABELS[missing[0]] + '。'
    return ('预约前需要先建档，请补充以下资料，已有的信息不用重复发：\n'
            + '\n'.join(f'{i}. {ARCHIVE_LABELS[field]}' for i, field in enumerate(missing, 1)))


def merge_archive_update(state, update, binding, context):
    """Keep message order when a later, interrupted answer corrects a fact."""
    field = update['field']
    if field not in ARCHIVE_FIELDS:
        return False
    source = update.get('source', 'current')
    seq = binding.get('through_seq')
    existing = state.sales_facts.get(field)
    if source != 'current':
        rows = (context or {}).get('prior_messages', [])
        index = int(source[6:]) if source.startswith('prior:') and source[6:].isdigit() else -1
        row = rows[index] if 0 <= index < len(rows) else {}
        seq = row.get('seq', seq)
        pending = ((context or {}).get('interrupted_customer_messages', [])
                   + (context or {}).get('unanswered_customer_messages', []))
        newer_pending = (isinstance(seq, int) and isinstance((existing or {}).get('through_seq'), int)
                         and seq > existing['through_seq']
                         and any(item.get('seq') == seq and item.get('content') == row.get('content')
                                 for item in pending))
        if existing and not newer_pending:
            return True
    state.sales_facts[field] = {**update, 'request_id': binding['request_id'], 'through_seq': seq}
    return True

"""Read structured fact statuses without interpreting customer wording."""


def is_refused_fact(fact):
    return (fact or {}).get('status') == 'refused'


def is_explicit_negative_fact(fact):
    return (fact or {}).get('status') == 'declined'


def is_answered_fact(fact):
    return (fact or {}).get('status') == 'answered'

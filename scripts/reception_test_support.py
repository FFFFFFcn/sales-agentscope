"""Explicit synthetic delivery observations for legacy business scenario tests.

Production receipt handlers only record receipts. These fixtures model a second,
independent SOP analysis that identifies an action from actual, approved message
text. No pending_action is read. Tests of missing/invalid observations call the
production handle directly in test_plaintext_reception.py.
"""
import copy
from agentscope.sop import SOPRunState
from intake_sop import REGISTRY, OPTIONAL
from intake_sop import advance as native_advance
from reception_agent import handle as reception_handle
from delivery_observations import validate_observations, apply_observations

QUESTIONS = {
    'location': '哪里不舒服？', 'duration': '疼痛多久了？',
    'symptoms': '是酸痛、刺痛，还是伴随麻木僵硬？',
    'diagnosis': '有没有骨关节炎、腰突、骨折、类风湿这类问题？',
    'medication': '有没有在用药呢？', 'product_history': '您之前有没有用过恒古骨伤愈合剂？',
    'aggravation': '这种疼痛会不会在受凉、劳累之后加重？',
    'morning_stiffness': '早上起床会不会关节僵硬，需要活动一会才缓解？',
    'old_injury': '有没有既往骨折、扭伤的旧伤？',
    'mobility': '现在走路、弯腰、关节屈伸会不会受影响？',
    'preventive_care_intent': '您是想做日常预防保健、增强体质吗？',
}


def expected_target(result):
    """Model input target, not an assertion of what the model actually asked."""
    if result.get('conversation_state', {}).get('mode') == 'natural':
        return None
    if result.get('human_response'):
        return result['human_response'].get('question_target')
    if result.get('sop_id') == 'first_consultation':
        from reception_agent import intake_answer_detour
        if intake_answer_detour(result):
            return None
    if result.get('reply_text') is None and '_observed_question_this_delivery' in result:
        return result['_observed_question_this_delivery']
    return result.get('projection', {}).get('question_target')


def fixture_body(result):
    projection = result.get('projection', {})
    if result.get('reply_text'):
        return result['reply_text']
    request = result.get('binding', {}).get('request_id')
    for state in result.get('run_state', {}).get('steps', []):
        body = state.get('delivered_texts', {}).get(request)
        if body:
            return body
    return projection.get('response_text') or QUESTIONS.get(projection.get('question_target'), '')


def normalize_quantities(body):
    from repurchase_sop import CATALOG
    def chinese(number):
        digits = '零一二三四五六七八九'
        if number < 10: return digits[number]
        if number < 100:
            tens, unit = divmod(number, 10)
            return ('' if tens == 1 else digits[tens]) + '十' + (digits[unit] if unit else '')
        if number >= 1000:
            thousands, rest = divmod(number, 1000)
            return digits[thousands] + '千' + ('零' + chinese(rest) if 0 < rest < 100 else chinese(rest) if rest else '')
        hundreds, rest = divmod(number, 100)
        return digits[hundreds] + '百' + ('零' + digits[rest] if 0 < rest < 10 else chinese(rest) if rest else '')
    normalized = body.replace(' ', '')
    for package in CATALOG:
        for field, suffix in (('bottles', '瓶'), ('days', '天'), ('total', '元')):
            value = package[field]
            normalized = normalized.replace(chinese(value) + suffix, str(value) + suffix)
    return normalized


def semantic_state(value):
    """Ignore delivery accounting when comparing unchanged business progress."""
    value = copy.deepcopy(value)
    for step in value.get('steps', []):
        for key in ('deliveries', 'delivery_receipts', 'delivery_observations', 'delivered_texts'):
            step.pop(key, None)
    return value


def legacy_quote(result):
    """Restore an unsent historical quote for receipt/acknowledgement tests.

    Fresh package selections now include the entry. Tests that exercise a
    persisted pre-upgrade quote need that old state explicitly, rather than
    using a new selection to manufacture it. This helper does not record a
    delivery, observation, or purchase-entry milestone.
    """
    from agentscope.sop import SOPEngine
    from first_use_sop import FirstUseState
    from human_response_policy import apply_human_response
    from reply_guidance import build_reply_guidance
    from repurchase_sop import CATALOG_FACTS
    value = copy.deepcopy(result)
    definition = REGISTRY[(value['sop_id'], value['sop_version'])]
    engine = SOPEngine(definition.factory(dict(action='advance', binding=value['binding'])),
                       state=SOPRunState.model_validate(value['run_state']))
    request = value['binding']['request_id']
    for state in engine.state.steps:
        nested = getattr(state, 'purchase_state', None)
        purchase = FirstUseState.model_validate(nested) if isinstance(nested, dict) else state
        if request in purchase.deliveries:
            raise AssertionError('A historical quote fixture must precede delivery')
        purchase.stage = 'quote_package'
        purchase.quoted_package = purchase.link_package = None
        purchase.pending_action = dict(stage='quote_package', request_id=request,
                                       package_id=purchase.package['id'])
        purchase.pending_question = dict(target='quote_confirmation', request_id=request)
        if isinstance(nested, dict):
            state.purchase_state = purchase.model_dump(mode='json')
            state.stage = purchase.stage
            state.pending_action = {**purchase.pending_action, 'purchase_action': True}
            state.pending_question = copy.deepcopy(purchase.pending_question)
    value['run_state'] = engine.state.model_dump(mode='json')
    value['projection'] = definition.project(engine.state)
    data = dict(sop_id=value['sop_id'], projection=copy.deepcopy(value['projection']),
                catalog=copy.deepcopy(CATALOG_FACTS), intake_analysis={},
                product_purchase_entry=CATALOG_FACTS['entry'], new_customer_message='')
    human = apply_human_response(data)
    value.pop('human_response', None)
    if human:
        value['human_response'] = human
    value['reply_guidance'] = build_reply_guidance(data)
    value['reply_text'] = data['projection']['response_text']
    if value['reply_guidance'].get('allow_suffix'):
        value['reply_text'] += '\n\n' + value['reply_guidance']['allowed_followups'][0]
    value.pop('_observed_question_this_delivery', None)
    return value


def observed_delivery(saved, result, receipt, body):
    if not isinstance(receipt, dict) or not receipt.get('message_id'):
        return result
    for state in saved.get('run_state', {}).get('steps', []):
        if any(item.get('message_id') == receipt['message_id']
               for item in state.get('delivery_observations', {}).values()):
            if '_observed_question_this_delivery' in saved:
                result['_observed_question_this_delivery'] = saved['_observed_question_this_delivery']
            if saved.get('reply_guidance'):
                result['reply_guidance'] = copy.deepcopy(saved['reply_guidance'])
            return result
    projection = saved.get('projection', {})
    human = saved.get('human_response') or {}
    canonical = human.get('body') or projection.get('response_text')
    exact_script = bool(isinstance(canonical, str) and canonical.strip() and canonical in body)
    target = expected_target(saved)
    action = projection.get('stage')
    action = {'introduce_orthopedic': 'introduce_product', 'introduce_unrelated': 'introduce_product',
              'answer_usage_guide': 'send_usage_guide'}.get(action, action)
    if human:
        scenes = set(human.get('scene_ids') or [human['scene_id']])
        if 'product_intro' in scenes:
            action = 'introduce_product'
        elif 'preventive_care' in scenes and action == 'introduce_product':
            action = 'introduce_product'
        elif scenes.intersection(('product_intro_confirmation', 'product_explanation')):
            action = 'explain_product'
        elif scenes.intersection(('recommend_package', 'two_course_recommendation',
                                  'three_course_recommendation', 'product_intro_recommendation')):
            action = 'offer_package'
        elif 'purchase_entry' in scenes:
            action = 'send_entry'
        elif 'price_objection' in scenes:
            action = 'price_objection'
        elif action in ('send_usage_guide', 'shipping_info', 'send_general_entry'):
            pass
        elif 'two_course_price' not in scenes or action != 'quote_package':
            action = None
    observations = []
    # An actual configured body can prove its declared question. Intake uses
    # explicit known synthetic question text, not a model metadata target.
    declared_question = not human or human.get('body_requests_response')
    from reply_guidance import allowed_followups
    candidates = allowed_followups(dict(projection={**projection, 'question_target': target},
                                       specified_reply=human))
    suffix_question = any(question in body for question in candidates)
    if target and (exact_script and (declared_question or suffix_question) or QUESTIONS.get(target, '\0') in body):
        observations.append(dict(action='question', evidence=canonical if exact_script else QUESTIONS[target],
                                 question_target=target, package_id=None))
    actions = {'offer_package', 'quote_package', 'send_entry', 'send_general_entry', 'shipping_info',
               'send_usage_guide', 'introduce_product', 'explain_product', 'send_doctor_intro',
               'archive_ack', 'send_consultation_entry', 'explain_courses', 'professional_assessment',
               'handoff', 'acknowledge_feedback', 'price_objection', 'discuss_budget',
               'close_price_objection', 'ask_treatment', 'send_booking'}
    actions.update(('offer_referral', 'collect_archive', 'explain_suitability', 'receipt_reminder'))
    if action == 'send_usage_guide':
        guide = projection.get('usage_guide_text')
        if not (isinstance(guide, str) and guide and guide in body):
            action = 'receipt_reminder'
        shipping = (projection.get('pending_action') or {}).get('shipping_text')
        if shipping and shipping in body:
            observations.append(dict(action='shipping_info', evidence=shipping,
                                     question_target=None, package_id=None))
    package = projection.get('purchase_package') or projection.get('package') or {}
    normalized = normalize_quantities(body)
    commercial = bool(package and f"{package.get('bottles')}瓶" in normalized
                      and f"{package.get('total')}元" in normalized)
    if (action == 'send_entry' and human
            and 'two_course_price' in (human.get('scene_ids') or [human['scene_id']])
            and commercial):
        from human_response_templates import render_human_response
        from repurchase_sop import CATALOG_FACTS
        quote = render_human_response('two_course_price', package=package, catalog=CATALOG_FACTS)
        if quote in body:
            observations.append(dict(action='quote_package', evidence=quote,
                                     question_target=None, package_id=package['id']))
    if action in actions and (exact_script or (action == 'quote_package' and commercial)
            or (action in ('send_entry', 'send_general_entry') and __import__('repurchase_sop').ENTRY in body)):
        observations.append(dict(action=action, evidence=canonical if exact_script else body, question_target=None, package_id=package.get('id')))
    if (action in ('introduce_product', 'explain_product') and package
            and (f"{package.get('bottles')}瓶" in normalized or f"{package.get('courses')}个疗程" in normalized)):
        observations.append(dict(action='offer_package', evidence=body, question_target=None, package_id=package['id']))
    if saved.get('sop_id') == 'first_use_other_medication':
        from other_medication_sop import PRODUCT_INTRODUCTION_TEXT, ORTHOPEDIC_TEXT, UNRELATED_TEXT
        intro = next((text for text in (PRODUCT_INTRODUCTION_TEXT, ORTHOPEDIC_TEXT, UNRELATED_TEXT) if text in body), None)
        if intro and not any(item['action'] == 'introduce_product' for item in observations):
            observations.append(dict(action='introduce_product', evidence=intro, question_target=None, package_id=None))
    if exact_script and saved.get('sop_id') == 'refund_after_sales':
        observations.append(dict(action='refund_node', evidence=canonical, question_target=None, package_id=None))
    if (not any(item['action'] in ('question', 'shipping_info', 'send_usage_guide', 'receipt_reminder') for item in observations)
            and isinstance(body, str) and body.strip()):
        observations.append(dict(action='topic_reply', evidence=body, question_target=None, package_id=None))
    if not observations:
        return result
    source = dict(message_id=receipt['message_id'], seq=receipt.get('seq'), content=body,
                  request_id=saved['binding']['request_id'], sop_run_id=saved['sop_run_id'],
                  binding=copy.deepcopy(saved['binding']), delivery_receipt=copy.deepcopy(receipt))
    observations = [dict(item, message_id=source['message_id'], seq=source['seq']) for item in observations]
    projected, errors = validate_observations(observations, dict(delivered_advisor_messages=[source]), saved['binding'])
    if errors:
        raise AssertionError('Synthetic observer produced invalid evidence: ' + str(errors))
    definition = REGISTRY[(saved['sop_id'], saved['sop_version'])]
    run = SOPRunState.model_validate(result['run_state'])
    # SOPEngine restores concrete step models using the definition factory.
    from agentscope.sop import SOPEngine
    engine = SOPEngine(definition.factory(dict(action='advance', binding=saved['binding'])), state=run)
    for state in engine.state.steps:
        apply_observations(state, projected, engine.state.id, OPTIONAL)
    from reception_agent import observed_reply_guidance
    guidance = observed_reply_guidance(dict(delivered_advisor_messages=[source]), projected, saved)
    if guidance:
        result['reply_guidance'] = guidance
    else:
        result.pop('reply_guidance', None)
    result['_observed_question_this_delivery'] = next((o['question_target'] for o in observations if o['action'] == 'question'), None)
    result['run_state'] = engine.state.model_dump(mode='json')
    result['projection'] = definition.project(engine.state)
    return result


async def handle(payload, runner=None):
    source = copy.deepcopy(payload)
    if source.get('action') != 'delivered':
        return await reception_handle(source, runner)
    saved = source.get('saved') or {}
    if 'delivery_receipt' not in source:
        source['delivery_receipt'] = dict(message_id='synthetic-' + source['binding']['request_id'],
                                          seq=source['binding'].get('through_seq'))
    body = source.setdefault('delivery_text', fixture_body(saved))
    result = await reception_handle(source, runner)
    return observed_delivery(saved, result, source.get('delivery_receipt'), body)


async def advance(payload, *args, **kwargs):
    source = copy.deepcopy(payload)
    if source.get('action') != 'delivered':
        return await native_advance(source, *args, **kwargs)
    saved = source.get('saved') or {}
    if 'delivery_receipt' not in source:
        source['delivery_receipt'] = dict(message_id='synthetic-' + source['binding']['request_id'],
                                          seq=source['binding'].get('through_seq'))
    body = source.setdefault('delivery_text', fixture_body(saved))
    result = await native_advance(source, *args, **kwargs)
    return observed_delivery(saved, result, source.get('delivery_receipt'), body)


def public_fixture(value):
    """Legacy text fixtures carry no production schema or target admission."""
    from types import SimpleNamespace
    from reception_agent import public_text
    return SimpleNamespace(**{**copy.deepcopy(value), 'text': public_text(value)})


def assert_public_outcome(test, value):
    """A parser/state fault may affect metadata, but cannot veto public output."""
    result = value[0] if isinstance(value, tuple) else value
    test.assertEqual(result.get('reply_result_version'), 'plaintext-v1')
    if result.get('prepared_version') and result.get('reply_text') is None:
        test.assertTrue(result.get('analysis_result', {}).get('raw_text'))
    else:
        test.assertIsInstance(result.get('reply_text'), str)
        test.assertTrue(result['reply_text'])
    return result


def stages(calls):
    return [call if isinstance(call, str) else call[0] for call in calls]


def assert_public_or_identity(test, invoke):
    """Legacy mixed tampering cases keep host ownership errors, not content gates."""
    try:
        result = invoke()
    except ValueError as exc:
        test.assertRegex(str(exc), r'Prepared (?:reception binding mismatch|customer context mismatch|saved state mismatch)|'
            r'Invalid prepared reception envelope|Unsupported prepared reception version|'
            r'Persisted (?:SOP|state) belongs to another|Stale through_seq|'
            r'Delivery (?:does not match|requires a formal)|requires (?:evidence-backed|completed first|a configured)|'
            r'Reply requires customer message|Reception requires original customer context')
        return None
    return assert_public_outcome(test, result)

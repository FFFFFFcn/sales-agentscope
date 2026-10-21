"""First-use product consultation, package selection and after-sales SOP."""
import copy
import re
from reply_guidance import has_package_duration_answer
from agentscope.sop import SOP, SOPPhase
from intake_sop import SOPDefinition, SALES_FIELDS, register_sop
from other_medication_sop import SOP_ID as MEDICATION_ID, medication_facts_key
from repurchase_sop import (RepurchaseState, RepurchaseStep, affirmative, merge_facts,
                            package_from, CATALOG, CATALOG_FACTS, SIGNAL_PROMPT,
                            ANALYSIS_PROMPT, project as base_project, actual_question,
                            response as base_response, chosen_package, ANSWER_STAGES,
                            catalog_answer_text, FIRST_PURCHASE_GIFT_INTRODUCTION,
                            package_label, package_quantity_text, bottle_quote_text, bottle_entry_text,
                            package_selected_this_turn,
                            body_requests_response as base_body_requests_response)

SOP_ID = 'first_use_recommendation'
ENTRY = 'https://m.xcjk.com/pages/prod/prod?prodid=274967&clientId=LSKV0E&m='
PRODUCT_IMAGE = 'https://example.com/henggu-product-placeholder.png'
SHIPPING_INFO_TEXT = '好的，按发货规则，下午6点前的订单当天安排发出。您可以在标邦云小程序右下角“我的”，进入“我的订单”查看物流。'
CATALOG_DATA = copy.deepcopy(CATALOG_FACTS)
CATALOG_DATA.update(entry=ENTRY, order_entry=ENTRY, product_image_url=PRODUCT_IMAGE)
FIRST_SIGNALS = '''recommendation_intent=客户明确希望介绍、推荐用药或了解本品；仅说没用过不代表请求推荐。
used_before对明确没用过本品输出declined，对用过输出answered；不能把目前没用任何药推定成没用过本品。
首诊采集结束且客户明确没用过本品时，SOP直接进入产品介绍和推荐流程；客户意图字段仍只按客户原话提取。
product_ack=客户对刚发送的产品介绍明确表示了解；suitability_inquiry=客户问自己能不能服用或是否适用；price_inquiry=客户询问价格；price_objection=客户明确认为价格贵或预算不足，不把“这个贵吗”当价格异议。
dosage_form_inquiry=客户本轮只问主药是口服、喝的、吃的还是外用、涂抹、贴敷的，如“是涂的吗还是吃的”“这个是口服的吗”。这是剂型和给药途径咨询，不提取suitability_inquiry；“我可以吃吗”“我这个病适合吗”才是个体适用性咨询。两类问题同轮明确提出时分别提取，value/evidence保留各自当前原话。赠品田七镇痛膏的剂型和用法仍提取gift_inquiry，不当作主药剂型。
usage_guide_inquiry=客户本轮问主药怎么吃、怎么喝、如何服用、用法用量或忌口，保留当前完整问题；“收到货怎么吃”属于用法咨询，不提取dosage_form_inquiry，也不据此提取已收货、已下单或已开始使用。
package_choice仅记录客户明确选购的套餐数量。“3个疗程多少钱”只提取price_inquiry完整原话；“三个疗程可以吃多久”只提取package_duration_inquiry完整原话。“太贵了，先用1个疗程”才提取package_choice=“1个疗程”；顾问推荐和咨询对象不算客户选择。
产品介绍或询问是否继续了解后的“好”只提取product_ack；客户明确同意选用已送达套餐才提取package_acceptance；完整报价后的“好”提取quote_confirmation。每轮按最近实际发送的正文和问题解释。
客户明确买好、收到货、已经开始使用及开始时间，直接采信原话提取相应字段，无需补充订单证明。
'''
REPLY_PROMPT = '''你是恒古骨伤愈合剂接待顾问，生成自然简短中文回复，只输出客户可见的纯文本正文，不输出JSON或内部字段。
流程以projection为准，商品事实以catalog及projection.package为准，单位为瓶。参考projection.response_text并结合接待建议自然组织回复，先回答客户当前问题；仅reply_guidance.fixed_body标记的原文逐字保留。
introduce_product介绍产品；explain_product承接客户咨询，介绍组方；offer_package按当前商品方案介绍，未满1个疗程按瓶装说，不把瓶数改成疗程；quote_package完整报当前数量、天数、金额及节省金额，小瓶装保留projection.response_text中的自然报价和按瓶确认问法。
send_entry保留catalog.entry完整入口及预约开方、选择套餐、填写信息地址、提交订单步骤。购买入口独占一行。shipping_info说明发货规则及小程序右下角“我的”进入“我的订单”查询物流。
send_usage_guide和answer_usage_guide必须逐字使用projection.response_text全文，包含收货提醒、服用方式及忌口，不压缩、不追加追问；已下单、已收货和询问用法都会触发。wait_receipt_feedback等待客户反馈；confirm_usage_start询问是否已开始；ask_usage_time询问实际开始时间。
客户明确说买好、收货、开始使用时直接承接。有question_target时只问该业务目标；为空时先回应当前问题，确有必要时围绕当轮诉求澄清一项，不推定购买或发送状态。
explain_product必须保留catalog.product_image_url占位图片链接及占位标识。不要暴露内部流程字段。
answer_gift_introduction逐字使用projection.response_text的首购赠品介绍全文，福利句为“这个赠送是咱们的优惠套餐专享福利哈”，不附加购买问题或链接。
'''


def eligible(projection):
    facts = projection.get('sales_facts', {})
    return (projection.get('phase') == 'completed'
            and projection.get('outcome') in ('complete', 'incomplete')
            and projection.get('control') not in ('pause', 'stop', 'handoff')
            and facts.get('used_before', {}).get('status') == 'declined'
            and affirmative(facts, 'recommendation_intent')
            and not any(affirmative(facts, k) for k in ('defer_purchase', 'safety_issue')))


class FirstUseState(RepurchaseState):
    product_introduced: bool = False
    product_explained: bool = False
    medication_consulted_key: str | None = None


class FirstUseStep(RepurchaseStep):
    state_type = FirstUseState
    default_bottles = 12
    requires_unused = True
    gift_introduction = FIRST_PURCHASE_GIFT_INTRODUCTION

    def __init__(self, payload):
        super().__init__(payload)
        self.name = 'first_use_purchase'

    def shipping_info_response(self):
        return SHIPPING_INFO_TEXT

    def apply(self, state):
        p = self.payload
        if p['action'] == 'delivered':
            return super().apply(state)
        if p['action'] != 'advance':
            return
        seed = p.get('inherited_projection')
        if seed and not state.sales_facts:
            state.sales_facts = copy.deepcopy(seed.get('sales_facts', {}))
            state.inherited_slots = copy.deepcopy(seed.get('slots', {}))
            if p.get('inherited_sop_id') == MEDICATION_ID and seed.get('product_introduced') is True:
                state.product_introduced = True
                state.medication_consulted_key = medication_facts_key(state.sales_facts)
        analysis = p.get('analysis') or {}
        updates = analysis.get('updates', [])
        new_name = next((u for u in updates if u['field'] == 'medication_name'
                         and u.get('source', 'current') == 'current'), None)
        if new_name and new_name.get('value') != state.sales_facts.get('medication_name', {}).get('value'):
            state.sales_facts.pop('medication_orthopedic', None)
        merge_facts(state.sales_facts, updates, p['binding'])
        current = {u['field']: u for u in updates if u.get('source', 'current') == 'current'}
        yes = lambda name: affirmative(current, name)
        control = analysis.get('control', 'continue')
        if control == 'handoff':
            state.control = 'handoff'
        elif control == 'resume':
            state.control = 'continue'
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
        state.pending_action = state.pending_question = None
        reference = self.restore_answer(state)
        if state.control in ('pause', 'stop', 'handoff'):
            state.stage = state.control
            return
        if affirmative(state.sales_facts, 'safety_issue'):
            state.stage = 'safety'
            return
        if self.usage_guide_request(state, current):
            return
        if self.efficacy_question(state, current):
            return
        if self.gift_question(state, current):
            return
        if self.dosage_form_question(state, current):
            return
        if self.catalog_question(state, current, reference):
            return
        if self.price_objection(state, current, reference):
            return
        self.advance_purchase(state, current)

    def advance_purchase(self, state, current):
        yes = lambda name: affirmative(current, name)
        if self.after_sales(state, current):
            return
        if affirmative(state.sales_facts, 'defer_purchase'):
            if yes('recommendation_intent') or yes('request_link') or yes('package_choice'):
                state.sales_facts.pop('defer_purchase', None)
            else:
                state.stage = 'deferred'
                return
        if (self.requires_unused and state.sales_facts.get('used_before', {}).get('status') != 'declined'):
            state.stage = 'inactive'
            return
        choice = current.get('package_choice')
        if choice and choice['status'] == 'answered':
            selected = package_from(choice['value'])
            if selected is None:
                state.package = None
                state.accepted_package = state.offered_package = state.quoted_package = state.link_package = None
                state.stage = 'clarify_package'
                self.pending(state, 'package_choice')
                return
            if state.package != selected:
                state.package = selected
                state.offered_package = state.quoted_package = state.link_package = None
            state.accepted_package = selected['id']
        if state.package and ((yes('package_acceptance') and state.offered_package == state.package['id'])
                              or (yes('quote_confirmation') and state.quoted_package == state.package['id'])):
            state.accepted_package = state.package['id']
        if yes('request_link') and not chosen_package(state):
            invalid = state.sales_facts.get('package_choice', {})
            if invalid.get('status') == 'answered' and package_from(invalid.get('value', '')) is None:
                state.stage = 'clarify_package'
                self.pending(state, 'package_choice')
            else:
                state.stage = 'send_general_entry'
                self.pending(state)
            return
        held_gift_action = ((self.payload.get('saved') or {}).get('projection', {}).get('stage')
                            == 'answer_gift_introduction')
        if held_gift_action and state.stage == 'send_general_entry' and not any(
                yes(name) for name in ('package_choice', 'package_acceptance', 'quote_confirmation',
                                      'price_inquiry', 'suitability_inquiry')):
            self.pending(state)
            return
        state.package = self.recommendation_package(state, current)
        package_id = state.package['id']
        if package_selected_this_turn(state, current):
            state.accepted_package = package_id
            state.stage = 'send_entry'
        elif yes('request_link'):
            state.stage = 'send_entry'
        elif yes('price_inquiry') or (choice and choice['status'] == 'answered') or (yes('package_acceptance') and state.offered_package == package_id):
            state.stage = 'quote_package'
        elif yes('suitability_inquiry'):
            state.stage = 'explain_product'
        elif held_gift_action and state.stage == 'send_entry':
            state.stage = 'send_entry'
        elif state.link_package == package_id:
            state.stage = 'wait_order'
        elif state.general_entry_delivered and not chosen_package(state):
            state.stage = 'wait_general_entry'
        elif not state.product_introduced:
            state.stage = 'introduce_product'
        elif state.quoted_package == package_id:
            state.stage = 'wait_quote_confirmation'
        else:
            state.stage = 'offer_package'
        target = {'introduce_product': 'product_ack', 'explain_product': 'package_acceptance',
                  'offer_package': 'package_acceptance', 'quote_package': 'quote_confirmation'}.get(state.stage)
        self.pending(state, target)


def response(state):
    p = state.package
    if state.stage == 'answer_gift_introduction':
        return FIRST_PURCHASE_GIFT_INTRODUCTION
    if state.stage == 'introduce_product':
        return ('给您介绍一下恒古骨伤愈合剂，这是一款骨伤科口服处方药，彝药组方，功能包括活血益气、补肝肾、接骨续筋、消肿止痛，促进骨折愈合。'
                '用于新鲜及陈旧骨折、股骨头坏死、骨关节病、腰椎间盘突出症。您可以先了解一下这个药。')
    if state.stage == 'explain_product':
        recommendation = (f"{p['courses']}个疗程、{p['bottles']}瓶的套餐"
                          if p['courses'] else package_label(p))
        return ('这个药由三七、红花、人参、黄芪、杜仲、鳖甲等九味药材配伍。'
                f'产品图片（占位）：{PRODUCT_IMAGE}\n购买方案可以先了解{recommendation}，您这次先选这个购买方案吗？')
    if state.stage == 'offer_package':
        subject = '套餐' if p['courses'] else '购买方案'
        return f"购买方案可以先了解{package_quantity_text(p)}，您这次先选这个{subject}吗？"
    if state.stage == 'quote_package':
        prefix = catalog_answer_text(state.answer_package, state.answer_topics)
        quote = (f"{p['courses']}个疗程是{p['days']}天，共{p['bottles']}瓶，套餐价{p['total']}元，省{p['saving']}元。您确认选这个套餐吗？"
                 if p['courses'] else bottle_quote_text(p))
        return (prefix + '\n' if prefix else '') + quote
    if state.stage == 'send_entry':
        prefix = catalog_answer_text(state.answer_package, state.answer_topics)
        if not p['courses']:
            return (prefix + '\n' if prefix else '') + bottle_entry_text(p)
        return (prefix + '\n' if prefix else '') + (f"您点这个链接进入下单：\n{ENTRY}\n点击预约开方，选择{package_label(p)}，核对{p['bottles']}瓶、{p['total']}元，"
                '填写信息和收货地址，提交订单。有不清楚的地方随时跟我说。')
    if state.stage == 'shipping_info':
        return SHIPPING_INFO_TEXT
    if state.stage == 'wait_quote_confirmation':
        return '您可以先考虑这个套餐，有不清楚的地方随时跟我说。'
    return base_response(state)


def project(run):
    result = base_project(run)
    state = run.steps[0]
    result.update(response_text=response(state), product_introduced=state.product_introduced,
                  medication_consulted_key=state.medication_consulted_key,
                  product_explained=state.product_explained,
                  order_status='reported' if affirmative(state.sales_facts, 'order_reported') else 'unknown',
                  payment_status='unknown', product_image_status='placeholder', product_image_url=PRODUCT_IMAGE)
    return result


def body_requests_response(projection):
    if projection.get('stage') == 'introduce_product':
        return False
    if projection.get('stage') == 'explain_product':
        return True
    return base_body_requests_response(projection)


def validate_reply(reply, projection, *, fixed_body=None):
    compact = re.sub(r'\s+', '', reply.text)
    p, stage = projection.get('package'), projection['stage']
    if stage == 'answer_gift_introduction' and (
            (fixed_body or reply.text) != FIRST_PURCHASE_GIFT_INTRODUCTION or reply.asked_target is not None):
        raise ValueError('First purchase gift answer must match configured text without a question')
    if p is not None and p not in CATALOG:
        raise ValueError('First use package violates catalog')
    required = []
    if stage in ('quote_package', 'send_entry'):
        required += [f"{p['total']}元"]
        if not has_package_duration_answer(projection):
            required += [f"{p['bottles']}瓶"]
    if stage == 'quote_package':
        required += [f"{p['saving']}元"]
        if not has_package_duration_answer(projection):
            required += [f"{p['days']}天"]
    if stage == 'send_entry':
        required += [ENTRY]
        if not has_package_duration_answer(projection):
            required += ['预约开方', '地址', '提交订单']
    if stage == 'send_general_entry':
        required += [ENTRY, '预约开方', '选择套餐', '地址', '提交订单']
    if stage == 'price_answer':
        required += [re.sub(r'\s+', '', projection['response_text'])]
    if stage == 'explain_product':
        required += [PRODUCT_IMAGE]
    if stage == 'shipping_info':
        required += ['6点', '我的订单']
    if stage in ('send_usage_guide', 'answer_usage_guide'):
        required += [re.sub(r'\s+', '', projection.get('usage_guide_text') or ''), '收到货']
    if any(token not in compact for token in required):
        raise ValueError('First use reply missing configured facts')
    allowed = {p[k] for p in CATALOG for k in ('unit_price', 'original_total', 'total', 'saving')} | {89}
    if stage == 'answer_gift_introduction':
        allowed.add(CATALOG_FACTS['first_purchase_gift']['value_yuan'])
    if any(float(n) not in allowed for n in re.findall(r'(\d+(?:\.\d+)?)元', compact)):
        raise ValueError('First use reply contains unsupported price')
    links = [link.rstrip('.,;:!?') for link in re.findall(r'''(?:https?://|#小程序://)[^\s，。；！？、（）()\[\]<>"'`*]+''', reply.text)]
    if ((stage in ('send_entry', 'send_general_entry') and links != [ENTRY])
            or (stage not in ('send_entry', 'send_general_entry')
                and (ENTRY in reply.text or '#小程序://' in reply.text))):
        raise ValueError('First use purchase entry violates configuration')


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [FirstUseStep(p)]), project,
             lambda *args: None, actual_question, fields=SALES_FIELDS, optional_fields=(),
             analysis_prompt=ANALYSIS_PROMPT + '\n' + FIRST_SIGNALS, reply_prompt=REPLY_PROMPT,
             body_requests_response=body_requests_response))

"""First-use product consultation, package selection and after-sales SOP."""
import copy
import re
from agentscope.sop import SOP, SOPPhase
from intake_sop import SOPDefinition, SALES_FIELDS, register_sop
from other_medication_sop import SOP_ID as MEDICATION_ID, medication_facts_key
from repurchase_sop import (RepurchaseState, RepurchaseStep, affirmative, merge_facts,
                            package_from, CATALOG, CATALOG_FACTS, SIGNAL_PROMPT,
                            ANALYSIS_PROMPT, project as base_project, actual_question,
                            response as base_response)

SOP_ID = 'first_use_recommendation'
ENTRY = '#小程序://标邦云/i2TXP0tLmavYcJI'
PRODUCT_IMAGE = 'https://example.com/henggu-product-placeholder.png'
CATALOG_DATA = copy.deepcopy(CATALOG_FACTS)
CATALOG_DATA.update(entry=ENTRY, order_entry=ENTRY, product_image_url=PRODUCT_IMAGE)
FIRST_SIGNALS = '''recommendation_intent=客户明确希望介绍、推荐用药或了解本品；仅说没用过不代表请求推荐。
used_before对明确没用过本品输出declined，对用过输出answered；不能把目前没用任何药推定成没用过本品。
product_ack=客户对刚发送的产品介绍明确表示了解；suitability_inquiry=客户问自己能不能服用或是否适用；price_inquiry=客户询问价格；price_objection=客户明确认为价格贵或预算不足，不把“这个贵吗”当价格异议。
package_choice仅记录客户明确选择或询价的套餐数量。“3个疗程多少钱”提取package_choice=“3个疗程”；“太贵了，先用1个疗程”提取1个疗程；顾问推荐不算客户选择。
产品介绍后的“好”只提取product_ack；套餐建议后的“好”提取package_acceptance；完整报价后的“好”提取quote_confirmation。每轮按最近实际发送的节点解释。
客户明确买好、收到货、已经开始使用及开始时间，直接采信原话提取相应字段，无需补充订单证明。
'''
REPLY_PROMPT = '''你是恒古骨伤愈合剂接待顾问，生成自然简短中文回复，提交{text,asked_target}。
流程以projection为准，商品事实以catalog及projection.package为准，单位为瓶。以projection.response_text组织回复，先回答客户当前问题。
introduce_product介绍产品；explain_product承接客户咨询，介绍组方；offer_package介绍3个疗程；quote_package完整报当前套餐数量、天数、金额及节省金额。
send_entry保留catalog.entry完整入口及预约开方、选择套餐、填写信息地址、提交订单步骤。购买入口独占一行。shipping_info说明发货规则及小程序右下角“我的”进入“我的订单”查询物流。
send_usage_guide必须原样包含projection.usage_guide_text全文及收货提醒；wait_receipt_feedback等待客户反馈；confirm_usage_start询问是否已开始；ask_usage_time询问实际开始时间。
客户明确说买好、收货、开始使用时直接承接。只问projection.question_target对应一个问题，asked_target为该目标或null；question_target=null不主动追问。
商品资料不支持的效果、个人适用结论、申请优惠及图片已发送状态不得编造。explain_product必须保留catalog.product_image_url占位图片链接及占位标识。不要暴露内部流程字段。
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
    default_bottles = 18
    requires_unused = True

    def __init__(self, payload):
        super().__init__(payload)
        self.name = 'first_use_purchase'

    def apply(self, state):
        p = self.payload
        if p['action'] == 'delivered':
            pending = copy.deepcopy(state.pending_action)
            super().apply(state)
            if pending:
                if pending['stage'] == 'introduce_product':
                    state.product_introduced = True
                if pending['stage'] == 'explain_product':
                    state.product_explained = True
            return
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
        if control == 'resume':
            state.control = 'continue'
        elif state.control not in ('pause', 'stop', 'handoff'):
            state.control = control
        state.pending_action = state.pending_question = None
        if state.control in ('pause', 'stop', 'handoff'):
            state.stage = state.control
            return
        if affirmative(state.sales_facts, 'safety_issue'):
            state.stage = 'safety'
            return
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
                state.stage = 'clarify_package'
                self.pending(state, 'package_choice')
                return
            if state.package != selected:
                state.package = selected
                state.accepted_package = selected['id']
                state.offered_package = state.quoted_package = state.link_package = None
        if state.package is None:
            state.package = copy.deepcopy(next(p for p in CATALOG if p['bottles'] == self.default_bottles))
        package_id = state.package['id']
        if yes('quote_confirmation') and state.quoted_package == package_id:
            state.stage = 'send_entry'
        elif yes('request_link'):
            state.stage = 'send_entry'
        elif state.link_package == package_id:
            state.stage = 'wait_order'
        elif yes('price_inquiry') or (choice and choice['status'] == 'answered') or (yes('package_acceptance') and state.offered_package == package_id):
            state.stage = 'quote_package'
        elif yes('suitability_inquiry'):
            state.stage = 'explain_product'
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
    if state.stage == 'introduce_product':
        return ('给您介绍一下恒古骨伤愈合剂，这是一款骨伤科口服处方药，彝药组方，功能包括活血益气、补肝肾、接骨续筋、消肿止痛，促进骨折愈合。'
                '用于新鲜及陈旧骨折、股骨头坏死、骨关节病、腰椎间盘突出症。您可以先了解一下这个药。')
    if state.stage == 'explain_product':
        return ('具体是否适合您，需要结合诊断和当前用药由开方医生判断。这个药由三七、红花、人参、黄芪、杜仲、鳖甲等九味药材配伍。'
                f'产品图片（占位）：{PRODUCT_IMAGE}\n购买方案可以先了解3个疗程、18瓶的套餐，您想先了解这个套餐吗？')
    if state.stage == 'offer_package':
        return f"购买方案可以先了解{p['courses']}个疗程，共{p['bottles']}瓶。具体服用方案按处方执行，您想了解这个套餐吗？"
    if state.stage == 'quote_package':
        return f"{p['courses']}个疗程是{p['days']}天，共{p['bottles']}瓶，套餐价{p['total']}元，省{p['saving']}元。您确认选这个套餐吗？"
    if state.stage == 'send_entry':
        return (f"您点这个链接进入下单：\n{ENTRY}\n点击预约开方，选择{p['courses']}个疗程套餐，核对{p['bottles']}瓶、{p['total']}元，"
                '填写信息和收货地址，提交订单。有不清楚的地方随时跟我说。')
    if state.stage == 'shipping_info':
        return ('好的，按发货规则，下午6点前的订单当天安排发出。您可以在标邦云小程序右下角“我的”，进入“我的订单”查看物流。')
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


def validate_reply(reply, projection):
    compact = re.sub(r'\s+', '', reply.text)
    p, stage = projection.get('package'), projection['stage']
    if p is not None and p not in CATALOG:
        raise ValueError('First use package violates catalog')
    required = []
    if stage in ('quote_package', 'send_entry'):
        required += [f"{p['bottles']}瓶", f"{p['total']}元"]
    if stage == 'quote_package':
        required += [f"{p['days']}天", f"{p['saving']}元"]
    if stage == 'send_entry':
        required += [ENTRY, '预约开方', '地址', '提交订单']
    if stage == 'explain_product':
        required += [PRODUCT_IMAGE]
    if stage == 'shipping_info':
        required += ['6点', '我的订单']
    if stage == 'send_usage_guide':
        required += [re.sub(r'\s+', '', projection.get('usage_guide_text') or ''), '收到货']
    if any(token not in compact for token in required):
        raise ValueError('First use reply missing configured facts')
    allowed = {p[k] for p in CATALOG for k in ('unit_price', 'original_total', 'total', 'saving')} | {89}
    if any(float(n) not in allowed for n in re.findall(r'(\d+(?:\.\d+)?)元', compact)):
        raise ValueError('First use reply contains unsupported price')
    links = [link.rstrip('.,;:!?') for link in re.findall(r'''#小程序://[^\s，。；！？、（）()\[\]<>"'`*]+''', reply.text)]
    if '#小程序://' in reply.text and (stage != 'send_entry' or links != [ENTRY]):
        raise ValueError('First use purchase entry violates configuration')


register_sop(SOP_ID, '1', SOPDefinition(lambda p: SOP(SOP_ID, [FirstUseStep(p)]), project,
             lambda *args: None, actual_question, fields=SALES_FIELDS, optional_fields=(),
             analysis_prompt=ANALYSIS_PROMPT + '\n' + FIRST_SIGNALS, reply_prompt=REPLY_PROMPT))

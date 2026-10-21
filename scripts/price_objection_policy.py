"""Owner-supplied price-objection dialogue, with catalog-bound commercial facts."""

PRICE_OBJECTION_STAGES = ('price_objection', 'discuss_budget', 'close_price_objection')
PRICE_OBJECTION_LEVELS = {stage: index for index, stage in enumerate(PRICE_OBJECTION_STAGES, 1)}

BUDGET_REPLY = ('明白，如果您觉得现在的疗程费用偏高，也可以选择短周期的基础套餐，'
                '降低首次投入，先做阶段性调理哈，先用1个疗程或者按瓶购买哦')
CLOSE_REPLY = ('我理解，每个人预算情况不一样。\n'
               '那咱们不急于选大套餐，您可以先保存产品相关信息，咨询医生后，如果后续有需要，'
               '随时再来找我，活动有优惠我也可以同步给您。\n'
               '平时生活多注意关节保暖，少负重，也能缓解筋骨疼痛。')


def value_reply(package, repeat_customer=False, original_unit_price=89, gift_value=48):
    """Derive the commercial comparison from the package being discussed."""
    gifts = package.get('gift_boxes', 0) if package else 0
    combined = ('，搭配赠的田七镇痛膏内服外用一起，减少单独购买贴膏的费用'
                if gifts else '')
    text = ('理解您的感受，确实一次性买会觉得贵，但用久平摊下来就还好了，关键是要用得好。\n'
            '但筋骨类问题属于慢性修复，不是单纯止痛，需要周期调理，恒古骨伤愈合剂是隔日服用，'
            f'实际服用频次低{combined}。这个是很适合您的调理方案的哈')
    if not package:
        return text
    benefit = '老用户的优惠套餐' if repeat_customer else '优惠套餐'
    subject = '套餐' if package.get('courses') else '购买方案'
    gift = (f'，还送了 {gifts} 盒{gift_value}元的田七镇痛膏' if gifts == 1 else
            f'，还送了 {gifts} 盒田七镇痛膏，每盒价值{gift_value}元' if gifts else '')
    return (text + f'\n\n我这边也是按照{benefit}给您的，相比单瓶原价 {original_unit_price} 元，'
            f'这个{subject}算下来每瓶 {package["unit_price"]} 元，已经比原价划算不少了'
            f'{gift}。已经是很优惠的哈')


PRICE_OBJECTION_REPLY_PROMPT = '''本轮是价格异议沟通，按projection.price_objection_step选择的一段回应，不把三段一次发完。
话术1先共情，再拆解价值；话术2说明一个疗程或按瓶购买可以降低投入；话术3尊重明确不买，体面结束。只说贵不能代替客户选小套餐、确认报价或索取入口。
projection.response_text是本段参考话术。套餐比较段适配完整上下文，不是固定句子：从projection.answer_package或projection.package读取当前讨论套餐，从catalog读取单瓶原价和赠品价值。核对本轮是首购还是复购、客户比较的是哪一个套餐，已换套餐就用新套餐。
不得把每瓶71元、赠1盒写死；无赠品的按瓶方案不说赠品，不说内外搭配或节省贴膏费用。赠品数量和价值按当前商品资料；89元是单瓶原价，不把原价说成当前按瓶购买的优惠价。只有本次确属复购才说老用户复购优惠，首购使用优惠套餐等符合上下文的表达。
保留当前这段的回应目的和主干，不重复已回答的无关信息，不增加套餐确认问题或购买链接。话术2只提出低投入选项，不替客户绑定一个疗程；话术3不再追问或劝购，也不声称已订阅通知或已安排跟进。
价格异议不证明个人适用性、实际疗效或用药决定，结合已有客户事实和医生建议表达，不新增疗效保证。此处允许按上下文组织表达，其他节点的逐字正文要求不适用于本段。'''

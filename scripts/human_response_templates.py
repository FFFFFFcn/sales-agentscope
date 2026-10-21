"""Owner-provided reply scripts, with commercial facts supplied by the catalog.

``source_text`` preserves the supplied 真人回答 cells.  ``body`` only replaces
commercial values with catalog tokens and separates the sample speaker turns.
This module does not decide customer state, package choice, or medical policy.
"""

from __future__ import annotations

from copy import deepcopy
from string import Formatter
from typing import Any, Mapping


SOURCE_RESPONSES = {
    'explore_needs': '你现在是最想调理好哪个问题呢，我帮你看看怎么来调理改善',
    'confirm_understanding': '你是在考虑什么呢，是担心花了钱却没有什么效果吗',
    'clarify_price_concern': '看你在考虑中，是觉得贵了吗',
    'recommend_package': ('结合你的情况，我是更建议您先用2个疗程的药来调理的，2 个疗程可以用24 天，有12 盒优惠套餐价 852 元，可以省 216 元\n'
                          '这个套餐也是适合：扭伤、轻症筋骨疼、骨折早期。坚持 24 天调理，优惠比单买划算很多呢。'),
    'purchase_entry': '好的，可以的，那我先发你链接，这款是需要预约开方的，你点进去后再选2个疗程的，预约开方直到提交订单，哪里不清楚可以跟我说哈',
    'efficacy_answer': ('实话跟您说哈，筋骨问题不是吃几天药就能彻底根治的。\n'
                        '这款药是治急固本，一方面帮助缓解疼痛肿胀，另一方面调理筋骨根基，改善局部循环，延缓病情发展。您吃了会有改善的'),
    'positive_feedback': '那太好了，说明这款对您的腰部问题挺对症的',
    'complaint': '非常理解您的心情，您先不要着急哈，您的情况我会反馈给主管，尽快给您一个满意的回复和处理方式哈，给您带来的不便真的很抱歉。稍等下，正在给您反馈处理中（转人工）',
    'other_medication': '您在吃什么药呢，一般需要错开时间吃就好哈，比如早上是吃高血压的药，那这个就可以午饭后半小时再吃哈，如果是需要同时吃不同的药，那也是建议要错开2个小时服用哈',
    'first_use_suitability': '咱们的骨伤愈合剂是一款口服中药，可以活血益气、补肝肾，帮助促进骨折愈合、改善骨关节不适，减轻疼痛。您的情况可以用的，会有帮助的哈',
    'price_objection': ('理解您的感受，确实一次性买会觉得贵，但用久平摊下来就还好了，关键是要用得好。\n'
                        '但筋骨类问题属于慢性修复，不是单纯止痛，需要周期调理，恒古骨伤愈合剂是隔日服用，实际服用频次低，搭配赠的田七镇痛膏内服外用一起，减少单独购买贴膏的费用。这个是很适合您发调理方案的哈'),
    'efficacy_time': ('多数人疼痛肿痛这类主观不适，部分人 1‑3 个疗程可以感受到改善；像骨折、骨修复，要看拍片复查结果。\n'
                      '每个人情况不一样，没有统一固定见效时间，我们不能给您绝对时间承诺，建议您用药过程观察自身感受，定期复诊。'),
    'two_course_price': '咱们2 个疗程是用24 天，有12 盒，优惠后的套餐价 852 元，原价 1068 元省，直接省 216 元，是给您按老客户的优惠价，我这边特别申请再赠送您1盒价值48元的田七镇痛膏哈，这个是外用的，可以贴在疼痛不舒服的地方，内服外贴，搭配一起比单用恢复更好些',
    'package_logic': ('1个疗程12天，2个疗程24天，3个疗程36天，一个月多点\n'
                      '3个疗程效果更好一一症状明显缓解\n'
                      '3+3个疗程不易复发一一症状基本消失，功能基本恢复!'),
    'product_advantages': ('恒古骨伤愈合剂的优势：\n'
                           '1个排名第一的骨伤口服中药\n'
                           '热销美国、土耳其、俄罗斯、中亚五国，在美国，该产品被誉为:一个有震撼力的产品!”让“无药可治"的股骨头坏死也能保髋\n'
                           '·可以缩短1半左右的骨折愈合时间.一种中国知名NBA球星骨伤术后唯一使用的中药\n'
                           '2天只须服用1次\n'
                           '疗效持久，喝1次管2天，减少关联用药副作用\n'
                           '3个疗程是保障\n'
                           '3个疗程效果更好一一症状明显缓解\n'
                           '3+3个疗程不易复发一一症状基本消失，功能基本恢复!\n'
                           '4个唯一治骨病\n'
                           '唯一治疗股骨头坏死的医保药物\n'
                           '唯一可以隔一天服用一次的中成药\n'
                           '唯一说明书明确写出四个骨病适应症的药物\n'
                           '唯一说明书明确可以促进骨折愈合的药物\n'
                           '5大“权威"推荐\n'
                           '药品最权威的推荐方法:指南、共识、路径、教材、标准共20余部推荐恒古骨伤愈合剂'),
    'product_intro': ('顾问：结合您刚才描述的身体情况，给您介绍恒古骨伤愈合剂，这是一款骨伤科口服处方药，彝药经典组方，主打活血益气、补肝肾、接骨续筋、消肿止痛，促进骨折愈合。\n'
                       '顾问：主要适合这些新鲜 / 陈旧骨折、腰椎间盘突出、骨关节病、股骨头坏死，也可以改善扭伤、劳损带来的筋骨疼痛不适的问题。您的情况也是符合的，知道吧\n'
                       '用户：我可以吃的是吧\n'
                       '顾问：是的哈，这个药的组方由三七、红花、人参、黄芪、杜仲、鳖甲等九味药材配伍，是通补结合的。\n'
                       '顾问：一方面活血化瘀、快速缓解肿痛；另一方面补肝肾、强筋骨，兼顾治标止痛和固本修复。更好的恢复身体\n'
                       '顾问：身体调理康复，按疗程来调理效果会更好，您的情况是属于调理前期，建议您拿3个疗程先来调理看看呢'),
    'two_course_recommendation': ('结合您目前属于轻症，疼痛时间不算久，推荐这款24 天 2 疗程基础套餐。\n'
                                '套餐包含：恒古骨伤愈合剂 12 瓶，活动赠送价值48元的田七镇痛膏 1 盒。内服调理筋骨，贴膏可以直接贴疼痛部位，内外搭配。\n'
                                '原价 1164 元，活动到手 852 元，直接节省 312 元。\n'
                                '这个套餐适合先做阶段性调理，观察身体改善情况。再做后续的调理巩固'),
    'three_course_recommendation': ('您属于陈旧骨伤、腰腿反复疼痛，容易反反复复，更建议做巩固调理，推荐您先用36天3个疗程巩固套餐。用完您会感觉症状明显改善，再做后续的调理巩固\n'
                                  '套餐包含：恒古骨伤愈合剂 36 瓶，活动赠送价值48元的田七镇痛膏 1 盒。内服调理筋骨，贴膏可以直接贴疼痛部位，内外搭配。\n'
                                  '原价 1602 元，活动到手1278 元，直接节省 324 元。'),
    'gift_intro': ('田七镇痛膏是咱们2个疗程套餐里送的一盒赠品，价值48元。它的作用是活血化瘀、祛风除湿、温经通络，哪酸哪疼（比如腰腿、肩臂、跌打损伤、风湿关节痛）不舒服时贴一贴舒缓，日常养护也方便。外贴患处，24~48小时换一次，用的是四面弹新工艺，皮肤敏感也能放心。\n\n'
                   '这个赠送是咱们会老客户复购的专享福利哈，骨伤愈合剂是内服，调理筋骨损伤；田七镇痛膏外用贴敷，缓解局部肿痛。\n'
                   '内服调养、外用舒缓，内外搭配，双管齐下，比单用一种效果更理想，现在套餐组合更划算。'),
    'preventive_care': ('咱们这款骨伤愈合剂的作用是活血益气、补肝肾，主要用于骨折、骨关节损伤这类筋骨问题，帮助促进骨折愈合、改善骨关节不适。\n'
                        '针对的是筋骨损伤带来的气血不足，可以活血益气的成分，适当增强体质，但不是普通人用来提升整体体质、强身健体的哈。'),
    'price_overview': ('咱们的骨伤愈合剂是有不同档位的价格哈，单瓶购买和优惠疗程套餐购买都有\n'
                       '单瓶是89元，1个疗程优惠价456元，2个两个疗程优惠价852元，3个疗程优惠价1278元'),
}

# These cells were in 表达示例, with no corresponding 真人回答.  They remain
# source material; they do not create additional fixed replies or decisions.
EMPTY_RESPONSE_ROWS = (
    '但恢复时间说不准的，病程时间越久，调理周期就会拉长，每个人身体反应不一样，效果存在个体差异。早点调理肯定会更好的',
    '坚持按疗程调理效果才稳定，很多客户症状缓解后中断服用很容易反复。',
    '按照您现在的情况，不少同类型患者朋友会继续选择24 天 2 疗程标准套餐来继续巩固，坚持下来调理效果也会更稳定，边调边补，也会更好。您看可以吧',
    '我这边也是按照老用户的优惠套餐给您的，相比单买一瓶 89 元，这个套餐算下来每瓶 71 元，已经比单买划算不少了，还送了 1 盒48元的田七镇痛膏。已经是很优惠的哈',
)


def _template(scene_id: str, *, body: str | None = None,
              body_requests_response: bool = False, allow_hook: bool = True,
              source_id: str | None = None, **metadata: Any) -> dict[str, Any]:
    source_id = source_id or scene_id
    return dict(body=SOURCE_RESPONSES[source_id] if body is None else body,
                source_text=SOURCE_RESPONSES[source_id], source_id=source_id,
                body_requests_response=body_requests_response,
                allow_hook=allow_hook, **metadata)


TEMPLATES = {
    'explore_needs': _template('explore_needs', body_requests_response=True),
    'confirm_understanding': _template('confirm_understanding', body_requests_response=True),
    'clarify_price_concern': _template('clarify_price_concern', body_requests_response=True),
    'recommend_package': _template('recommend_package', body=(
        '结合你的情况，我是更建议您先用{courses}个疗程的药来调理的，{courses} 个疗程可以用{days} 天，有{bottles} 瓶优惠套餐价 {total} 元，可以省 {saving} 元\n'
        '这个套餐也是适合：扭伤、轻症筋骨疼、骨折早期。坚持 {days} 天调理，优惠比单买划算很多呢。')),
    'purchase_entry': _template('purchase_entry', body=(
        '好的，可以的，那我先发你链接，这款是需要预约开方的，你点进去后再选{package_choice}的，预约开方直到提交订单，哪里不清楚可以跟我说哈\n{entry}'),
        body_requests_response=True, allow_hook=False),
    'efficacy_answer': _template('efficacy_answer'),
    'positive_feedback': _template('positive_feedback'),
    'complaint': _template('complaint', body='', allow_hook=False, existing_sop=True, active=False),
    'other_medication': _template('other_medication', body_requests_response=True),
    'first_use_suitability': _template('first_use_suitability'),
    'price_objection': _template('price_objection', body=SOURCE_RESPONSES['price_objection'].replace('田七镇痛膏', '{gift_name}')),
    'efficacy_time': _template('efficacy_time'),
    'two_course_price': _template('two_course_price', body=(
        '咱们{courses} 个疗程是用{days} 天，有{bottles} 瓶，优惠后的套餐价 {total} 元，原价 {original_total} 元省，直接省 {saving} 元，是给您按老客户的优惠价，我这边特别申请再赠送您{gift_boxes}盒价值{gift_value}元的{gift_name}哈，这个是外用的，可以贴在疼痛不舒服的地方，内服外贴，搭配一起比单用恢复更好些')),
    'package_logic': _template('package_logic', body=(
        '1个疗程{course1_days}天，2个疗程{course2_days}天，3个疗程{course3_days}天，一个月多点\n'
        '3个疗程效果更好一一症状明显缓解\n'
        '3+3个疗程不易复发一一症状基本消失，功能基本恢复!')),
    'product_advantages': _template('product_advantages'),
    'product_intro': _template('product_intro', body='\n'.join(
        line.removeprefix('顾问：') for line in SOURCE_RESPONSES['product_intro'].splitlines()[:2]),
        body_requests_response=True, source_turns=(0, 1)),
    'product_intro_confirmation': _template('product_intro_confirmation', source_id='product_intro',
        body=SOURCE_RESPONSES['product_intro'].splitlines()[3].removeprefix('顾问：').removeprefix('是的哈，'),
        source_turns=(3,), contextual_opening=True),
    'product_explanation': _template('product_explanation', source_id='product_intro',
        body=SOURCE_RESPONSES['product_intro'].splitlines()[4].removeprefix('顾问：'), source_turns=(4,)),
    'product_intro_recommendation': _template('product_intro_recommendation', source_id='product_intro', body=(
        '身体调理康复，按疗程来调理效果会更好，您的情况是属于调理前期，建议您拿{package_choice}先来调理看看呢'), source_turns=(5,)),
    'two_course_recommendation': _template('two_course_recommendation', body=(
        '结合您目前属于轻症，疼痛时间不算久，推荐这款{days} 天 {courses} 疗程基础套餐。\n'
        '套餐包含：恒古骨伤愈合剂 {bottles} 瓶，活动赠送价值{gift_value}元的{gift_name} {gift_boxes} 盒。内服调理筋骨，贴膏可以直接贴疼痛部位，内外搭配。\n'
        '原价 {original_total} 元，活动到手 {total} 元，直接节省 {saving} 元。\n'
        '这个套餐适合先做阶段性调理，观察身体改善情况。再做后续的调理巩固')),
    'three_course_recommendation': _template('three_course_recommendation', body=(
        '您属于陈旧骨伤、腰腿反复疼痛，容易反反复复，更建议做巩固调理，推荐您先用{days}天{courses}个疗程巩固套餐。用完您会感觉症状明显改善，再做后续的调理巩固\n'
        '套餐包含：恒古骨伤愈合剂 {bottles} 瓶，活动赠送价值{gift_value}元的{gift_name} {gift_boxes} 盒。内服调理筋骨，贴膏可以直接贴疼痛部位，内外搭配。\n'
        '原价 {original_total} 元，活动到手{total} 元，直接节省 {saving} 元。'), default_courses=3),
    'gift_intro': _template('gift_intro', body=SOURCE_RESPONSES['gift_intro'].replace(
        '田七镇痛膏', '{gift_name}').replace('2个疗程', '{courses}个疗程').replace(
        '一盒赠品', '{gift_boxes_cn}盒赠品').replace('48元', '{gift_value}元')),
    'preventive_care': _template('preventive_care'),
    'price_overview': _template('price_overview', body=(
        '咱们的骨伤愈合剂是有不同档位的价格哈，单瓶购买和优惠疗程套餐购买都有\n'
        '单瓶是{single_total}元，1个疗程优惠价{course1_total}元，2个两个疗程优惠价{course2_total}元，3个疗程优惠价{course3_total}元')),
}


def scene_metadata(scene_id: str) -> dict[str, Any]:
    """Return a copy so callers cannot mutate the shared owner scripts."""
    return deepcopy(TEMPLATES[scene_id])


def _number(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _package_for_courses(packages: list[Mapping[str, Any]], courses: int) -> Mapping[str, Any]:
    return next((item for item in packages if item.get('courses') == courses), {})


def _catalog_values(catalog: Mapping[str, Any] | None,
                    package: Mapping[str, Any] | None,
                    template: Mapping[str, Any], entry: str | None) -> dict[str, str]:
    catalog = catalog or {}
    packages = list(catalog.get('packages') or [])
    if package is None:
        package = _package_for_courses(packages, template.get('default_courses', 2))
    elif packages:
        # Resolve stale projected values against the supplied current catalog.
        package = next((item for item in packages
                        if item.get('id') == package.get('id')), None) or next(
            (item for item in packages if item.get('bottles') == package.get('bottles')), {})
    else:
        package = {}
    gift = catalog.get('repurchase_gift') or {}
    values = {key: _number(value) for key, value in package.items() if value is not None}
    if package.get('courses'):
        values['package_choice'] = f"{_number(package['courses'])}个疗程"
    elif package.get('bottles'):
        values['package_choice'] = f"{_number(package['bottles'])}瓶"
    if package.get('original_total') is None and package.get('bottles') is not None and catalog.get('original_unit_price') is not None:
        values['original_total'] = _number(package['bottles'] * catalog['original_unit_price'])
    if package.get('saving') is None and 'original_total' in values and package.get('total') is not None:
        values['saving'] = _number(float(values['original_total']) - package['total'])
    values.update({key: str(value) for key, value in (
        ('specification', catalog.get('specification')),
        ('original_unit_price', catalog.get('original_unit_price')),
        ('gift_name', gift.get('name')), ('gift_value', gift.get('value_yuan')),
        ('entry', entry if entry is not None else catalog.get('entry')),
    ) if value is not None})
    if package.get('gift_boxes') is not None:
        count = package['gift_boxes']
        values['gift_boxes_cn'] = {0: '零', 1: '一', 2: '两', 3: '三'}.get(count, _number(count))
    single = next((item for item in packages if item.get('bottles') == 1), {})
    if single.get('total') is not None:
        values['single_total'] = _number(single['total'])
    for courses in (1, 2, 3):
        course_package = _package_for_courses(packages, courses)
        for key in ('total', 'days'):
            if course_package.get(key) is not None:
                values[f'course{courses}_{key}'] = _number(course_package[key])
    return values


def render_human_response(scene_id: str, package: Mapping[str, Any] | None = None,
                          catalog: Mapping[str, Any] | None = None,
                          entry: str | None = None) -> str:
    """Render only owner text and supplied catalog facts; never choose a policy.

    The inactive complaint entry is retained for source accounting.  Current
    complaint SOP remains responsible for its customer-visible response.
    """
    template = TEMPLATES[scene_id]
    if template.get('existing_sop') or template.get('active') is False:
        return ''
    body = template['body']
    fields = {field for _, field, _, _ in Formatter().parse(body) if field}
    if not fields:
        return body
    values = _catalog_values(catalog, package, template, entry)
    missing = fields - values.keys()
    if missing:
        raise ValueError(f"catalog facts missing for {scene_id}: {', '.join(sorted(missing))}")
    return body.format_map(values).strip()

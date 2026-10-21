"""Select a catalog package from customer-reported recommendation facts."""

from copy import deepcopy
from collections.abc import Iterable, Mapping
from typing import Any


RECOMMENDATION_FIELDS = ('reported_recurrence', 'reported_old_injury')

RECOMMENDATION_ANALYSIS_PROMPT = '''套餐推荐补充事实，只从客户本人已表达的内容识别以下字段。
reported_recurrence=客户明确表示同一问题反复发作、复发，或缓解后再次出现。轻微但反复仍提取该事实。
reported_old_injury=客户明确把本次问题表述为陈旧骨伤、旧伤，或明确转述陈旧骨伤的诊断。
两字段均使用现有updates结构。明确肯定用status=answered；明确否定或更正用declined；不确定用unknown；拒绝回答用refused。没有提到就不补字段，不为套餐选档增加追问。
value和evidence都必须逐字复制客户连续原话，不能改写为分类结论；field和status承载分类，保留原有source规则。允许从prior_messages中role=user的原文补充，当前更正优先于历史。
顾问推荐、商品介绍、假设、引用的示例、替别人咨询都不是客户本人情况。只说“疼了一个月”、既往买过药或以前扭伤过，均不能据此推定反复或陈旧；不按病程长短设置阈值。不能从未提及推定明确否定。
这两个字段只提供套餐推荐依据，不填写或更改package_choice、package_acceptance、quote_confirmation；客户已明确选择的数量由现有选择流程处理。'''


def recommendation_basis(sales_facts: Mapping[str, Any] | None) -> dict[str, Any]:
    """Keep the structured facts used for the recommendation, without mutation."""
    facts = sales_facts or {}
    matched_fields = [
        field for field in RECOMMENDATION_FIELDS
        if isinstance(facts.get(field), Mapping)
        and facts[field].get('status') == 'answered'
    ]
    return {
        'courses': 3 if matched_fields else 2,
        'matched_fields': matched_fields,
        'evidence': [
            {**deepcopy(dict(facts[field])), 'field': field}
            for field in matched_fields
        ],
    }


def recommended_package(
    sales_facts: Mapping[str, Any] | None,
    packages: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Copy the recommended catalog item; callers retain explicit customer choices."""
    courses = recommendation_basis(sales_facts)['courses']
    for package in packages:
        if package.get('courses') == courses:
            return deepcopy(dict(package))
    raise ValueError(f'Catalog has no package for the recommended {courses} courses')

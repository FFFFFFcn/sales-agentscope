"""Dialogue-only doctor referral when the customer explicitly does not know their diagnosis."""
from agentscope.sop import SOP
from intake_sop import SOPDefinition, register_sop, FIELDS, OPTIONAL, SALES_FIELDS
from internet_hospital_sop import (ReferralStep, project as referral_project, settled, actual_question,
                                   validate_reply, REPLY_PROMPT, SIGNALS as REFERRAL_SIGNALS,
                                   INTRO, ARCHIVE, BOOKED, CONSULTATION_ENTRY, body_requests_response)

SOP_ID = 'consultation_unknown_diagnosis'
SIGNALS = '''diagnosis_unknown为客户本人明确不知道自己的诊断/疾病的分流信号。客户明确说“不知道是什么病”“没检查过，不清楚是什么问题”时answered，同时diagnosis为unknown。仅未检查/未确诊但没有表达不知道疾病、仅描述疼痛等症状、疑似某病、假设、替别人问、diagnosis缺失时不触发此信号，可不输出或输出declined。明确拒绝回答诊断时diagnosis=refused，diagnosis_unknown不输出或refused，不能将拒答标为declined或unknown。不能把“没有疾病”“没有确诊”自动当作不知道疾病。
客户单独回答“不知道/不清楚”，仅当最近实际发送的问题在询问diagnosis时才提取diagnosis_unknown；其他问题的短答不能触发。必须同时输出diagnosis和diagnosis_unknown，两项value/evidence引用同一段完整连续客户原话，保留本人归属与限定。diagnosis_unknown遇纯“不知道”等短答时可为unknown，仍表示客户明确不知道诊断。客户纠正诊断时同步更新此信号，明确知道疾病时declined。
本SOP在first_consultation收到上述明确表述时立即分流，无需等其余采集问题结束。后续同意、医生介绍确认、资料填完分别按最近已发送的步骤解释，不得用一个“好的”跨多个步骤。'''
SIGNALS += '''
diagnosis_unknown的status描述“是否明确满足本人未知诊断这个分流条件”，不描述诊断是否已知：本人明确不知道是什么病时，diagnosis.status=unknown，diagnosis_unknown.status=answered；不能因诊断未知把长句的分流信号标为unknown。事实明确不满足条件时，分流信号declined；归属不明、假设和转述时不输出；明确拒答用refused或不输出。
例：“我不知道自己是什么病，就是膝盖疼。”保留完整同段原话，diagnosis=unknown，diagnosis_unknown=answered。
例：“没检查过，不清楚是什么问题。”diagnosis=unknown，diagnosis_unknown=answered。
例：“我妈妈不知道是什么病。”是他人情况，diagnosis_unknown不输出，不得answered。
例：intake_state为空且本轮只有“不知道”，没有实际诊断问题，diagnosis_unknown=declined或不输出，不得自行认定在回答诊断。
例：“没有确诊。”只有确诊状态，diagnosis_unknown=declined或不输出。
'''
SHORT_UNKNOWN = {'不知道', '不清楚', '记不清', '记不得', '不记得', '忘了', '没印象', '不了解'}
ANALYSIS_PROMPT = '''只分析客户事实，不回复客户。只输出allowed_fields，每字段最多一项。
正常仅提取new_customer_message本轮有效信息，source=current；value必须是evidence连续原话，evidence必须是本轮连续原话，不能改写或补全。已存事实不必再次输出。尤其本轮仅表示同意/了解/填完时，不重复输出历史diagnosis或diagnosis_unknown。如需补充历史，仅从prior_messages的role=user原文提取，source=prior:索引，不得将历史原文标为current。
control仅按本轮，continue时control_evidence=null，其他值的control_evidence须为本轮原话。optional_question=null。
''' + REFERRAL_SIGNALS + '\n' + SIGNALS
OFFER = '您还不清楚具体是什么问题，建议先让医生结合您的情况做个评估。我这边帮您对接医助，可以吗？'


def eligible(projection):
    diagnosis = projection.get('slots', {}).get('diagnosis', {})
    signal = projection.get('sales_facts', {}).get('diagnosis_unknown', {})
    evidence = diagnosis.get('evidence') or ''
    value = diagnosis.get('value') or ''
    short = value.strip(' \t\r\n，,。.!！?？') in SHORT_UNKNOWN
    if short and projection.get('asked', [])[-1:] != ['diagnosis']:
        return False
    return (projection.get('control') not in ('pause', 'stop', 'handoff')
            and diagnosis.get('status') == 'unknown'
            and (signal.get('status') == 'answered' or (short and signal.get('status') == 'unknown'))
            and bool(evidence) and bool(value) and value in evidence
            and signal.get('evidence') == evidence
            and bool(signal.get('value')) and signal['value'] in evidence)


def project(run):
    projection = referral_project(run)
    if projection['stage'] == 'offer_referral':
        projection['response_text'] = OFFER
    return projection


register_sop(SOP_ID, '1', SOPDefinition(
    lambda p: SOP(SOP_ID, [ReferralStep(p)]), project, settled, actual_question,
    fields=FIELDS + OPTIONAL + SALES_FIELDS, optional_fields=(),
    analysis_prompt=ANALYSIS_PROMPT, reply_prompt=REPLY_PROMPT,
    body_requests_response=body_requests_response))

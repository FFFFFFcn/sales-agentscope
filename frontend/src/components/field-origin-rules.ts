/** User-facing display rules for the fields annotated in the sales workbench. */
export const fieldOriginRules:Record<string,string>={
 'organization.enterprise.name':'展示当前员工所属企业的名称；未读取到企业信息时提示待读取。',
 'organization.employee.name':'展示当前登录员工的姓名；未读取到员工信息时提示待读取。',
 'customers[].display_name':'使用客户列表返回的展示名称，不在页面重新拼接姓名。',
 'customers[].last_message.sent_at':'取客户列表中最近一条消息的发送时间，按北京时间显示小时和分钟；没有消息时留空。',
 'customers[].current_stage':'将客户当前阶段编码转换为关注、兴趣、认可、意向或成交期；没有有效阶段时不显示阶段标签。',
 'customers[].last_message.preview':'展示客户列表返回的最近消息摘要；没有消息摘要时显示“等待开始会话”。',
 'panel.customer.name / display_name':'优先使用客户姓名，缺少姓名时使用展示名称；两者都没有时显示占位提示。',
 'panel.orders.length':'按当前客户返回的订单条数显示；没有订单列表时显示 0 张。',
 'messages.conversation_id':'显示当前客户绑定的业务会话编号；会话尚未读取完成时显示读取状态。',
 'messages.reception_mode':'业务会话为 ai 时显示“AI 接待”，为 human 时显示“人工接待”。',
 'messages.items[].content / message_type':'文本消息展示正文；图片等媒体消息在工作台显示查看提示，内容需到业务渠道查看。',
 'messages.items[].sent_at':'取消息发送时间，转换为北京时间的年月日和时分秒；缺少时间时提示待补充。',
 'messages.items[].role':'将消息发送角色转换为客户、销售回复或 AI 回复。',
 'panel.customer.gender':'业务值为 0 显示“女”，为 1 显示“男”；未提供时不展示性别。',
 'panel.customer.age':'直接展示客户年龄并加“岁”；未提供时不展示年龄。',
 'panel.customer.mobile':'直接展示客户电话；未提供时不展示电话。',
 'panel.customer.diseases[]':'逐项展示客户资料中已记录的疾病名称。',
 'panel.customer.business_diseases[]':'逐项展示业务客户资料中已保存的疾病名称。',
 'panel.customer.manual_diseases[]':'逐项展示销售已保存的客户疾病名称。',
 'panel.customer.conversation_diseases[]':'逐项展示对话识别的疾病名称。',
 'panel.customer.diseases':'没有已记录的疾病名称时显示“待补充”。',
 'panel.customer.display_diseases[]':'合并展示目标商品、手动添加和对话识别的疾病名，同名去重。',
 'panel.customer.display_diseases':'业务 API 没有返回可展示疾病时显示“待补充”。',
 'panel.customer.disease_details[]':'展示疾病名称及来源；target 为目标关联，business 为业务客户记录，conversation 为已提交的客户本人自述，manual 为销售手动添加，合并去重；目标关联不表示客户确诊。',
 'panel.customer.target_diseases_status':'configured 表示已配置目标关联疾病，not_configured 表示上游明确返回空数组，unavailable 表示关联字段未返回，不能推断为无关联。',
 'panel.customer.target_diseases[]':'逐项展示当前目标关联的疾病名称。',
 'panel.customer.target_diseases':'当前目标没有关联疾病时显示“待补充”。',
 'panel.customer.user_source / acquisition_source':'优先取用户来源，缺少时取获客来源；已识别的来源编码转换为业务名称，其余保留原值。',
 'panel.customer.created_at':'取客户创建时间，按北京时间显示日期；缺少时间时显示“待补充”。',
 'panel.profile.initial_stage':'展示当前画像保存的初始阶段，并将阶段编码转换为中文层级；无有效阶段时显示“—”。',
 'panel.profile.current_stage':'展示当前画像保存的阶段，并将阶段编码转换为中文层级；无有效阶段时显示“待接待”。',
 'panel.profile.current_stage（推导）':'根据当前画像阶段显示下一层级；尚无阶段或已到成交期时显示“—”。',
 'analysis.pending / dynamics.analysis_status / analysis_revision':'结合分析进度、待提交任务及业务分析版本判断当前状态；已有可用内容时保留，无可用内容时提示“实时分析中...”。',
 'panel.dynamics.current_round_score':'展示已确认分析的规则评分；新评分确认前保留原值。',
 'panel.target.products.length':'统计当前复购目标包含的商品条数；没有复购目标时显示 0。',
 'panel.target.products[].name':'直接展示当前复购目标中该商品的名称。',
 'panel.target.products[].specification':'直接展示当前复购目标中该商品的规格。',
 'panel.product_usage[].used_days':'按该商品最新可核实订单的收货日期，计算至今天已使用的自然日天数；缺少有效收货时间时提示待了解。',
 'panel.customer_usage_max.used_days':'在已算出使用天数的目标商品中取最大值；全部无法计算时提示待了解。',
 'panel.dynamics.customer_states[]':'展示当前有效业务分析返回的客户状态；没有可用状态时不显示额外状态标签。',
 'panel.dynamics.concern.description':'展示对应客户和商品最近可用的顾虑；新结果到达前保留原内容，无可用顾虑内容时显示“实时分析中...”。',
 'panel.dynamics.intent':'展示对应客户和商品最近可用的意图；新结果到达前保留原内容，无可用意图内容时显示“实时分析中...”。',
 'panel.dynamics.ai_action_suggestion':'展示对应客户和商品最近可用的销售动作建议；新结果到达前保留原内容，无可用数据时显示“实时分析中...”。',
 'panel.dynamics.purchase_intent_score':'展示最近可用的 0–100 分购买意向指数；新结果到达前保留原值，已完成分析且分值为空时显示“未评分”，尚无结果时显示“实时分析中...”。',
 'panel.dynamics.predicted_repurchase_rate':'展示与购买意向度同步的最近可用分值；新结果到达前保留原值，已完成分析且分值为空时显示“未评分”，尚无结果时显示“实时分析中...”。',
 'messages.items[].content（最近一条 AI 回复）':'从当前业务会话中选取最近一条文本 AI 回复；尚无已发送回复时显示提示文案。',
 'panel.orders[].order_status':'展示订单返回的原始业务状态；未提供时显示“待补充”。',
 'panel.orders[].order_id':'展示订单编号；未提供时显示“待补充”。',
 'panel.orders[].source_scope':'将已识别的数据范围转换为业务名称，其余保留原值；缺少时显示“待补充”。',
 'panel.orders[].paid_at':'将订单支付时间转换为北京时间的年月日和时分秒；缺少时显示“待补充”。',
 'frontend.target_order_usage':'从业务订单中按 product_id 匹配复购目标商品，排除退款和取消订单，按支付时间取最新一单；使用本机当前时间减去该订单收货时间，按24小时向上取整。收货时间缺失或异常时不生成使用天数。',
 'panel.orders[].received_at':'将订单收货时间转换为北京时间的年月日和时分秒；缺少时显示“待补充”。',
 'panel.orders[].products[].name':'展示订单商品明细中的商品名称；缺少时显示“待补充”。',
 'panel.orders[].products[].specification':'展示订单商品明细中的规格；没有规格时不显示。',
 'panel.orders[].products[].quantity':'展示订单商品明细中的数量；小数末尾多余的 0 会省略。',
};

/** Cardinality describes one displayed value, rather than the number of API rows. */
export function fieldValueCardinality(path:string):string{
 if(path==='panel.customer.diseases'||path==='panel.customer.display_diseases'||
    path==='panel.customer.target_diseases'||path==='panel.dynamics.customer_states[]')
  return '多值（可返回多项，页面逐项或合并展示）';
 if(path==='panel.customer.name / display_name'||
    path==='panel.customer.user_source / acquisition_source')
  return '单值（从多个来源字段中择一）';
 if(path==='analysis.pending / dynamics.analysis_status / analysis_revision')
  return '单值（由多个状态字段共同判断）';
 if(path==='messages.items[].content / message_type')
  return '单值（每条消息一项，按消息类型展示）';
 if(path.includes('[]'))return '单值（列表中的每条记录各有一项）';
 return '单值（当前对象对应一项）';
}

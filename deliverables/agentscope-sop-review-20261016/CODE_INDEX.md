# 核心代码索引

行号对应本包源码。

## scripts/consultation_purchase_sop.py

- `eligible`：第 24 行
- `PurchaseState`：第 42 行
- `PurchaseStep`：第 47 行
- `response`：第 132 行
- `project`：第 155 行
- `validate_reply`：第 164 行

## scripts/conversation_policy.py

- `natural_acknowledgement`：第 8 行
- `natural_turn`：第 34 行
- `held_question`：第 45 行
- `merge_held_facts`：第 63 行
- `restore_intake_question`：第 94 行
- `replay_held_facts`：第 104 行

## scripts/first_use_sop.py

- `eligible`：第 34 行
- `FirstUseState`：第 44 行
- `FirstUseStep`：第 50 行
- `response`：第 146 行
- `project`：第 168 行
- `validate_reply`：第 179 行

## scripts/intake_sop.py

- `WelcomeState`：第 38 行
- `IntakeState`：第 43 行
- `WelcomeReceiptStep`：第 56 行
- `IntakeStep`：第 78 行
- `SOPDefinition`：第 229 行
- `intake_state`：第 243 行
- `intake_project`：第 247 行
- `intake_update_settled`：第 262 行
- `intake_set_actual_question`：第 269 行
- `register_sop`：第 277 行
- `first_consultation`：第 286 行
- `advance`：第 295 行
- `main`：第 348 行

## scripts/internet_hospital_sop.py

- `eligible`：第 23 行
- `ReferralState`：第 33 行
- `ReferralStep`：第 46 行
- `project`：第 120 行
- `actual_question`：第 133 行
- `settled`：第 139 行
- `validate_reply`：第 144 行

## scripts/negative_feedback_sop.py

- `affirmative`：第 40 行
- `eligible`：第 44 行
- `can_enter`：第 50 行
- `ConsultationState`：第 57 行
- `ConsultationStep`：第 72 行
- `archive_missing`：第 200 行
- `response`：第 208 行
- `project`：第 240 行
- `actual_question`：第 256 行
- `validate_reply`：第 265 行

## scripts/other_medication_sop.py

- `yes`：第 26 行
- `eligible`：第 30 行
- `MedicationState`：第 37 行
- `medication_facts_key`：第 49 行
- `medication_key`：第 55 行
- `purchase_requested`：第 59 行
- `MedicationStep`：第 68 行
- `project`：第 145 行
- `actual_question`：第 159 行
- `validate_reply`：第 168 行

## scripts/preventive_care_sop.py

- `grounded`：第 21 行
- `no_discomfort`：第 26 行
- `eligible`：第 33 行
- `reassessment_requested`：第 40 行
- `PreventiveState`：第 48 行
- `PreventiveStep`：第 54 行
- `project`：第 152 行
- `validate_reply`：第 174 行

## scripts/reception_agent.py

- `StrictModel`：第 61 行
- `Update`：第 65 行
- `Analysis`：第 82 行
- `Reply`：第 91 行
- `NaturalReply`：第 107 行
- `quote`：第 144 行
- `validate_analysis`：第 149 行
- `validate_envelope`：第 208 行
- `api_key`：第 244 行
- `schema_for`：第 255 行
- `analysis_control_policy`：第 294 行
- `native_runner`：第 310 行
- `canonical_hash`：第 333 行
- `customer_context`：第 339 行
- `validate_transition`：第 351 行
- `negative_transition_eligible`：第 410 行
- `transition_after_intake`：第 422 行
- `validate_prepared`：第 491 行
- `handle`：第 547 行
- `validate_purchase_reply`：第 699 行
- `main`：第 735 行

## scripts/reception_diagnostics.py

- `AnalysisValidationError`：第 20 行
- `Trace`：第 28 行
- `DiagnosticMiddleware`：第 160 行

## scripts/repurchase_sop.py

- `affirmative`：第 62 行
- `unfavorable_feedback`：第 66 行
- `eligible`：第 74 行
- `package_from`：第 84 行
- `merge_facts`：第 106 行
- `RepurchaseState`：第 121 行
- `RepurchaseStep`：第 144 行
- `response`：第 353 行
- `project`：第 400 行
- `actual_question`：第 416 行

## scripts/unknown_diagnosis_sop.py

- `eligible`：第 28 行
- `project`：第 44 行

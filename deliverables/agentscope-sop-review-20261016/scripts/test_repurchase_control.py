"""Current-turn control regression, including the installed native structured tool."""
import asyncio
import copy
import unittest
from agentscope.agent._structured_output_tool import _GenerateStructuredOutput
from agentscope.message import ToolResultState
from agentscope.state import AgentState
from pydantic import ValidationError
from intake_sop import REGISTRY
from reception_agent import analysis_control_policy, schema_for, validate_analysis, handle
from reception_diagnostics import AnalysisValidationError
from repurchase_sop import SIGNALS, SOP_ID
import test_repurchase_sop as fixtures
from test_repurchase_sop import Runner, u


class CurrentControlTests(unittest.TestCase):
    def data(self, text='2个疗程', **changes):
        data = dict(new_customer_message=text,
                    prior_messages=[dict(role='user', content='有用过，效果挺好，还想复购呢')],
                    intake_state=dict(stage='collect_courses', asked=['used_courses'], control='purchase'),
                    allowed_fields=list(SIGNALS), optional_fields=[])
        data.update(changes)
        return data

    def raw(self, control='continue', evidence=None):
        return dict(updates=[u('used_courses', '2个疗程')], control=control,
                    control_evidence=evidence, optional_question=None,
                    turn_mode='sop', turn_evidence='2个疗程')

    def test_only_unambiguous_delivered_course_answer_is_constrained(self):
        for text in ('2个疗程', ' 两个疗程。 ', '1-3个疗程', '已经用了两个疗程'):
            self.assertEqual(analysis_control_policy(self.data(text))['kind'], 'course_answer')
        for text in ('买2个疗程', '2个疗程，先暂停', '2个疗程，发链接', '不用了', '转人工', '2个疗程后不舒服'):
            self.assertEqual(analysis_control_policy(self.data(text))['kind'], 'current_message_only')
        for stage, asked in [('offer_package', ['used_courses']), ('collect_courses', [])]:
            self.assertEqual(analysis_control_policy(self.data(intake_state=dict(stage=stage, asked=asked)))['kind'], 'current_message_only')

    def test_schema_rejects_history_and_keeps_usage_update(self):
        schema = schema_for('analysis', self.data())
        with self.assertRaises(ValidationError):
            schema.model_validate(self.raw('purchase', '还想复购呢'))
        with self.assertRaises(ValidationError):
            schema.model_validate(self.raw('purchase', '2个疗程'))
        value = schema.model_validate(self.raw())
        self.assertEqual(value.updates[0].value, '2个疗程')
        self.assertEqual((value.control, value.control_evidence), ('continue', None))
        self.assertEqual(schema.model_json_schema()['properties']['control']['const'], 'continue')
        self.assertEqual(schema.model_json_schema()['properties']['control_evidence']['type'], 'null')

    def test_other_controls_are_not_overridden(self):
        for text, control in [('2个疗程，先暂停', 'pause'), ('不用了，停止交流', 'stop'),
                              ('转人工', 'handoff'), ('发链接', 'purchase'), ('继续聊', 'resume')]:
            schema = schema_for('analysis', self.data(text))
            raw = dict(updates=[], control=control, control_evidence=text, optional_question=None,
                       turn_mode='sop', turn_evidence=text)
            self.assertEqual(schema.model_validate(raw).control, control)

    def test_general_schema_rejects_non_current_and_non_contiguous_control(self):
        schema = schema_for('analysis', self.data('帮我发一下链接'))
        for evidence in ('还想复购呢', '帮我链接', '', None):
            with self.assertRaises(ValidationError):
                schema.model_validate(dict(updates=[], control='purchase', control_evidence=evidence, optional_question=None))

    def test_native_sdk_tool_rejects_bad_then_accepts_corrected_same_turn(self):
        async def exercise():
            schema = schema_for('analysis', self.data())
            state = AgentState()
            state.reply_context.structured_schema = schema
            tool = _GenerateStructuredOutput(schema)
            bad = await tool.call(state, **self.raw('purchase', '还想复购呢'))
            self.assertEqual(bad.state, ToolResultState.ERROR)
            self.assertIsNone(state.reply_context.structured_output)
            good = await tool.call(state, **self.raw())
            self.assertEqual(good.state, ToolResultState.SUCCESS)
            self.assertEqual(state.reply_context.structured_output, self.raw())
        asyncio.run(exercise())

    def test_outer_validation_still_rejects_original_failure(self):
        with self.assertRaises(AnalysisValidationError) as caught:
            validate_analysis(self.raw('purchase', '还想复购呢'), self.data(), None, REGISTRY[(SOP_ID, '1')])
        self.assertEqual(caught.exception.validation_code, 'control_evidence_not_in_current')

    def test_prepare_join_keeps_run_and_source_binding_without_reanalysis(self):
        harness = fixtures.RepurchaseTests()
        saved = harness.enter(courses=False)
        saved = harness.call(saved, action='delivered')
        prepared = harness.call(saved, updates=[u('used_courses', '2个疗程')], action='prepare')
        self.assertEqual(harness.runner.calls[0][1]['control_policy']['kind'], 'course_answer')
        self.assertEqual(prepared['projection']['stage'], 'offer_package')
        self.assertEqual(prepared['sop_run_id'], saved['sop_run_id'])
        payload = copy.deepcopy(harness.payload)
        payload.update(action='reply_prepared', prepared=prepared)
        runner = Runner()
        result = asyncio.run(handle(payload, runner))
        self.assertEqual([s for s, _ in runner.calls], ['reply'])
        self.assertEqual(result['binding'], payload['binding'])
        self.assertEqual(result['projection']['sales_facts']['used_courses']['value'], '2个疗程')
        self.assertIn('852', result['reply_text'])


if __name__ == '__main__':
    unittest.main()

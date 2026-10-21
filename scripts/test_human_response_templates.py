"""Source coverage and catalog rendering checks for the owner reply scripts."""

from copy import deepcopy
import unittest

from human_response_templates import (
    EMPTY_RESPONSE_ROWS, SOURCE_RESPONSES, TEMPLATES,
    render_human_response, scene_metadata,
)


def catalog_fixture():
    packages = []
    for bottles, price in ((1, 76), (6, 76), (12, 71), (18, 71)):
        packages.append(dict(id=f'bottles_{bottles}', bottles=bottles,
                             courses=bottles // 6 if bottles >= 6 else None,
                             days=bottles * 2, total=bottles * price,
                             unit_price=price, original_total=bottles * 89,
                             saving=bottles * (89 - price),
                             gift_boxes=1 if bottles >= 6 else 0))
    return dict(product='恒古骨伤愈合剂', specification='25 mL/瓶',
                original_unit_price=89, packages=packages,
                repurchase_gift=dict(name='田七镇痛膏', value_yuan=48),
                entry='https://example.test/buy?product=274967&clientId=owner')


class HumanResponseSourceTests(unittest.TestCase):
    def test_all_twenty_one_nonempty_cells_are_accounted_for(self):
        expected = {
            'explore_needs', 'confirm_understanding', 'clarify_price_concern',
            'recommend_package', 'purchase_entry', 'efficacy_answer',
            'positive_feedback', 'complaint', 'other_medication',
            'first_use_suitability', 'price_objection', 'efficacy_time',
            'two_course_price', 'package_logic', 'product_advantages',
            'product_intro', 'two_course_recommendation',
            'three_course_recommendation', 'gift_intro', 'preventive_care',
            'price_overview',
        }
        self.assertEqual(expected, set(SOURCE_RESPONSES))
        self.assertEqual(expected, {value['source_id'] for value in TEMPLATES.values()})
        for scene_id, template in TEMPLATES.items():
            with self.subTest(scene_id=scene_id):
                self.assertEqual(SOURCE_RESPONSES[template['source_id']], template['source_text'])
                self.assertIsInstance(template['body_requests_response'], bool)
                self.assertIsInstance(template['allow_hook'], bool)
                self.assertNotIn('<br>', template['source_text'])

    def test_noncommercial_replies_remain_exact(self):
        for scene_id in (
            'explore_needs', 'confirm_understanding', 'clarify_price_concern',
            'efficacy_answer', 'positive_feedback', 'other_medication',
            'first_use_suitability', 'efficacy_time', 'product_advantages',
            'preventive_care',
        ):
            with self.subTest(scene_id=scene_id):
                self.assertEqual(SOURCE_RESPONSES[scene_id], render_human_response(scene_id))
        self.assertEqual('那太好了，说明这款对您的腰部问题挺对症的',
                         render_human_response('positive_feedback'))
        self.assertEqual(
            '您在吃什么药呢，一般需要错开时间吃就好哈，比如早上是吃高血压的药，那这个就可以午饭后半小时再吃哈，如果是需要同时吃不同的药，那也是建议要错开2个小时服用哈',
            render_human_response('other_medication'))

    def test_long_script_paragraphs_are_preserved(self):
        advantages = render_human_response('product_advantages')
        self.assertEqual(16, len(advantages.splitlines()))
        self.assertIn('3+3个疗程不易复发一一症状基本消失，功能基本恢复!', advantages)
        self.assertTrue(advantages.endswith('药品最权威的推荐方法:指南、共识、路径、教材、标准共20余部推荐恒古骨伤愈合剂'))
        self.assertIn('\n\n这个赠送是咱们会老客户复购的专享福利哈', SOURCE_RESPONSES['gift_intro'])
        self.assertIn('2个两个疗程优惠价852元', SOURCE_RESPONSES['price_overview'])

    def test_empty_response_cells_are_retained_as_source_only(self):
        self.assertEqual(4, len(EMPTY_RESPONSE_ROWS))
        self.assertIn('坚持按疗程调理效果才稳定，很多客户症状缓解后中断服用很容易反复。', EMPTY_RESPONSE_ROWS)
        for empty_cell in EMPTY_RESPONSE_ROWS:
            self.assertNotIn(empty_cell, [value['body'] for value in TEMPLATES.values()])

    def test_product_intro_excludes_sample_user_and_speaker_labels(self):
        catalog = catalog_fixture()
        three = catalog['packages'][-1]
        parts = [render_human_response(scene_id, package=three, catalog=catalog)
                 for scene_id in ('product_intro', 'product_intro_confirmation',
                                  'product_explanation', 'product_intro_recommendation')]
        combined = '\n'.join(parts)
        expected = '\n'.join(line.removeprefix('顾问：')
                             for line in SOURCE_RESPONSES['product_intro'].splitlines()
                             if line.startswith('顾问：')).replace('是的哈，', '', 1)
        self.assertEqual(expected, combined)
        self.assertTrue(scene_metadata('product_intro_confirmation')['contextual_opening'])
        self.assertIn('顾问：是的哈，这个药的组方', SOURCE_RESPONSES['product_intro'])
        self.assertNotIn('用户：', combined)
        self.assertNotIn('顾问：', combined)
        self.assertNotIn('我可以吃的是吧', combined)

    def test_complaint_is_source_only_and_cannot_activate_new_reply(self):
        self.assertTrue(scene_metadata('complaint')['existing_sop'])
        self.assertFalse(scene_metadata('complaint')['active'])
        self.assertIn('（转人工）', SOURCE_RESPONSES['complaint'])
        self.assertEqual('', render_human_response('complaint'))

    def test_metadata_is_returned_as_a_copy(self):
        meta = scene_metadata('explore_needs')
        meta['body'] = 'changed'
        self.assertEqual(SOURCE_RESPONSES['explore_needs'], render_human_response('explore_needs'))


class HumanResponseCatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = catalog_fixture()

    def test_two_course_recommendation_has_corrected_owner_commercial_facts(self):
        actual = render_human_response('two_course_recommendation', catalog=self.catalog)
        expected = SOURCE_RESPONSES['two_course_recommendation'].replace('1164', '1068').replace('312', '216')
        self.assertEqual(expected, actual)
        self.assertIn('12 瓶', actual)

    def test_three_course_recommendation_corrects_thirty_six_bottles(self):
        actual = render_human_response('three_course_recommendation', catalog=self.catalog)
        self.assertEqual(SOURCE_RESPONSES['three_course_recommendation'].replace('36 瓶', '18 瓶'), actual)
        self.assertIn('36天3个疗程', actual)

    def test_two_course_quote_corrects_unit_to_bottle(self):
        actual = render_human_response('two_course_price', catalog=self.catalog)
        self.assertEqual(SOURCE_RESPONSES['two_course_price'].replace('12 盒', '12 瓶'), actual)

    def test_recommendation_uses_selected_catalog_package(self):
        three = self.catalog['packages'][-1]
        actual = render_human_response('recommend_package', package=three, catalog=self.catalog)
        self.assertIn('先用3个疗程', actual)
        self.assertIn('3 个疗程可以用36 天，有18 瓶优惠套餐价 1278 元，可以省 324 元', actual)
        self.assertIn('坚持 36 天调理', actual)
        self.assertEqual('身体调理康复，按疗程来调理效果会更好，您的情况是属于调理前期，建议您拿3个疗程先来调理看看呢',
                         render_human_response('product_intro_recommendation', package=three, catalog=self.catalog))

    def test_price_overview_uses_current_single_bottle_price(self):
        actual = render_human_response('price_overview', catalog=self.catalog)
        self.assertEqual(SOURCE_RESPONSES['price_overview'].replace('单瓶是89元', '单瓶是76元'), actual)

    def test_catalog_changes_flow_to_quote_without_stale_projected_amounts(self):
        stale_package = deepcopy(self.catalog['packages'][2])
        self.catalog['packages'][2].update(days=25, total=902, original_total=1100,
                                           saving=198, gift_boxes=2)
        self.catalog['repurchase_gift'].update(name='商品表赠品', value_yuan=55)
        actual = render_human_response('two_course_price', package=stale_package, catalog=self.catalog)
        self.assertIn('用25 天', actual)
        self.assertIn('套餐价 902 元，原价 1100 元省，直接省 198 元', actual)
        self.assertIn('赠送您2盒价值55元的商品表赠品', actual)
        self.assertNotIn('852', actual)
        gift = render_human_response('gift_intro', package=stale_package, catalog=self.catalog)
        self.assertIn('送的两盒赠品，价值55元', gift)
        self.assertIn('24~48小时换一次', gift)

    def test_package_durations_come_from_catalog_without_rewriting_other_source_lines(self):
        self.catalog['packages'][1]['days'] = 13
        actual = render_human_response('package_logic', catalog=self.catalog)
        self.assertEqual(SOURCE_RESPONSES['package_logic'].replace('1个疗程12天', '1个疗程13天'), actual)

    def test_entry_preserves_exact_link_and_current_package(self):
        three = self.catalog['packages'][-1]
        actual = render_human_response('purchase_entry', package=three, catalog=self.catalog)
        self.assertTrue(actual.endswith(self.catalog['entry']))
        self.assertIn('再选3个疗程的', actual)
        override = 'https://example.test/other?a=1&b=2'
        self.assertTrue(render_human_response('purchase_entry', catalog=self.catalog, entry=override).endswith(override))

    def test_incomplete_catalog_does_not_fall_back_to_hardcoded_prices(self):
        with self.assertRaisesRegex(ValueError, 'catalog facts missing'):
            render_human_response('two_course_price')
        missing_gift = deepcopy(self.catalog)
        missing_gift.pop('repurchase_gift')
        with self.assertRaisesRegex(ValueError, 'gift_'):
            render_human_response('two_course_price', catalog=missing_gift)

    def test_every_active_scene_renders_without_speaker_or_operation_markers(self):
        for scene_id, meta in TEMPLATES.items():
            if meta.get('existing_sop'):
                continue
            with self.subTest(scene_id=scene_id):
                actual = render_human_response(scene_id, catalog=self.catalog)
                self.assertTrue(actual)
                self.assertNotIn('顾问：', actual)
                self.assertNotIn('用户：', actual)
                self.assertNotIn('（转人工）', actual)
                self.assertNotIn('{', actual)


if __name__ == '__main__':
    unittest.main()

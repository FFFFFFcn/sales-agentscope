"""Package-rule checks with isolated structured facts and local catalog fixtures."""

import copy
import unittest

from package_recommendation_policy import (
    RECOMMENDATION_FIELDS,
    recommendation_basis,
    recommended_package,
)


def fact(field, value, status='answered', source='current'):
    return dict(field=field, value=value, evidence=value, status=status, source=source)


class PackageRecommendationPolicyTests(unittest.TestCase):
    def setUp(self):
        self.packages = [
            dict(id='bottles_6', courses=1, bottles=6, days=12, total=456),
            dict(id='bottles_12', courses=2, bottles=12, days=24, total=852,
                 gift=dict(boxes=1)),
            dict(id='bottles_18', courses=3, bottles=18, days=36, total=1278,
                 gift=dict(boxes=1)),
        ]

    def test_default_is_two_courses_without_recommendation_facts(self):
        for facts in (None, {}, {'duration': fact('duration', '腰疼一个月了')},
                      {'used_before': fact('used_before', '以前买过药')},
                      {'old_injury': fact('old_injury', '以前扭伤过')}):
            with self.subTest(facts=facts):
                self.assertEqual(recommended_package(facts, self.packages)['courses'], 2)

    def test_affirmed_recurrence_recommends_three_courses(self):
        facts = {'reported_recurrence': fact('reported_recurrence', '不算很痛，但隔段时间就发作')}
        self.assertEqual(recommended_package(facts, self.packages)['id'], 'bottles_18')

    def test_affirmed_old_injury_recommends_three_courses(self):
        facts = {'reported_old_injury': fact('reported_old_injury', '医生说是陈旧性骨折')}
        self.assertEqual(recommended_package(facts, self.packages)['id'], 'bottles_18')

    def test_negative_unknown_and_refused_do_not_select_three_courses(self):
        for field in RECOMMENDATION_FIELDS:
            for status, value in (('declined', '之前没有反复，是第一次'),
                                  ('unknown', '记不清了'),
                                  ('refused', '不想回答这个')):
                with self.subTest(field=field, status=status):
                    self.assertEqual(recommended_package(
                        {field: fact(field, value, status)}, self.packages)['courses'], 2)

    def test_one_affirmative_fact_is_enough_when_other_is_negative(self):
        facts = {
            'reported_recurrence': fact('reported_recurrence', '这次也是隔段时间就疼'),
            'reported_old_injury': fact('reported_old_injury', '没有旧伤', 'declined'),
        }
        self.assertEqual(recommended_package(facts, self.packages)['courses'], 3)

    def test_choice_and_acceptance_are_not_written_or_resolved_by_this_function(self):
        facts = {
            'reported_recurrence': fact('reported_recurrence', '总是反复'),
            'package_choice': fact('package_choice', '我先买1个疗程'),
            'package_acceptance': fact('package_acceptance', '好'),
        }
        before = copy.deepcopy(facts)
        result = recommended_package(facts, self.packages)
        self.assertEqual(result['courses'], 3)
        self.assertEqual(facts, before)
        self.assertNotIn('package_choice', result)
        self.assertNotIn('package_acceptance', result)
        self.assertNotIn('quote_confirmation', result)

    def test_all_commercial_values_come_from_passed_catalog(self):
        packages = copy.deepcopy(self.packages)
        packages[1].update(id='catalog-two', bottles=20, days=40, total=999,
                           original_total=1500, saving=501, gift=dict(boxes=4))
        packages[2].update(id='catalog-three', bottles=30, days=60, total=1499,
                           original_total=2250, saving=751, gift=dict(boxes=5))
        for facts, index in (({}, 1),
                             ({'reported_recurrence': fact('reported_recurrence', '反复发作')}, 2)):
            with self.subTest(index=index):
                self.assertEqual(recommended_package(facts, packages), packages[index])

    def test_recommendation_and_basis_are_independent_copies(self):
        facts = {'reported_recurrence': {
            **fact('reported_recurrence', '反复发作', source='prior:0'),
            'binding': {'request_id': 'isolated-original'},
        }}
        facts_before = copy.deepcopy(facts)
        packages_before = copy.deepcopy(self.packages)
        package = recommended_package(facts, self.packages)
        basis = recommendation_basis(facts)
        package['gift']['boxes'] = 99
        basis['evidence'][0]['binding']['request_id'] = 'changed-copy'
        basis['matched_fields'].clear()
        self.assertEqual(facts, facts_before)
        self.assertEqual(self.packages, packages_before)

    def test_basis_retains_matching_customer_evidence_and_sources(self):
        facts = {
            'reported_recurrence': fact('reported_recurrence', '又开始疼了', source='prior:2'),
            'reported_old_injury': fact('reported_old_injury', '这是我的旧伤'),
        }
        basis = recommendation_basis(facts)
        self.assertEqual(basis['courses'], 3)
        self.assertEqual(basis['matched_fields'], list(RECOMMENDATION_FIELDS))
        self.assertEqual(basis['evidence'], [facts[field] for field in RECOMMENDATION_FIELDS])
        self.assertEqual(recommendation_basis({}), dict(courses=2, matched_fields=[], evidence=[]))

    def test_missing_required_course_raises_instead_of_making_up_a_package(self):
        cases = (({}, [self.packages[2]], 2),
                 ({'reported_recurrence': fact('reported_recurrence', '总是反复')},
                  [self.packages[1]], 3))
        for facts, packages, courses in cases:
            with self.subTest(courses=courses):
                with self.assertRaisesRegex(ValueError, f'{courses} courses'):
                    recommended_package(facts, packages)


if __name__ == '__main__':
    unittest.main()

"""core/metrics.py 的单元测试（标准库 unittest，无需 pytest）。

运行：python -m unittest discover -s tests -v
"""
import unittest

from app.services.metrics import (
    BodyMetrics,
    build_metrics,
    calc_bmi,
    calc_bmr,
    calc_tdee,
    categorize_bmi,
    decide_goal,
    render_metrics_facts,
)


class TestBMI(unittest.TestCase):
    def test_basic(self):
        # 65.5 / 1.75^2 = 21.387... -> 21.4
        self.assertEqual(calc_bmi(175, 65.5), 21.4)

    def test_rounds_to_one_decimal(self):
        self.assertEqual(calc_bmi(180, 70), 21.6)  # 21.604...

    def test_zero_height_raises(self):
        with self.assertRaises(ValueError):
            calc_bmi(0, 70)

    def test_negative_weight_raises(self):
        with self.assertRaises(ValueError):
            calc_bmi(170, -1)


class TestCategorize(unittest.TestCase):
    def test_boundaries(self):
        # 中国成人标准：偏瘦<18.5 / 正常18.5-23.9 / 超重24-27.9 / 肥胖>=28
        self.assertEqual(categorize_bmi(18.4), "偏瘦")
        self.assertEqual(categorize_bmi(18.5), "正常")
        self.assertEqual(categorize_bmi(23.9), "正常")
        self.assertEqual(categorize_bmi(24.0), "超重")
        self.assertEqual(categorize_bmi(27.9), "超重")
        self.assertEqual(categorize_bmi(28.0), "肥胖")


class TestGoal(unittest.TestCase):
    def test_goal_and_adjust(self):
        self.assertEqual(decide_goal(18.4), ("增肌增重", 200))
        self.assertEqual(decide_goal(18.5), ("身体重组", -200))
        self.assertEqual(decide_goal(23.9), ("身体重组", -200))
        self.assertEqual(decide_goal(24.0), ("减脂", -300))
        self.assertEqual(decide_goal(30.0), ("减脂", -300))


class TestBMRTDEE(unittest.TestCase):
    def test_male_bmr(self):
        # 10*65.5 + 6.25*175 - 5*19 + 5 = 1658.75
        self.assertAlmostEqual(calc_bmr("男", 175, 65.5, 19), 1658.8, places=1)

    def test_female_bmr(self):
        # 10*50 + 6.25*160 - 5*30 - 161 = 1189
        self.assertEqual(calc_bmr("女", 160, 50, 30), 1189.0)

    def test_invalid_gender_raises(self):
        with self.assertRaises(ValueError):
            calc_bmr("其他", 175, 65, 20)

    def test_invalid_age_raises(self):
        with self.assertRaises(ValueError):
            calc_bmr("男", 175, 65, 0)

    def test_tdee_default_factor(self):
        self.assertEqual(calc_tdee(1658.8), 2156.4)  # 2156.44 -> 2156.4

    def test_tdee_custom_factor(self):
        self.assertEqual(calc_tdee(1000, 1.375), 1375.0)

    def test_tdee_invalid_factor_raises(self):
        with self.assertRaises(ValueError):
            calc_tdee(1000, 0)


class TestBuildMetrics(unittest.TestCase):
    def test_full_pipeline(self):
        m = build_metrics("男", 175, 65.5, 19)
        self.assertIsInstance(m, BodyMetrics)
        self.assertEqual(m.bmi, 21.4)
        self.assertEqual(m.bmi_category, "正常")
        self.assertEqual(m.goal, "身体重组")
        self.assertEqual(m.calorie_adjust, -200)
        self.assertAlmostEqual(m.bmr, 1658.8, places=1)
        self.assertAlmostEqual(m.tdee, 2156.4, places=1)
        self.assertEqual(m.target_calories, 1956)
        self.assertEqual(m.protein_min_g, 104.8)
        self.assertEqual(m.protein_max_g, 131.0)

    def test_category_uses_rounded_bmi(self):
        # 73.4 / 1.75^2 = 23.967 -> 显示为 24.0，结论也必须同步为超重
        m = build_metrics("男", 175, 73.4, 19)
        self.assertEqual(m.bmi, 24.0)
        self.assertEqual(m.bmi_category, "超重")
        self.assertEqual(m.goal, "减脂")

    def test_thin_case(self):
        m = build_metrics("女", 170, 45, 22)
        self.assertEqual(m.bmi_category, "偏瘦")
        self.assertEqual(m.goal, "增肌增重")
        self.assertEqual(m.calorie_adjust, 200)

    def test_custom_activity_factor(self):
        m = build_metrics("男", 175, 65.5, 19, activity_factor=1.375)
        self.assertEqual(m.activity_factor, 1.375)
        # 1658.8*1.375 = 2280.85，浮点表示实为 2280.8499...，round 后为 2280.8
        self.assertEqual(m.tdee, 2280.8)


class TestRender(unittest.TestCase):
    def test_facts_block_contains_values(self):
        facts = render_metrics_facts(build_metrics("男", 175, 65.5, 19))
        self.assertIn("BMI：21.4", facts)
        self.assertIn("正常", facts)
        self.assertIn("1658.8 kcal/天", facts)
        self.assertIn("2156.4 kcal/天", facts)
        self.assertIn("身体重组", facts)
        self.assertIn("-200 kcal", facts)
        self.assertIn("1956 kcal/天", facts)
        self.assertIn("104.8~131.0 g/天", facts)


if __name__ == "__main__":
    unittest.main()

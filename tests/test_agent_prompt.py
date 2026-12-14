"""core/agent.py 的 prompt 组装测试：不调用真实模型，只验证事实注入与回填。"""
import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.agent import PlanGenerationError, generate_plan
from app.schemas.plan import PlanIn

FAKE_PLANS = {
    "plans": [
        {
            "bmi": "模型瞎算的 99.9",
            "plan": "周一：深蹲 3x12",
            "goal": "短期减 2kg",
            "reason": "理由",
            "food_suggestion": "饮食",
            "rest": "休息",
        }
    ]
}


def _fake_llm(content: str):
    """返回一个只实现 ainvoke 的假 llm，替换 app.services.agent.llm。"""
    return SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(content=content)))


def _fake_json_llm():
    return _fake_llm(json.dumps(FAKE_PLANS, ensure_ascii=False))


class TestGeneratePlanPrompt(unittest.TestCase):
    def setUp(self):
        self.plan_in = PlanIn(gender="男", height=175, weight=65.5, age=19, demand="只有哑铃")

    def test_metrics_injected_into_system_prompt(self):
        fake = _fake_json_llm()
        with patch("app.services.agent.llm", new=fake):
            asyncio.run(generate_plan(self.plan_in))

        messages = fake.ainvoke.await_args.args[0]
        self.assertEqual(messages[0][0], "system")
        system_prompt = messages[0][1]
        self.assertNotIn("{metrics_facts}", system_prompt)
        self.assertIn("BMI：21.4（区间：正常", system_prompt)
        self.assertIn("BMR（Mifflin-St Jeor）：1658.8 kcal/天", system_prompt)
        self.assertIn("TDEE（活动系数 1.3）：2156.4 kcal/天", system_prompt)
        self.assertIn("每日目标热量：1956 kcal/天", system_prompt)
        self.assertIn("蛋白质目标：104.8~131.0 g/天", system_prompt)
        # 用户原始数据仍然随 human 消息发送
        self.assertIn("身高:175cm", messages[1][1])
        self.assertIn("只有哑铃", messages[1][1])

    def test_bmi_field_overwritten_by_program(self):
        with patch("app.services.agent.llm", new=_fake_json_llm()):
            result = asyncio.run(generate_plan(self.plan_in))
        self.assertEqual(result.plans[0].bmi, "21.4（正常）")
        self.assertEqual(result.plans[0].plan, "周一：深蹲 3x12")

    def test_json_wrapped_in_markdown_is_extracted(self):
        content = "好的，方案如下：\n```json\n" + json.dumps(FAKE_PLANS, ensure_ascii=False) + "\n```"
        with patch("app.services.agent.llm", new=_fake_llm(content)):
            result = asyncio.run(generate_plan(self.plan_in))
        self.assertEqual(result.plans[0].bmi, "21.4（正常）")

    def test_invalid_json_raises(self):
        with patch("app.services.agent.llm", new=_fake_llm("抱歉，我无法生成")):
            with self.assertRaises(PlanGenerationError):
                asyncio.run(generate_plan(self.plan_in))


if __name__ == "__main__":
    unittest.main()

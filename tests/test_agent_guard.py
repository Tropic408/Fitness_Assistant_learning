"""Regression checks for model output parsing, retries and timeouts."""
import unittest
import asyncio
import json


import app.services.agent as agent_mod  # noqa: E402
from app.services.metrics import build_metrics  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from app.schemas.agent import BodyInfoResultSchema  # noqa: E402
from app.schemas.plan import PlanIn  # noqa: E402

VALID = {
    "plans": [
        {
            "bmi": "模型乱写的 99",
            "plan": "| 动作 | 组数 |\n|---|---|\n| 深蹲 | 3x12 |",
            "goal": "重组",
            "reason": "BMI 正常",
            "food_suggestion": "蛋白质 1.6g/kg",
            "rest": "睡 7-8 小时",
        }
    ]
}
VALID_JSON = json.dumps(VALID, ensure_ascii=False)
PLAN_IN = PlanIn(gender="男", height=175, weight=65.5, age=19, demand="只有哑铃")
EXPECTED_BMI = build_metrics(gender="男", height_cm=175, weight_kg=65.5, age=19)


class FakeResp:
    def __init__(self, content):
        self.content = content


def fake_llm(coro):
    return type("Fake", (), {"ainvoke": staticmethod(coro)})()


def test_strip():
    assert agent_mod._strip_code_fences(VALID_JSON) == VALID_JSON
    assert agent_mod._strip_code_fences("```json\n" + VALID_JSON + "\n```") == VALID_JSON
    assert agent_mod._strip_code_fences("```\n" + VALID_JSON + "\n```") == VALID_JSON
    prose = "好的，方案如下：\n```json\n" + VALID_JSON + "\n```\n希望对你有帮助"
    assert agent_mod._strip_code_fences(prose) == VALID_JSON
    assert agent_mod._strip_code_fences("```json\n" + VALID_JSON) == VALID_JSON
    assert agent_mod._strip_code_fences("```\n" + VALID_JSON) == VALID_JSON
    assert agent_mod._strip_code_fences("没有围栏") == "没有围栏"


def test_parse_ok():
    for text in (
        VALID_JSON,
        "```json\n" + VALID_JSON + "\n```",
        "说明文字 " + VALID_JSON + " 后缀",
        "前缀\n```\n" + VALID_JSON + "\n```\n后缀",
    ):
        result = agent_mod._parse_result(text)
        assert isinstance(result, BodyInfoResultSchema)
        assert result.plans[0].goal == "重组"


def test_parse_braces_in_strings():
    payload = json.loads(VALID_JSON)
    payload["plans"][0]["plan"] = '含 } 和 { 和 "引号" 的表格'
    text = "前缀 " + json.dumps(payload, ensure_ascii=False)
    assert agent_mod._parse_result(text).plans[0].plan == payload["plans"][0]["plan"]


def test_parse_errors():
    for bad in ("抱歉，我无法生成", "```json\n" + VALID_JSON[:-20], '["a"]'):
        try:
            agent_mod._parse_result(bad)
        except agent_mod.PlanGenerationError:
            pass
        else:
            raise AssertionError(f"应抛 PlanGenerationError: {bad[:20]}")

    try:
        agent_mod._parse_result('{"plans":[{"bmi":"x"}]}')
    except ValidationError as exc:
        assert "plan" in str(exc)
    else:
        raise AssertionError("字段缺失应抛 ValidationError")


def test_retry_then_success_and_bmi_backfill():
    calls = []

    async def fake(messages):
        calls.append(list(messages))
        if len(calls) == 1:
            return FakeResp('{"plans":[{"bmi":"x"}]}')
        return FakeResp("```json\n" + VALID_JSON + "\n```")

    original = agent_mod.llm
    agent_mod.llm = fake_llm(fake)
    try:
        result = asyncio.run(agent_mod.generate_plan(PLAN_IN))
    finally:
        agent_mod.llm = original

    assert result.plans[0].goal == "重组"
    # 程序计算值覆盖模型值
    assert result.plans[0].bmi == f"{EXPECTED_BMI.bmi}（{EXPECTED_BMI.bmi_category}）"
    assert len(calls) == 2
    second = calls[1]
    assert any(m[0] == "ai" and m[1].startswith('{"plans"') for m in second)
    feedback = [m[1] for m in second if m[0] == "human" and "未通过校验" in m[1]]
    assert feedback and "plan" in feedback[0]
    # system prompt 的 {metrics_facts} 已替换
    assert "{metrics_facts}" not in second[0][1]


def test_exhausted_attempts_raise():
    calls = []

    async def fake(messages):
        calls.append(1)
        return FakeResp("不是 JSON")

    original = agent_mod.llm
    agent_mod.llm = fake_llm(fake)
    try:
        asyncio.run(agent_mod.generate_plan(PLAN_IN))
    except agent_mod.PlanGenerationError as exc:
        assert f"{agent_mod.MAX_ATTEMPTS} 次" in str(exc)
        assert exc.__cause__ is not None
    else:
        raise AssertionError("重试耗尽应抛 PlanGenerationError")
    finally:
        agent_mod.llm = original
    assert len(calls) == agent_mod.MAX_ATTEMPTS


def test_timeout_not_swallowed():
    async def slow(messages):
        await asyncio.sleep(0.3)
        return FakeResp(VALID_JSON)

    original_llm, original_timeout = agent_mod.llm, agent_mod.LLM_TIMEOUT_SECONDS
    agent_mod.llm = fake_llm(slow)
    agent_mod.LLM_TIMEOUT_SECONDS = 0.05
    try:
        asyncio.run(agent_mod.generate_plan(PLAN_IN))
    except agent_mod.PlanGenerationError as exc:
        assert "超时" in str(exc)
        assert isinstance(exc.__cause__, asyncio.TimeoutError)
    else:
        raise AssertionError("超时应抛 PlanGenerationError")
    finally:
        agent_mod.llm, agent_mod.LLM_TIMEOUT_SECONDS = original_llm, original_timeout


def test_passthrough_exception():
    class Boom(RuntimeError):
        pass

    async def boom(messages):
        raise Boom("网络断开")

    original = agent_mod.llm
    agent_mod.llm = fake_llm(boom)
    try:
        asyncio.run(agent_mod.generate_plan(PLAN_IN))
    except Boom:
        pass
    else:
        raise AssertionError("底层异常不应被吞掉")
    finally:
        agent_mod.llm = original


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(
        unittest.FunctionTestCase(function)
        for name, function in list(globals().items())
        if name.startswith("test_") and callable(function)
    )


if __name__ == "__main__":
    unittest.main()

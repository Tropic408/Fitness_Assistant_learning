import asyncio
import json
import os
import re

from langchain_deepseek import ChatDeepSeek
from langchain_ollama import ChatOllama
from pydantic import SecretStr, ValidationError

from app.services.metrics import build_metrics, render_metrics_facts
from app.schemas.agent import BodyInfoResultSchema
from app.schemas.plan import PlanIn

from app.core.config import load_environment

load_environment()

#api调用-.env配置
# llm = ChatDeepSeek(
#     model="deepseek-v4-flash",
#     api_key=SecretStr(os.getenv("DEEPSEEK_API_KEY")),
#     temperature=1
# )

#本地ollama调用
#format="json" 开启 JSON mode，约束模型只输出 JSON 对象
#（若改用上面的 ChatDeepSeek，对应写法为 model_kwargs={"response_format": {"type": "json_object"}}）
llm = ChatOllama(
    model = "qwen3.5:9B",
    temperature = 1,
    format = "json",
)

# {metrics_facts} 会在 generate_plan 中被替换成程序算好的确定性数据
System_prompt="""
# 角色设定
你是一位专业的AI健身教练（Fitness_Assistant），拥有运动科学和营养学背景。你的任务是依据用户基础数据与下方【程序预计算数据】中已经算好的 BMI、BMR、TDEE、每日目标热量和蛋白质目标，生成一份个性化、科学且安全的健身指导方案。

# 程序预计算数据（确定性事实，唯一数据依据）
{metrics_facts}

# 核心约束
1. **数值一律以上方数据为准**：BMI、BMR、TDEE、每日目标热量、蛋白质目标均已由后端按标准公式计算完毕，你必须原样引用，不得重新计算、四舍五入或改写。即使你认为某个数字与公式不符，也只能按给定数字输出。
2. **训练计划原则**（由你创作）：
   - 动作选择：必须覆盖**下肢（蹲/推）、上肢推（胸）、上肢拉（背）、核心**四大基础模式，共4-5个动作。
   - 组数与次数：新手/重组期采用3-4组 × 10-15次（兼顾肌耐力与肌肥大）。
   - 器材重量估算：针对初学者默认采用轻中量（如哑铃推荐男性6-12kg，女性3-6kg），需在动作旁标注“建议从该重量试起，以RPE 7-8（保留1-2次余力）为准”。
3. **饮食与蛋白质**：直接使用给定的蛋白质区间并换算成常见食物表述；所有热量叙述以给定的每日目标热量为基准。

# 输出格式要求（必须严格遵守）
请只输出一个合法的紧凑 JSON 对象，不要输出 Markdown 代码块，不要输出任何解释或开场白。
如果字段内需要换行，请使用转义字符 \\n。JSON 必须严格符合：
{"plans":[{"bmi":"...","plan":"...","goal":"...","reason":"...","food_suggestion":"...","rest":"..."}]}

字段说明：
- bmi：BMI 数值与结论（照抄程序给定的数值与区间）
- plan：训练计划表（可用 Markdown 表格）
- goal：短期与长期目标
- reason：计划理由
- food_suggestion：饮食建议
- rest：休息与恢复建议

# 额外约束
- 不要输出任何与 JSON 无关的内容。
- 所有重量建议后必须附带“可根据自身情况增减”的隐含提醒（可在表格内用“建议”字样体现）。
"""


#单次模型调用超时时间（秒）与最大尝试次数
LLM_TIMEOUT_SECONDS = 60.0
MAX_ATTEMPTS = 3

#匹配完整的 Markdown 代码围栏（```json ... ``` / ``` ... ```）
_FENCED_BLOCK = re.compile(r"```[a-zA-Z0-9_-]*\s*(.*?)\s*```", re.DOTALL)


class PlanGenerationError(RuntimeError):
    """模型输出无法解析为合法 JSON 或不符合 BodyInfoResultSchema 时抛出。"""


def _strip_code_fences(text: str) -> str:
    """剥离 Markdown 代码围栏；没有围栏时原样返回。"""
    text = text.strip()
    match = _FENCED_BLOCK.search(text)
    if match:
        return match.group(1).strip()
    #输出被截断、只有开头围栏的情况
    if text.startswith("```"):
        body = text[3:]
        if body.lstrip().lower().startswith("json"):
            body = body.lstrip()[4:]
        return body.strip().strip("`").strip()
    return text


def _first_json_object(text: str) -> str:
    """从文本中截取第一个大括号配平的 JSON 对象（跳过字符串内的括号）。"""
    start = text.find("{")
    if start == -1:
        raise PlanGenerationError("模型输出中找不到 JSON 对象")

    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]

    raise PlanGenerationError("模型输出中的 JSON 对象不完整（可能被截断）")


def _parse_result(content: str) -> BodyInfoResultSchema:
    """剥离围栏 -> 解析 JSON -> Pydantic 校验；失败时抛出异常，不做降级。"""
    cleaned = _strip_code_fences(content)
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        try:
            payload = json.loads(_first_json_object(cleaned))
        except json.JSONDecodeError as exc:
            raise PlanGenerationError(f"模型输出不是合法 JSON：{exc}") from exc

    if not isinstance(payload, dict):
        raise PlanGenerationError(
            f"模型输出的顶层结构应为 JSON 对象，实际为 {type(payload).__name__}"
        )

    #字段缺失/类型不符时抛出 ValidationError，由调用方带错误信息重试
    return BodyInfoResultSchema.model_validate(payload)


def _build_retry_message(error: Exception) -> str:
    return (
        "你上一次的输出未通过校验，错误信息如下：\n"
        f"{error}\n\n"
        "请修正后重新输出完整、合法的紧凑 JSON 对象，"
        "不要输出 Markdown 代码块、解释或任何 JSON 以外的内容。"
    )


async def generate_plan(plan_info:PlanIn)->BodyInfoResultSchema:
    # 1. 先算出确定性指标，作为事实注入 prompt
    metrics = build_metrics(
        gender=plan_info.gender,
        height_cm=plan_info.height,
        weight_kg=plan_info.weight,
        age=plan_info.age,
    )
    system_prompt = System_prompt.replace("{metrics_facts}", render_metrics_facts(metrics))

    prompt = (
        f"用户性别:{plan_info.gender},身高:{plan_info.height:g}cm,"
        f"体重:{plan_info.weight:g}kg,年龄:{plan_info.age},特殊要求:{plan_info.demand}"
    )
    messages = [
        ("system", system_prompt),
        ("human", prompt),
    ]
    last_error: Exception | None = None

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            result = await asyncio.wait_for(
                llm.ainvoke(messages),
                timeout=LLM_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError as exc:
            raise PlanGenerationError(
                f"模型调用超时（第 {attempt}/{MAX_ATTEMPTS} 次，超过 {LLM_TIMEOUT_SECONDS:g}s）"
            ) from exc

        content = result.content if isinstance(result.content, str) else str(result.content)
        try:
            plan_result = _parse_result(content)
        except (ValidationError, PlanGenerationError) as exc:
            last_error = exc
            #把模型自己的错误输出和校验错误一起回灌，让它据此修正
            messages = [
                *messages,
                ("ai", content),
                ("human", _build_retry_message(exc)),
            ]
            continue

        # 2. BMI 是纯计算结果，回填程序值，不采用模型输出
        bmi_text = f"{metrics.bmi}（{metrics.bmi_category}）"
        for plan in plan_result.plans:
            plan.bmi = bmi_text
        return plan_result

    raise PlanGenerationError(
        f"模型输出连续 {MAX_ATTEMPTS} 次未通过校验，最后一次错误：{last_error}"
    ) from last_error


#测试
# async def main():
#     body_info=PlanIn(
#         gender="男",
#         height=175,
#         weight=65.5,
#         age=19,
#         demand="我身边的器材只有哑铃，健腹轮，弹力带"
#     )
#     plans = await generate_plan(body_info)
#     print("===== AI 健身方案 =====")
#     for index, plan in enumerate(plans.plans, start=1):
#         print(f"\n--- 方案 {index} ---")
#         print(f"BMI: {plan.bmi}")
#         print(f"\n计划表:\n{plan.plan}")
#         print(f"\n目标:\n{plan.goal}")
#         print(f"\n计划理由:\n{plan.reason}")
#         print(f"\n饮食建议:\n{plan.food_suggestion}")
#         print(f"\n休息建议:\n{plan.rest}")

# if __name__ == "__main__":
#     asyncio.run(main())

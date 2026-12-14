"""健身指标的确定性计算：BMI / BMR / TDEE / 目标热量 / 蛋白质。

这些数值不再交给大模型估算，而是由本模块算好后作为"事实"注入 prompt，
避免模型算错或同一输入多次请求结果不一致。

公式来源：
- BMI        WHO / 中国成人标准
- BMR        Mifflin-St Jeor 公式
- TDEE       BMR × 活动系数
"""
from dataclasses import dataclass
from typing import Literal

Gender = Literal["男", "女"]

# 中国成人 BMI 分级阈值，与 prompt 中的区间保持一致
BMI_THIN_UPPER = 18.5
BMI_NORMAL_UPPER = 24.0
BMI_OVERWEIGHT_UPPER = 28.0

# 久坐 1.2 / 轻活动 1.375，默认取中间值
DEFAULT_ACTIVITY_FACTOR = 1.3

# 蛋白质推荐系数 g/kg 体重
PROTEIN_PER_KG_MIN = 1.6
PROTEIN_PER_KG_MAX = 2.0


@dataclass(frozen=True)
class BodyMetrics:
    """一份用户的全部派生指标，字段均为程序计算结果。"""

    bmi: float
    bmi_category: str
    goal: str
    calorie_adjust: int
    bmr: float
    tdee: float
    target_calories: int
    protein_min_g: float
    protein_max_g: float
    activity_factor: float


def calc_bmi(height_cm: float, weight_kg: float) -> float:
    """BMI = 体重kg / (身高m)^2，保留 1 位小数。"""
    if height_cm <= 0:
        raise ValueError("身高必须大于 0")
    if weight_kg <= 0:
        raise ValueError("体重必须大于 0")
    height_m = height_cm / 100
    return round(weight_kg / (height_m**2), 1)


def categorize_bmi(bmi: float) -> str:
    """按中国成人标准给出 BMI 区间结论（入参应为已四舍五入的 BMI）。"""
    if bmi < BMI_THIN_UPPER:
        return "偏瘦"
    if bmi < BMI_NORMAL_UPPER:
        return "正常"
    if bmi < BMI_OVERWEIGHT_UPPER:
        return "超重"
    return "肥胖"


def decide_goal(bmi: float) -> tuple[str, int]:
    """由 BMI 推导主目标与每日热量调整值（kcal）。"""
    if bmi >= BMI_NORMAL_UPPER:
        return "减脂", -300
    if bmi >= BMI_THIN_UPPER:
        return "身体重组", -200
    return "增肌增重", 200


def calc_bmr(
    gender: Gender,
    height_cm: float,
    weight_kg: float,
    age: int,
) -> float:
    """Mifflin-St Jeor 基础代谢率，单位 kcal/天。"""
    if gender not in ("男", "女"):
        raise ValueError("性别只能是 '男' 或 '女'")
    if age <= 0:
        raise ValueError("年龄必须大于 0")
    base = 10 * weight_kg + 6.25 * height_cm - 5 * age
    return round(base + (5 if gender == "男" else -161), 1)


def calc_tdee(bmr: float, activity_factor: float = DEFAULT_ACTIVITY_FACTOR) -> float:
    """每日总能量消耗 = BMR × 活动系数。"""
    if activity_factor <= 0:
        raise ValueError("活动系数必须大于 0")
    return round(bmr * activity_factor, 1)


def build_metrics(
    gender: Gender,
    height_cm: float,
    weight_kg: float,
    age: int,
    activity_factor: float = DEFAULT_ACTIVITY_FACTOR,
) -> BodyMetrics:
    """一次性算出全部派生指标。

    注意 BMI 的区间判定用的是四舍五入后的值，保证注入 prompt 的数字与结论自洽。
    """
    bmi = calc_bmi(height_cm, weight_kg)
    bmi_category = categorize_bmi(bmi)
    goal, calorie_adjust = decide_goal(bmi)
    bmr = calc_bmr(gender, height_cm, weight_kg, age)
    tdee = calc_tdee(bmr, activity_factor)
    return BodyMetrics(
        bmi=bmi,
        bmi_category=bmi_category,
        goal=goal,
        calorie_adjust=calorie_adjust,
        bmr=bmr,
        tdee=tdee,
        target_calories=round(tdee + calorie_adjust),
        protein_min_g=round(PROTEIN_PER_KG_MIN * weight_kg, 1),
        protein_max_g=round(PROTEIN_PER_KG_MAX * weight_kg, 1),
        activity_factor=activity_factor,
    )


def render_metrics_facts(metrics: BodyMetrics) -> str:
    """把计算结果渲染成注入 prompt 的事实块。"""
    return f"""# 程序预计算数据（确定性结果）
以下数值由后端程序按标准公式算出，是本次方案的唯一数据依据：
- BMI：{metrics.bmi}（区间：{metrics.bmi_category}；标准：偏瘦<18.5 / 正常18.5-23.9 / 超重24-27.9 / 肥胖≥28）
- BMR（Mifflin-St Jeor）：{metrics.bmr} kcal/天
- TDEE（活动系数 {metrics.activity_factor}）：{metrics.tdee} kcal/天
- 主目标：{metrics.goal}（每日热量调整 {metrics.calorie_adjust:+d} kcal）
- 每日目标热量：{metrics.target_calories} kcal/天
- 蛋白质目标：{metrics.protein_min_g}~{metrics.protein_max_g} g/天"""

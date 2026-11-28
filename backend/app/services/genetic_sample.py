"""遗传样本领域：在通用登记骨架上增加母样余量与留样线的核定。

样本档案里的「母样余量」是当前实物剩余量，「留样量」是不可动用的下限。
分样领用凭据从这个差值里签出（见 `app/services/aliquot.py`），
所以登记时就必须保证两个数都是非负数字，且余量不低于留样线。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService

DEFAULT_RESERVE = 2.0


def parse_milliliters(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return round(float(str(value).strip()), 3)
    except (TypeError, ValueError):
        return None


class GeneticSampleService(BaseModuleService):
    MODULE = "genetic_sample"
    ENTITY = "样本档案"
    OPERATION_TERM = "登记样本"
    LIST_FIELDS = [
        "样本编号", "来源个体", "样本类型", "采集方法", "保存条件",
        "采集人", "采集日期", "母样余量", "留样量", "备注说明",
    ]
    REQUIRED_FIELDS = ["样本编号", "来源个体", "样本类型"]
    STATUS_ORDER = ["待采集", "已采集", "已入库", "已送检"]
    ACTION_RULES = {"登记样本": "已采集", "样本入库": "已入库", "送检分析": "已送检"}
    NEGATIVE_ACTIONS = []

    def validate_create(self, values: dict[str, Any]) -> str | None:
        for field in ("母样余量", "留样量"):
            raw = values.get(field)
            if raw in (None, ""):
                continue
            parsed = parse_milliliters(raw)
            if parsed is None:
                return f"「{field}」必须是数字（毫升），当前填写：{raw}"
            if parsed < 0:
                return f"「{field}」不能为负数，当前填写：{parsed:g} 毫升"
        remaining = parse_milliliters(values.get("母样余量"))
        reserve = parse_milliliters(values.get("留样量"))
        if remaining is not None and reserve is not None and remaining < reserve:
            return (
                f"母样余量 {remaining:g} 毫升低于留样量 {reserve:g} 毫升，"
                "登记后没有可签出的分样"
            )
        return None

    def decorate_entry(self, entry: dict[str, Any], values: dict[str, Any]) -> None:
        remaining = parse_milliliters(values.get("母样余量"))
        reserve = parse_milliliters(values.get("留样量"))
        if remaining is None:
            remaining = 0.0
        if reserve is None:
            reserve = min(DEFAULT_RESERVE, remaining)
        entry["母样余量"] = remaining
        entry["留样量"] = reserve

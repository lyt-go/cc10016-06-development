"""研究成果领域：没有有效分样领用凭据的送检样本不能登记为有效成果。

凭据复核交给 `aliquot_service`：按凭据签发时冻结的母样余量/留样量走，
所以后续改母样留样规则不会让已签出的分样失效。
"""
from __future__ import annotations

from typing import Any

from app.services.aliquot import aliquot_service
from app.services.base import BaseModuleService
from app.store import store


class ResearchOutputService(BaseModuleService):
    MODULE = "research_output"
    ENTITY = "研究产出"
    OPERATION_TERM = "确认登记"
    LIST_FIELDS = [
        "成果标题", "研究主题", "作者团队", "发表渠道", "发表年份",
        "引用次数", "登记人", "分样凭据编号", "引用母样id", "引用领取量", "备注说明",
    ]
    REQUIRED_FIELDS = ["成果标题", "研究主题", "作者团队"]
    STATUS_ORDER = ["待登记", "已登记", "已发表", "已引用"]
    ACTION_RULES = {"确认登记": "已登记", "标记发表": "已发表", "记录引用": "已引用"}
    NEGATIVE_ACTIONS = []

    def validate_create(self, values: dict[str, Any]) -> str | None:
        certificate_no = str(values.get("分样凭据编号") or "").strip()
        if not certificate_no:
            return "研究成果必须引用有效的分样领用凭据，请先填写「分样凭据编号」"
        cert, reason = aliquot_service.valid_certificate(
            certificate_no,
            sample_id=values.get("引用母样id"),
            amount=values.get("引用领取量"),
        )
        if cert is None:
            return reason
        mother = store.find("genetic_sample", int(cert.get("母样id", 0)))
        if mother is None:
            return f"凭据 {cert.get('凭据编号')} 对应的母样已不存在"
        if mother.get("status") != "已送检":
            return (
                f"母样 #{mother.get('id')} 当前为「{mother.get('status')}」，"
                "只有已送检样本的分样才能登记研究成果"
            )
        return None

    def decorate_entry(self, entry: dict[str, Any], values: dict[str, Any]) -> None:
        certificate_no = str(values.get("分样凭据编号") or "").strip()
        cert, _ = aliquot_service.valid_certificate(
            certificate_no,
            sample_id=values.get("引用母样id"),
            amount=values.get("引用领取量"),
        )
        if cert is None:
            return
        entry["分样凭据编号"] = cert.get("凭据编号")
        entry["引用母样id"] = cert.get("母样id")
        entry["引用母样样本编号"] = cert.get("母样样本编号")
        entry["引用领取量"] = cert.get("领取量")
        entry["引用单位"] = cert.get("单位")
        if not str(entry.get("备注说明") or "").strip():
            entry["备注说明"] = (
                f"引用分样凭据 {cert.get('凭据编号')}：母样 #{cert.get('母样id')}，"
                f"领取 {cert.get('领取量'):g} 毫升"
            )

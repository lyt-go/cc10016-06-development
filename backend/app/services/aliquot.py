"""分样领用凭据领域逻辑。

业务约束（全部在服务层判断，路由只负责字段转交）：

1. 一张凭据只对应一份实物母样，凭据编号、母样 id、母样样本编号三者绑定。
2. 可领用量 = 母样余量 - 留样量；任何一次签发后，母样余量都不得低于留样线。
3. 同一送检编号重复提交只扣一次领用量，第二次起返回原凭据，不再动母样余量。
4. 签发时把母样余量、留样量冻结在凭据快照里；后续复核按快照走，
   即使母样当前留样规则被改，也不影响已签出凭据的有效性。
5. 回执要直接告诉成果组「可继续实验」还是「需重新申请」，后者给出下次受理量。
6. 库管可以接管、发放仍处于「待发放」的凭据。
"""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

from app.aliquot_store import aliquot_store
from app.store import store

# 允许分样的母样状态：还没采集到的样本不能签出实物分样。
ISSUABLE_SAMPLE_STATUSES = ("已采集", "已入库", "已送检")
VALID_CERT_STATUSES = ("待发放", "已发放")
EPS = 1e-9


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return None


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class AliquotService:
    def __init__(self) -> None:
        # 「同时到达两笔申请」时串行核定，避免两笔都读到同一份可领用量。
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ 读取
    def list_certificates(
        self,
        *,
        sample_id: int | None = None,
        submission_no: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = list(reversed(aliquot_store.rows()))
        if sample_id is not None:
            rows = [row for row in rows if int(row.get("母样id", 0)) == int(sample_id)]
        if submission_no:
            expected = submission_no.strip()
            rows = [row for row in rows if str(row.get("送检编号", "")).strip() == expected]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_certificate(self, entry_id: int) -> dict[str, Any] | None:
        return aliquot_store.find(entry_id)

    def _mother(self, sample_id: int) -> dict[str, Any] | None:
        return store.find("genetic_sample", int(sample_id))

    def availability(self, sample_id: int) -> dict[str, Any]:
        mother = self._mother(sample_id)
        if mother is None:
            return {"ok": False, "message": f"母样 {sample_id} 不存在"}
        remaining = _num(mother.get("母样余量"))
        reserve = _num(mother.get("留样量"))
        if remaining is None or reserve is None:
            return {
                "ok": False,
                "message": "母样缺少「母样余量」或「留样量」，无法核定分样",
                "母样id": mother.get("id"),
                "样本编号": mother.get("样本编号"),
            }
        issued = self._issued_total(int(mother["id"]))
        available = round(remaining - reserve, 3)
        return {
            "ok": True,
            "母样id": mother["id"],
            "样本编号": mother.get("样本编号"),
            "来源个体": mother.get("来源个体"),
            "母样余量": remaining,
            "留样量": reserve,
            "可领用量": max(0.0, available),
            "已签出总量": issued,
            "留样线满足": remaining + EPS >= reserve,
            "状态": mother.get("status"),
        }

    def _issued_total(self, sample_id: int) -> float:
        total = 0.0
        for row in aliquot_store.rows():
            if int(row.get("母样id", 0)) != int(sample_id):
                continue
            if row.get("status") not in VALID_CERT_STATUSES:
                continue
            amount = _num(row.get("领取量")) or 0.0
            total += amount
        return round(total, 3)

    # ------------------------------------------------------------------ 签发
    def request(
        self,
        *,
        sample_id: int,
        submission_no: str,
        amount: Any,
        team: str | None = None,
        purpose: str | None = None,
        operator: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            return self._request_locked(
                sample_id=sample_id,
                submission_no=submission_no,
                amount=amount,
                team=team,
                purpose=purpose,
                operator=operator,
            )

    def _request_locked(
        self,
        *,
        sample_id: int,
        submission_no: str,
        amount: Any,
        team: str | None,
        purpose: str | None,
        operator: str | None,
    ) -> dict[str, Any]:
        submission_no = str(submission_no or "").strip()
        requested = _num(amount)
        if not submission_no:
            return self._reject("缺少送检编号，无法核验重复提交", 申请量=requested)
        if requested is None or requested <= 0:
            return self._reject("申请领用量必须大于 0 毫升", 申请量=requested)

        mother = self._mother(sample_id)
        if mother is None:
            return self._reject(f"母样 {sample_id} 不存在，分样凭据只能绑定实物母样")

        # 同一送检编号只认第一张凭据；重提不再扣减，也不允许换母样。
        existing = aliquot_store.find_by_submission(submission_no)
        if existing is not None:
            return self._duplicate(existing, mother, requested, submission_no)

        sample_status = str(mother.get("status", ""))
        if sample_status not in ISSUABLE_SAMPLE_STATUSES:
            return self._reject(
                f"母样当前状态为「{sample_status}」，尚未采集入库，不能签出分样",
                母样=self._mother_brief(mother),
                申请量=requested,
            )

        remaining = _num(mother.get("母样余量"))
        reserve = _num(mother.get("留样量"))
        if remaining is None or reserve is None:
            return self._reject(
                "母样缺少「母样余量」或「留样量」，无法核定分样",
                母样=self._mother_brief(mother),
                申请量=requested,
            )

        available = round(remaining - reserve, 3)
        if requested > available + EPS:
            return self._reject(
                f"申请 {requested:g} 毫升超出可领用量 {max(0.0, available):g} 毫升"
                f"（母样余量 {remaining:g} - 留样量 {reserve:g}）",
                母样=self._mother_brief(mother),
                申请量=requested,
                可受理量=max(0.0, available),
                需补足=round(max(0.0, requested - available), 3),
            )

        after = round(remaining - requested, 3)
        if after + EPS < reserve:
            # 双保险：即使浮点误差也不允许击穿留样线。
            return self._reject(
                f"签发后母样余量 {after:g} 毫升将低于留样线 {reserve:g} 毫升",
                母样=self._mother_brief(mother),
                申请量=requested,
                可受理量=max(0.0, available),
            )

        cert = aliquot_store.add({
            "母样id": mother["id"],
            "母样样本编号": str(mother.get("样本编号", "")),
            "母样来源个体": str(mother.get("来源个体", "")),
            "送检编号": submission_no,
            "领取量": requested,
            "单位": "毫升",
            "领用组": team or "未指定",
            "用途": purpose or "遗传分析",
            "status": "待发放",
            "pending": True,
            "abnormal": False,
            "签发人": operator or "系统",
            "签发时间": _now(),
            # 快照：后续复核只认这几个数，不再回读母样当前留样规则。
            "签发时母样余量": remaining,
            "签发时留样量": reserve,
            "签发后母样余量": after,
        })
        mother["母样余量"] = after
        issued_total = self._issued_total(int(mother["id"]))

        return {
            "ok": True,
            "结论": "可继续实验",
            "可继续实验": True,
            "重复提交": False,
            "本次扣减量": requested,
            "message": (
                f"已签出分样 {requested:g} 毫升，母样余量 {after:g} 毫升，"
                f"留样 {reserve:g} 毫升保留完整"
            ),
            "凭据": cert,
            "母样": self._mother_brief(mother),
            "申请量": requested,
            "已签出总量": issued_total,
            "剩余可领用量": round(max(0.0, after - reserve), 3),
            "留样线满足": after + EPS >= reserve,
        }

    def _duplicate(
        self,
        existing: dict[str, Any],
        mother: dict[str, Any],
        requested: float,
        submission_no: str,
    ) -> dict[str, Any]:
        if existing.get("status") not in VALID_CERT_STATUSES:
            return self._reject(
                f"送检编号 {submission_no} 的原凭据已失效（{existing.get('status')}），请重新申请",
                母样=self._mother_brief(mother),
                申请量=requested,
            )
        if int(existing.get("母样id", 0)) != int(mother["id"]):
            return {
                "ok": False,
                "结论": "需重新申请",
                "可继续实验": False,
                "重复提交": True,
                "未获配": True,
                "本次扣减量": 0.0,
                "message": (
                    f"送检编号 {submission_no} 已绑定母样 "
                    f"#{existing.get('母样id')}（{existing.get('母样样本编号')}），"
                    "凭据只能用于对应的实物母样"
                ),
                "凭据": existing,
                "申请量": requested,
                "原领取量": existing.get("领取量"),
            }

        remaining = _num(mother.get("母样余量")) or 0.0
        reserve = _num(mother.get("留样量")) or 0.0
        message = "该送检编号已受理，沿用原凭据，未重复扣减领用量"
        amount_conflict = abs(requested - float(existing.get("领取量") or 0.0)) > EPS
        if amount_conflict:
            message += (
                f"；本次申请 {requested:g} 毫升与原凭据 "
                f"{float(existing.get('领取量') or 0.0):g} 毫升不一致，以原凭据为准"
            )
        return {
            "ok": True,
            "结论": "可继续实验",
            "可继续实验": True,
            "重复提交": True,
            "本次扣减量": 0.0,
            "message": message,
            "凭据": existing,
            "母样": self._mother_brief(mother),
            "申请量": requested,
            "原领取量": existing.get("领取量"),
            "已签出总量": self._issued_total(int(mother["id"])),
            "剩余可领用量": round(max(0.0, remaining - reserve), 3),
            "留样线满足": remaining + EPS >= reserve,
        }

    def _reject(
        self,
        message: str,
        *,
        母样: dict[str, Any] | None = None,
        申请量: float | None = None,
        可受理量: float | None = None,
        需补足: float | None = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "ok": False,
            "结论": "需重新申请",
            "可继续实验": False,
            "未获配": True,
            "重复提交": False,
            "本次扣减量": 0.0,
            "message": message,
            "凭据": None,
            "申请量": 申请量,
        }
        if 母样 is not None:
            result["母样"] = 母样
        if 申请量 is not None:
            result["下次受理"] = {
                "可受理量": round(max(0.0, 可受理量 or 0.0), 3),
                "需补足": round(max(0.0, 需补足 or 0.0), 3),
                "说明": "待可领用量补足或调整留样规则后重新提交申请",
            }
        return result

    def _mother_brief(self, mother: dict[str, Any]) -> dict[str, Any]:
        remaining = _num(mother.get("母样余量")) or 0.0
        reserve = _num(mother.get("留样量")) or 0.0
        return {
            "母样id": mother.get("id"),
            "样本编号": mother.get("样本编号"),
            "来源个体": mother.get("来源个体"),
            "母样余量": remaining,
            "留样量": reserve,
            "可领用量": round(max(0.0, remaining - reserve), 3),
            "状态": mother.get("status"),
        }

    # ------------------------------------------------------------------ 库管
    def takeover(self, cert_id: int, custodian: str) -> tuple[dict[str, Any] | None, str]:
        cert = aliquot_store.find(cert_id)
        if cert is None:
            return None, f"分样凭据 {cert_id} 不存在"
        if cert.get("status") != "待发放":
            return None, f"凭据 {cert.get('凭据编号')} 当前为「{cert.get('status')}」，无需接管"
        name = str(custodian or "").strip()
        if not name:
            return None, "接管人不能为空"
        cert["接管人"] = name
        cert["pending"] = True
        return cert, f"库管 {name} 已接管尚未发出的分样 {cert.get('领取量'):g} 毫升"

    def release(self, cert_id: int, custodian: str) -> tuple[dict[str, Any] | None, str]:
        cert = aliquot_store.find(cert_id)
        if cert is None:
            return None, f"分样凭据 {cert_id} 不存在"
        if cert.get("status") == "已发放":
            return cert, f"凭据 {cert.get('凭据编号')} 已发放，无需重复操作"
        if cert.get("status") != "待发放":
            return None, f"凭据 {cert.get('凭据编号')} 当前为「{cert.get('status')}」，不能发放"
        name = str(custodian or "").strip()
        if not name:
            return None, "发放人/领用人不能为空"
        cert["status"] = "已发放"
        cert["pending"] = False
        cert["发放人"] = name
        cert["发放时间"] = _now()
        return cert, (
            f"分样 {cert.get('领取量'):g} 毫升已发放给 {cert.get('领用组')}，"
            f"经手人 {name}"
        )

    # ------------------------------------------------------------------ 复核
    def valid_certificate(
        self,
        certificate_no: str | None,
        *,
        sample_id: Any = None,
        amount: Any = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """按凭据签发快照复核，不看母样当前留样规则。"""
        cert_no = str(certificate_no or "").strip()
        if not cert_no:
            return None, "缺少分样领用凭据编号"
        cert = aliquot_store.find_by_no(cert_no)
        if cert is None:
            return None, f"分样领用凭据 {cert_no} 不存在"
        if cert.get("status") not in VALID_CERT_STATUSES:
            return None, f"分样领用凭据 {cert_no} 当前为「{cert.get('status')}」，已失效"
        if sample_id not in (None, ""):
            try:
                expected_id = int(sample_id)
            except (TypeError, ValueError):
                return None, f"母样 {sample_id} 不是有效编号"
            if expected_id != int(cert.get("母样id", 0)):
                return None, (
                    f"凭据 {cert_no} 只对应母样 #{cert.get('母样id')}"
                    f"（{cert.get('母样样本编号')}），不能用于母样 #{expected_id}"
                )
        if amount not in (None, ""):
            requested = _num(amount)
            issued = _num(cert.get("领取量"))
            if requested is None or issued is None or abs(requested - issued) > EPS:
                return None, (
                    f"领取量不一致：凭据 {cert_no} 签发量为 "
                    f"{issued:g} 毫升，本次引用 {requested} 毫升"
                )

        # 快照自检：签发时已守住留样线，之后改规则不影响这张凭据。
        snapshot_remaining = _num(cert.get("签发后母样余量"))
        snapshot_reserve = _num(cert.get("签发时留样量"))
        if snapshot_remaining is None or snapshot_reserve is None:
            return None, f"凭据 {cert_no} 缺少签发快照，无法复核"
        if snapshot_remaining + EPS < snapshot_reserve:
            return None, f"凭据 {cert_no} 签发时已击穿留样线，不能作为有效分样"
        return cert, "凭据有效"

    def verify(
        self,
        certificate_no: str,
        *,
        sample_id: Any = None,
        amount: Any = None,
    ) -> dict[str, Any]:
        cert = aliquot_store.find_by_no(certificate_no)
        if cert is None:
            return {"ok": False, "message": f"分样领用凭据 {certificate_no} 不存在"}
        mother = self._mother(int(cert.get("母样id", 0))) or {}
        valid, reason = self.valid_certificate(
            certificate_no, sample_id=sample_id, amount=amount)
        return {
            "ok": valid is not None,
            "message": reason,
            "凭据编号": cert.get("凭据编号"),
            "原母样id": cert.get("母样id"),
            "原母样样本编号": cert.get("母样样本编号"),
            "领取量": cert.get("领取量"),
            "单位": cert.get("单位"),
            "凭据状态": cert.get("status"),
            "签发时母样余量": cert.get("签发时母样余量"),
            "签发时留样量": cert.get("签发时留样量"),
            "签发后母样余量": cert.get("签发后母样余量"),
            "当前母样余量": _num(mother.get("母样余量")),
            "当前留样量": _num(mother.get("留样量")),
            "复核依据": "按凭据签发时冻结的母样余量与留样量复核；当前留样规则仅作展示",
            "留样线满足": (
                (_num(cert.get("签发后母样余量")) or 0.0) + EPS
                >= (_num(cert.get("签发时留样量")) or 0.0)
            ),
        }


aliquot_service = AliquotService()

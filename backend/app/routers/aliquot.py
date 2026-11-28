"""分样领用凭据接口：申请、查询、库管接管与复核。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.aliquot import aliquot_service

router = APIRouter(prefix="/api/aliquot", tags=["分样领用凭据"])


class AliquotRequest(BaseModel):
    sample_id: int
    submission_no: str
    amount: float
    team: str | None = None
    purpose: str | None = None
    operator: str | None = None


class CustodianPayload(BaseModel):
    custodian: str = Field(min_length=1)


@router.get("/availability")
def get_availability(sample_id: int) -> dict[str, Any]:
    """库管核定某份实物母样当前还能签出多少。"""
    result = aliquot_service.availability(sample_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


@router.get("")
def list_certificates(
    sample_id: int | None = None,
    submission_no: str | None = None,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> dict[str, Any]:
    items, total = aliquot_service.list_certificates(
        sample_id=sample_id, submission_no=submission_no,
        status=status, page=page, size=size)
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/verify/by-no")
def verify_by_no(
    certificate_no: str,
    sample_id: int | None = None,
    amount: float | None = None,
) -> dict[str, Any]:
    """按凭据编号复核，成果组登记时用这个入口。"""
    result = aliquot_service.verify(
        certificate_no, sample_id=sample_id, amount=amount)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


@router.get("/{cert_id}")
def get_certificate(cert_id: int) -> dict[str, Any]:
    cert = aliquot_service.get_certificate(cert_id)
    if cert is None:
        raise HTTPException(status_code=404, detail=f"分样领用凭据 {cert_id} 不存在")
    return cert


@router.post("/requests")
def create_request(payload: AliquotRequest) -> dict[str, Any]:
    """提交一笔分样领用申请；拒绝时也返回结构化回执，说明下次受理量。"""
    return aliquot_service.request(
        sample_id=payload.sample_id,
        submission_no=payload.submission_no,
        amount=payload.amount,
        team=payload.team,
        purpose=payload.purpose,
        operator=payload.operator,
    )


@router.post("/{cert_id}/takeover")
def takeover(cert_id: int, payload: CustodianPayload) -> dict[str, Any]:
    cert, message = aliquot_service.takeover(cert_id, payload.custodian)
    if cert is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "certificate": cert}


@router.post("/{cert_id}/release")
def release(cert_id: int, payload: CustodianPayload) -> dict[str, Any]:
    cert, message = aliquot_service.release(cert_id, payload.custodian)
    if cert is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "certificate": cert}


@router.get("/{cert_id}/verify")
def verify(
    cert_id: int,
    sample_id: int | None = None,
    amount: float | None = None,
) -> dict[str, Any]:
    """按凭据签发快照复核，可同时校验原母样与领取量。"""
    cert = aliquot_service.get_certificate(cert_id)
    if cert is None:
        raise HTTPException(status_code=404, detail=f"分样领用凭据 {cert_id} 不存在")
    return aliquot_service.verify(
        str(cert.get("凭据编号")), sample_id=sample_id, amount=amount)

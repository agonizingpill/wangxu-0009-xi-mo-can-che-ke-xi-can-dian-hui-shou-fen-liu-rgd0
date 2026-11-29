"""Collect individual fold samples under a physical cart ticket.

Readings arrive per scan, not per mat: a mat may be scanned several times and a
reading captured offline may be uploaded late.  ``POST /handovers/{id}/mats``
logs one scan and returns the mat's current (earliest-scan) reading.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query

from core.access import allow
from core.db import transaction
from domain import intake
from domain.contracts import Handover, Mat

router = APIRouter(prefix="/handovers", tags=["Cart handover"])


@router.get("")
def list_handovers(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0, _=Depends(allow()),
):
    with transaction() as conn:
        return {"items": intake.handovers(conn, limit, offset)}


@router.post("", status_code=201)
def open_handover(form: Handover, _=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return intake.add_handover(conn, form)


@router.get("/{handover_id}/mats")
def mat_ledger(handover_id: int, _=Depends(allow())):
    with transaction() as conn:
        return {
            "handover": intake.handover(conn, handover_id),
            "mats": intake.mats(conn, handover_id),
        }


@router.get("/{handover_id}/mats/{mat_tag}/scans")
def mat_scans(handover_id: int, mat_tag: str, _=Depends(allow())):
    with transaction() as conn:
        return {"items": intake.scan_ledger(conn, handover_id, mat_tag)}


@router.get("/{handover_id}/scans")
def all_scans(handover_id: int, _=Depends(allow())):
    with transaction() as conn:
        return {"items": intake.scan_ledger(conn, handover_id)}


@router.post("/{handover_id}/mats", status_code=201)
def add_mat(
    handover_id: int, form: Mat, _=Depends(allow("admin", "operator")),
    idempotency_key: Annotated[str | None, Header(max_length=64)] = None,
):
    with transaction() as conn:
        return intake.record_scan(conn, handover_id, form, client_ref=idempotency_key)


@router.post("/{handover_id}/seal")
def seal(handover_id: int, _=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return intake.seal(conn, handover_id)

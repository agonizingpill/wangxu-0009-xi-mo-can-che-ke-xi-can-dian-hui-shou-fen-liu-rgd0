"""Collect individual fold samples under a physical cart ticket."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query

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
        return {"handover": intake.handover(conn, handover_id), "mats": intake.mats(conn, handover_id)}


@router.post("/{handover_id}/mats", status_code=201)
def add_mat(handover_id: int, form: Mat, _=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return intake.add_mat(conn, handover_id, form)


@router.post("/{handover_id}/seal")
def seal(handover_id: int, _=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return intake.seal(conn, handover_id)

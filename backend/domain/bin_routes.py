"""Bin slotting and verified dispatch actions."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import dispatch, sorting
from domain.contracts import Assignment, Bin, Dispatch

router = APIRouter(prefix="/handovers", tags=["Bin sorting and custody"])


@router.get("/{handover_id}/bins")
def index(handover_id: int, _=Depends(allow())):
    with transaction() as conn:
        return {"items": sorting.used_bins(conn, handover_id)}


@router.post("/{handover_id}/bins", status_code=201)
def add(handover_id: int, body: Bin, _=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return sorting.add_bin(conn, handover_id, body)


@router.put("/{handover_id}/mats/{mat_id}/bin")
def allocate(handover_id: int, mat_id: int, body: Assignment, _=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return sorting.assign(conn, handover_id, mat_id, body.bin_id)


@router.post("/{handover_id}/bins/{bin_id}/dispatch", status_code=201)
def hand_off(handover_id: int, bin_id: int, body: Dispatch, user=Depends(allow("admin"))):
    with transaction() as conn:
        return dispatch.hand_off(conn, handover_id, bin_id, body, user["id"])

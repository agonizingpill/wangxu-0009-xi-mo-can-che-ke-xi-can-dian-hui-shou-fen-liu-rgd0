"""Reference admission and batch screening from the cart ledger."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from domain import reference_bank, scores
from domain.contracts import Material, ReferenceSample

router = APIRouter(tags=["Reference and screening"])


@router.get("/fold-references/{material}")
def references(material: Material, limit: Annotated[int, Query(ge=1, le=40)] = 20, _=Depends(allow())):
    with transaction() as conn:
        return {"material": material, "items": reference_bank.references(conn, material, limit)}


@router.post("/fold-references", status_code=201)
def new_reference(form: ReferenceSample, _=Depends(allow("admin"))):
    with transaction() as conn:
        return reference_bank.add_reference(conn, form)


@router.post("/handovers/{handover_id}/screen", status_code=202)
def start(handover_id: int, _=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return scores.request_screen(conn, handover_id)

"""Register replacement rulers and fit their conversion to the original ruler."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from core.errors import DomainError
from domain import fold_scale
from domain.contracts import FoldScale, FoldScalePair, Material

router = APIRouter(tags=["Fold ruler calibration"])


@router.get("/fold-scales")
def index(_=Depends(allow())):
    with transaction() as conn:
        return {"items": fold_scale.scales(conn)}


@router.post("/fold-scales", status_code=201)
def register(form: FoldScale, _=Depends(allow("admin"))):
    with transaction() as conn:
        return fold_scale.add_scale(conn, form)


@router.get("/fold-scales/{scale_code}/pairs")
def list_pairs(
    scale_code: str, material: Material | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 200, _=Depends(allow()),
):
    with transaction() as conn:
        scale = fold_scale.find_scale(conn, scale_code)
        return {"scale": scale, "items": fold_scale.pairs(conn, scale["id"], material)[:limit]}


@router.post("/fold-scales/{scale_code}/pairs", status_code=201)
def new_pair(scale_code: str, form: FoldScalePair, _=Depends(allow("admin"))):
    if form.scale_code not in (None, scale_code):
        raise DomainError(409, "The scale code in the body does not match the path")
    form = form.model_copy(update={"scale_code": scale_code})
    with transaction() as conn:
        return fold_scale.add_pair(conn, form)


@router.get("/fold-scales/{scale_code}/profiles")
def profiles(scale_code: str, _=Depends(allow())):
    with transaction() as conn:
        scale = fold_scale.find_scale(conn, scale_code)
        rows = conn.execute(
            "SELECT * FROM fold_scale_profiles WHERE scale_id=%s ORDER BY material", (scale["id"],)
        ).fetchall()
        return {"scale": scale, "items": rows}

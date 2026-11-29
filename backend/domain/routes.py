"""Cart intake, fold screening and dispatch API."""
from fastapi import APIRouter

from domain import bin_routes, intake_routes, scale_routes, score_routes

router = APIRouter()
for api in (intake_routes, scale_routes, score_routes, bin_routes):
    router.include_router(api.router)

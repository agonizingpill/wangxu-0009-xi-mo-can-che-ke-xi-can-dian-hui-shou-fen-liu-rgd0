"""Dispatch the queued clean-reference scoring job."""
from core.errors import DomainError
from domain.scores import KIND, screen


def run(conn, kind, payload):
    if kind == KIND:
        return screen(conn, payload["handover_id"], payload["references"])
    raise DomainError(422, "Unsupported folds scoring task")

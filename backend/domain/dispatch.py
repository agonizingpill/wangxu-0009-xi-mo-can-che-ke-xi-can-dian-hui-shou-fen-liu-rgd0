"""Capture custody proof for each bin and close a handover only when every mat leaves."""
from core.errors import DomainError
from domain.intake import handover
from domain.sorting import get_bin, loaded_count


def hand_off(conn, handover_id, bin_id, form, reviewer):
    batch = handover(conn, handover_id, lock=True)
    if batch["stage"] != "sorting":
        raise DomainError(409, "The cart is not ready for bin dispatch")
    selected = get_bin(conn, handover_id, bin_id)
    if selected["dispatched_at"]:
        raise DomainError(409, "The bin already has a dispatch receipt")
    allocated = conn.execute(
        "SELECT count(*) AS count FROM bin_allocations WHERE handover_id=%s", (handover_id,)
    ).fetchone()["count"]
    if allocated != batch["expected_mats"]:
        raise DomainError(409, "Assign all mats on the collection ticket before dispatch")
    contents = loaded_count(conn, bin_id)
    if contents > selected["capacity"] or form.checked_count > selected["capacity"]:
        raise DomainError(409, "Do not dispatch a count above the wash bin capacity")
    if form.checked_count != contents:
        raise DomainError(409, "Physical count and current wash bin load differ")
    receipt = conn.execute(
        """
        INSERT INTO bin_dispatches(bin_id,waybill,receiver,checked_count,checked_by)
        VALUES (%(bin_id)s,%(waybill)s,%(receiver)s,%(checked_count)s,%(reviewer)s) RETURNING *
        """,
        {**form.model_dump(), "bin_id": bin_id, "reviewer": reviewer},
    ).fetchone()
    remaining = conn.execute(
        """
        SELECT count(*) AS mats FROM bin_allocations a
        WHERE a.handover_id=%s AND NOT EXISTS (SELECT 1 FROM bin_dispatches d WHERE d.bin_id=a.bin_id)
        """,
        (handover_id,),
    ).fetchone()["mats"]
    if not remaining:
        conn.execute("UPDATE mat_handovers SET stage='dispatched',dispatched_at=now() WHERE id=%s", (handover_id,))
    return {"receipt": receipt, "mats_waiting_for_dispatch": remaining}

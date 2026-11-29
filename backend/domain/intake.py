"""Open or seal a handover against its original expected mat quantity."""
from core.errors import DomainError


def handover(conn, handover_id, *, lock=False):
    suffix = " FOR UPDATE" if lock else ""
    item = conn.execute("SELECT * FROM mat_handovers WHERE id=%s" + suffix, (handover_id,)).fetchone()
    if item is None:
        raise DomainError(404, "Mat handover not found")
    return item


def add_handover(conn, form, *, seed=False):
    conflict = " ON CONFLICT(handover_code) DO NOTHING" if seed else ""
    row = conn.execute(
        """
        INSERT INTO mat_handovers(handover_code,cart_name,collection_ticket,expected_mats)
        VALUES (%(handover_code)s,%(cart_name)s,%(collection_ticket)s,%(expected_mats)s)
        """ + conflict + " RETURNING *",
        form.model_dump(),
    ).fetchone()
    return row or conn.execute(
        "SELECT * FROM mat_handovers WHERE handover_code=%s", (form.handover_code,)
    ).fetchone()


def handovers(conn, limit, offset):
    return conn.execute(
        """
        SELECT h.*, (SELECT count(*) FROM returned_mats m WHERE m.handover_id=h.id) AS mats_received
        FROM mat_handovers h ORDER BY h.id DESC LIMIT %s OFFSET %s
        """,
        (limit, offset),
    ).fetchall()


def received_count(conn, handover_id):
    return conn.execute("SELECT count(*) AS mats FROM returned_mats WHERE handover_id=%s", (handover_id,)).fetchone()["mats"]


def add_mat(conn, handover_id, form, *, seed=False):
    batch = handover(conn, handover_id, lock=True)
    if seed and conn.execute(
        "SELECT 1 FROM returned_mats WHERE handover_id=%s AND mat_tag=%s", (handover_id, form.mat_tag)
    ).fetchone() is not None:
        return None
    if batch["stage"] != "collecting":
        raise DomainError(409, "The collection ticket has been sealed")
    if received_count(conn, handover_id) >= batch["expected_mats"]:
        raise DomainError(409, "Received mat count already meets the ticket quantity")
    return conn.execute(
        """
        INSERT INTO returned_mats(handover_id,mat_tag,material,fold_darkness,residue_mg,wet,visible_soil)
        VALUES (%(handover_id)s,%(mat_tag)s,%(material)s,%(fold_darkness)s,%(residue_mg)s,%(wet)s,%(visible_soil)s)
        RETURNING *
        """,
        {"handover_id": handover_id, **form.model_dump()},
    ).fetchone()


def mats(conn, handover_id):
    handover(conn, handover_id)
    return conn.execute(
        """
        SELECT m.*, s.lane AS suggested_lane,s.reason,s.log_density,s.clean_threshold,a.bin_id
        FROM returned_mats m LEFT JOIN fold_screenings s ON s.mat_id=m.id
        LEFT JOIN bin_allocations a ON a.mat_id=m.id
        WHERE m.handover_id=%s ORDER BY m.mat_tag
        """,
        (handover_id,),
    ).fetchall()


def seal(conn, handover_id):
    batch = handover(conn, handover_id, lock=True)
    if batch["stage"] != "collecting":
        raise DomainError(409, "Only a collecting handover can be sealed")
    if received_count(conn, handover_id) != batch["expected_mats"]:
        raise DomainError(409, "Reconcile mat tags with the full collection ticket before sealing")
    return conn.execute(
        "UPDATE mat_handovers SET stage='sealed',collection_sealed_at=now() WHERE id=%s RETURNING *",
        (handover_id,),
    ).fetchone()

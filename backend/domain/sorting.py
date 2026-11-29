"""Allocate reconciled mats to compatible wash bins with capacity guards."""
from core.errors import DomainError
from domain.intake import handover


def add_bin(conn, handover_id, form, *, seed=False):
    batch = handover(conn, handover_id, lock=True)
    if batch["stage"] == "dispatched" and not seed:
        raise DomainError(409, "The mat handover has already left the cart")
    conflict = " ON CONFLICT(handover_id,bin_code) DO NOTHING" if seed else ""
    return conn.execute(
        """
        INSERT INTO wash_bins(handover_id,bin_code,material,lane,capacity)
        VALUES (%(handover_id)s,%(bin_code)s,%(material)s,%(lane)s,%(capacity)s)
        """ + conflict + " RETURNING *",
        {**form.model_dump(), "handover_id": handover_id},
    ).fetchone()


def loaded_count(conn, bin_id):
    return conn.execute(
        "SELECT count(*) AS mats FROM bin_allocations WHERE bin_id=%s", (bin_id,)
    ).fetchone()["mats"]


def used_bins(conn, handover_id):
    handover(conn, handover_id)
    return conn.execute(
        """
        SELECT b.*,(SELECT count(*) FROM bin_allocations a WHERE a.bin_id=b.id) AS loaded_mats,
               d.waybill,d.receiver,d.checked_count,d.dispatched_at
        FROM wash_bins b LEFT JOIN bin_dispatches d ON d.bin_id=b.id
        WHERE b.handover_id=%s ORDER BY b.bin_code
        """,
        (handover_id,),
    ).fetchall()


def get_bin(conn, handover_id, bin_id):
    row = conn.execute(
        """SELECT b.*, d.dispatched_at FROM wash_bins b LEFT JOIN bin_dispatches d ON d.bin_id=b.id
           WHERE b.handover_id=%s AND b.id=%s""",
        (handover_id, bin_id),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Bin is not registered to this cart handover")
    return row


def permit_lane(suggested, destination):
    allowed = {
        "wet_rewash": {"wet_rewash"},
        "dry_rewash": {"dry_rewash"},
        "clean": {"clean", "dry_rewash"},
    }
    if destination not in allowed[suggested]:
        raise DomainError(409, "The mat must stay in its wet or dry handling lane")


def assign(conn, handover_id, mat_id, bin_id):
    batch = handover(conn, handover_id, lock=True)
    if batch["stage"] != "sorting":
        raise DomainError(409, "The handover must be in active sorting to allocate mats")
    mat = conn.execute(
        """
        SELECT m.handover_id,m.material,s.lane,a.bin_id AS previous_bin
        FROM returned_mats m JOIN fold_screenings s ON s.mat_id=m.id
        LEFT JOIN bin_allocations a ON a.mat_id=m.id
        WHERE m.handover_id=%s AND m.id=%s
        """,
        (handover_id, mat_id),
    ).fetchone()
    if mat is None:
        raise DomainError(404, "Screened mat not found on this cart")
    destination = get_bin(conn, handover_id, bin_id)
    if destination["dispatched_at"]:
        raise DomainError(409, "This bin has already been dispatched")
    if mat["material"] != destination["material"]:
        raise DomainError(409, "A wash bin cannot mix mat materials")
    permit_lane(mat["lane"], destination["lane"])
    previous = mat["previous_bin"]
    if previous == bin_id:
        return {"mat_id": mat_id, "bin_id": bin_id, "loaded_mats": loaded_count(conn, bin_id)}
    if previous is not None and get_bin(conn, handover_id, previous)["dispatched_at"]:
        raise DomainError(409, "Dispatched mats cannot be moved")
    if loaded_count(conn, bin_id) >= destination["capacity"]:
        raise DomainError(409, "Wash bin is full")
    conn.execute(
        """
        INSERT INTO bin_allocations(mat_id,bin_id,handover_id,material) VALUES (%s,%s,%s,%s)
        ON CONFLICT (mat_id) DO UPDATE SET bin_id=excluded.bin_id
        """,
        (mat_id, bin_id, handover_id, mat["material"]),
    )
    return {"mat_id": mat_id, "bin_id": bin_id, "loaded_mats": loaded_count(conn, bin_id)}

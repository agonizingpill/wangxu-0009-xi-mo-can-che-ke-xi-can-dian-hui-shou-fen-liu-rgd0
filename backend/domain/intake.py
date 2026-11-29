"""Open or seal a handover against its original expected mat quantity.

A mat can be scanned more than once (rescan, or an offline reading that arrives
late).  Every scan is kept as a ``mat_scans`` row; the mat's effective reading
comes from the earliest captured scan for its tag.  A tag is received as soon
as at least one scan exists, and retries with the same ``client_ref`` are
idempotent so they never inflate the received count.
"""
from core.errors import DomainError
from domain import fold_scale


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


def chosen_scan(conn, handover_id, mat_tag):
    return conn.execute(
        """
        SELECT * FROM mat_scans WHERE handover_id=%s AND mat_tag=%s
        ORDER BY captured_at,received_at,id LIMIT 1
        """,
        (handover_id, mat_tag),
    ).fetchone()


def convert_scan(conn, scan):
    scale = conn.execute("SELECT * FROM fold_scales WHERE id=%s", (scan["scale_id"],)).fetchone()
    profile_row = fold_scale.profile(conn, scan["scale_id"], scan["material"])
    return fold_scale.convert_reading(
        scale, profile_row, scan["raw_fold_darkness"], scan["raw_residue_mg"]
    )


def convert_and_store(conn, scan):
    """Convert one scan in place and return its (fold, residue, status)."""
    fold, residue, status = convert_scan(conn, scan)
    conn.execute(
        "UPDATE mat_scans SET converted_fold_darkness=%s,converted_residue_mg=%s,"
        "conversion_status=%s WHERE id=%s",
        (fold, residue, status, scan["id"]),
    )
    return fold, residue, status


def recompute_mat(conn, handover_id, mat_tag):
    """Refresh the live reading of a mat from its earliest scan."""
    scan = chosen_scan(conn, handover_id, mat_tag)
    if scan is None:
        return None
    fold, residue, status = convert_and_store(conn, scan)
    return conn.execute(
        """
        UPDATE returned_mats SET
            material=%(material)s,
            scale_id=%(scale_id)s,
            raw_fold_darkness=%(raw_fold_darkness)s,
            raw_residue_mg=%(raw_residue_mg)s,
            fold_darkness=%(fold_darkness)s,
            residue_mg=%(residue_mg)s,
            wet=%(wet)s,
            visible_soil=%(visible_soil)s,
            captured_at=%(captured_at)s,
            received_at=%(received_at)s,
            conversion_status=%(conversion_status)s,
            chosen_scan_id=%(chosen_scan_id)s
        WHERE handover_id=%(handover_id)s AND mat_tag=%(mat_tag)s
        RETURNING *
        """,
        {
            "handover_id": handover_id,
            "mat_tag": mat_tag,
            "material": scan["material"],
            "scale_id": scan["scale_id"],
            "raw_fold_darkness": scan["raw_fold_darkness"],
            "raw_residue_mg": scan["raw_residue_mg"],
            "fold_darkness": fold,
            "residue_mg": residue,
            "wet": scan["wet"],
            "visible_soil": scan["visible_soil"],
            "captured_at": scan["captured_at"],
            "received_at": scan["received_at"],
            "conversion_status": status,
            "chosen_scan_id": scan["id"],
        },
    ).fetchone()


def _existing_mat(conn, handover_id, mat_tag):
    return conn.execute(
        "SELECT * FROM returned_mats WHERE handover_id=%s AND mat_tag=%s",
        (handover_id, mat_tag),
    ).fetchone()


def record_scan(conn, handover_id, form, *, seed=False, client_ref=None):
    """Record one capture (possibly a late/offline upload) and refresh the mat."""
    batch = handover(conn, handover_id, lock=True)
    if seed and _existing_mat(conn, handover_id, form.mat_tag) is not None:
        return None

    ref = client_ref if client_ref is not None else getattr(form, "client_ref", None)
    if ref is not None:
        prior = conn.execute(
            "SELECT mat_tag FROM mat_scans WHERE handover_id=%s AND client_ref=%s",
            (handover_id, ref),
        ).fetchone()
        if prior is not None:
            # A retried upload: never add a scan or a mat.  Return current state
            # even if the ticket has meanwhile sealed.
            row = _existing_mat(conn, handover_id, prior["mat_tag"])
            if row is None:
                raise DomainError(404, "The repeated upload refers to a mat not on this ticket")
            return row

    if batch["stage"] != "collecting":
        raise DomainError(409, "The collection ticket has been sealed")

    scale = fold_scale.find_scale(conn, getattr(form, "scale_code", None))
    captured_at = getattr(form, "captured_at", None) or conn.execute("SELECT now() AS now").fetchone()["now"]

    already = _existing_mat(conn, handover_id, form.mat_tag) is not None
    if not already and received_count(conn, handover_id) >= batch["expected_mats"]:
        raise DomainError(409, "Received mat count already meets the ticket quantity")

    scan = conn.execute(
        """
        INSERT INTO mat_scans(handover_id,mat_tag,material,scale_id,raw_fold_darkness,
            raw_residue_mg,wet,visible_soil,captured_at,client_ref)
        VALUES (%(handover_id)s,%(mat_tag)s,%(material)s,%(scale_id)s,%(raw_fold_darkness)s,
            %(raw_residue_mg)s,%(wet)s,%(visible_soil)s,%(captured_at)s,%(client_ref)s)
        RETURNING *
        """,
        {
            "handover_id": handover_id,
            "mat_tag": form.mat_tag,
            "material": form.material,
            "scale_id": scale["id"],
            "raw_fold_darkness": form.fold_darkness,
            "raw_residue_mg": form.residue_mg,
            "wet": form.wet,
            "visible_soil": form.visible_soil,
            "captured_at": captured_at,
            "client_ref": ref,
        },
    ).fetchone()
    convert_and_store(conn, scan)

    if already:
        return recompute_mat(conn, handover_id, form.mat_tag)

    chosen = chosen_scan(conn, handover_id, form.mat_tag)
    fold, residue, status = convert_and_store(conn, chosen)
    return conn.execute(
        """
        INSERT INTO returned_mats(handover_id,mat_tag,material,fold_darkness,residue_mg,
            wet,visible_soil,raw_fold_darkness,raw_residue_mg,scale_id,captured_at,
            received_at,conversion_status,chosen_scan_id)
        VALUES (%(handover_id)s,%(mat_tag)s,%(material)s,%(fold_darkness)s,%(residue_mg)s,
            %(wet)s,%(visible_soil)s,%(raw_fold_darkness)s,%(raw_residue_mg)s,%(scale_id)s,
            %(captured_at)s,%(received_at)s,%(conversion_status)s,%(chosen_scan_id)s)
        RETURNING *
        """,
        {
            "handover_id": handover_id,
            "mat_tag": form.mat_tag,
            "material": chosen["material"],
            "fold_darkness": fold,
            "residue_mg": residue,
            "wet": chosen["wet"],
            "visible_soil": chosen["visible_soil"],
            "raw_fold_darkness": chosen["raw_fold_darkness"],
            "raw_residue_mg": chosen["raw_residue_mg"],
            "scale_id": chosen["scale_id"],
            "captured_at": chosen["captured_at"],
            "received_at": chosen["received_at"],
            "conversion_status": status,
            "chosen_scan_id": chosen["id"],
        },
    ).fetchone()


def add_mat(conn, handover_id, form, *, seed=False):
    client_ref = f"seed:{form.mat_tag}" if seed else None
    return record_scan(conn, handover_id, form, seed=seed, client_ref=client_ref)


def mats(conn, handover_id):
    handover(conn, handover_id)
    return conn.execute(
        """
        SELECT m.*, s.lane AS suggested_lane,s.reason,s.log_density,s.clean_threshold,a.bin_id,
               sc.scale_code,ss.scale_code AS sealed_scale_code
        FROM returned_mats m LEFT JOIN fold_screenings s ON s.mat_id=m.id
        LEFT JOIN bin_allocations a ON a.mat_id=m.id
        LEFT JOIN fold_scales sc ON sc.id=m.scale_id
        LEFT JOIN fold_scales ss ON ss.id=m.sealed_scale_id
        WHERE m.handover_id=%s ORDER BY m.mat_tag
        """,
        (handover_id,),
    ).fetchall()


def scan_ledger(conn, handover_id, mat_tag=None):
    handover(conn, handover_id)
    if mat_tag is None:
        return conn.execute(
            """
            SELECT s.*,sc.scale_code FROM mat_scans s JOIN fold_scales sc ON sc.id=s.scale_id
            WHERE s.handover_id=%s ORDER BY s.mat_tag,s.captured_at,s.received_at,s.id
            """,
            (handover_id,),
        ).fetchall()
    return conn.execute(
        """
        SELECT s.*,sc.scale_code FROM mat_scans s JOIN fold_scales sc ON sc.id=s.scale_id
        WHERE s.handover_id=%s AND s.mat_tag=%s ORDER BY s.captured_at,s.received_at,s.id
        """,
        (handover_id, mat_tag),
    ).fetchall()


def seal(conn, handover_id):
    batch = handover(conn, handover_id, lock=True)
    if batch["stage"] != "collecting":
        raise DomainError(409, "Only a collecting handover can be sealed")
    if received_count(conn, handover_id) != batch["expected_mats"]:
        raise DomainError(409, "Reconcile mat tags with the full collection ticket before sealing")
    pending = conn.execute(
        "SELECT mat_tag FROM returned_mats WHERE handover_id=%s AND conversion_status <> 'converted' "
        "ORDER BY mat_tag LIMIT 1",
        (handover_id,),
    ).fetchone()
    if pending is not None:
        raise DomainError(
            409, f"{pending['mat_tag']} was scanned on a ruler without a completed calibration"
        )
    # Freeze the readings screening and later review rely on.
    conn.execute(
        """
        UPDATE returned_mats SET
            sealed_scan_id=chosen_scan_id,
            sealed_scale_id=scale_id,
            sealed_raw_fold_darkness=raw_fold_darkness,
            sealed_raw_residue_mg=raw_residue_mg,
            sealed_fold_darkness=fold_darkness,
            sealed_residue_mg=residue_mg,
            sealed_at=now()
        WHERE handover_id=%s
        """,
        (handover_id,),
    )
    return conn.execute(
        "UPDATE mat_handovers SET stage='sealed',collection_sealed_at=now() WHERE id=%s RETURNING *",
        (handover_id,),
    ).fetchone()

"""Convert readings captured on replacement rulers back to the original ruler.

The fold instrument was re-scaled mid-season.  Every sample records which
physical ruler produced its reading.  Same-material standard mats are read on
both rulers; a least-squares fit per (ruler, material) maps replacement-ruler
readings onto the original (baseline) ruler, which is what the reference bank
and KDE screening are defined on.
"""
import numpy as np

from core.errors import DomainError

MATERIALS = ("cotton", "silicone", "polyester")
MIN_PAIRS = 2
DARKNESS_RANGE = (0.0, 100.0)
RESIDUE_RANGE = (0.0, 20.0)
EPSILON = 1e-12


def scales(conn):
    return conn.execute("SELECT * FROM fold_scales ORDER BY is_baseline DESC, scale_code").fetchall()


def baseline(conn):
    row = conn.execute("SELECT * FROM fold_scales WHERE is_baseline").fetchone()
    if row is None:
        raise DomainError(409, "No baseline fold ruler is registered")
    return row


def find_scale(conn, scale_code=None):
    if scale_code is None:
        return baseline(conn)
    row = conn.execute("SELECT * FROM fold_scales WHERE scale_code=%s", (scale_code,)).fetchone()
    if row is None:
        raise DomainError(404, "Fold ruler is not registered")
    return row


def add_scale(conn, form, *, seed=False):
    conflict = " ON CONFLICT(scale_code) DO NOTHING" if seed else ""
    row = conn.execute(
        """
        INSERT INTO fold_scales(scale_code,label) VALUES (%(scale_code)s,%(label)s)
        """ + conflict + " RETURNING *",
        {"scale_code": form.scale_code, "label": form.label},
    ).fetchone()
    return row or conn.execute(
        "SELECT * FROM fold_scales WHERE scale_code=%s", (form.scale_code,)
    ).fetchone()


def profile(conn, scale_id, material):
    return conn.execute(
        "SELECT * FROM fold_scale_profiles WHERE scale_id=%s AND material=%s",
        (scale_id, material),
    ).fetchone()


def pairs(conn, scale_id, material=None):
    if material is None:
        return conn.execute(
            "SELECT * FROM fold_scale_pairs WHERE scale_id=%s ORDER BY material,sample_code",
            (scale_id,),
        ).fetchall()
    return conn.execute(
        "SELECT * FROM fold_scale_pairs WHERE scale_id=%s AND material=%s ORDER BY sample_code",
        (scale_id, material),
    ).fetchall()


def add_pair(conn, form, *, seed=False):
    scale = find_scale(conn, form.scale_code)
    if scale["is_baseline"]:
        raise DomainError(409, "Paired readings are only needed for replacement rulers")
    conflict = " ON CONFLICT(scale_id,material,sample_code) DO NOTHING" if seed else ""
    row = conn.execute(
        """
        INSERT INTO fold_scale_pairs(scale_id,material,sample_code,measured_on,
            baseline_fold_darkness,baseline_residue_mg,scale_fold_darkness,scale_residue_mg)
        VALUES (%(scale_id)s,%(material)s,%(sample_code)s,%(measured_on)s,
            %(baseline_fold_darkness)s,%(baseline_residue_mg)s,
            %(scale_fold_darkness)s,%(scale_residue_mg)s)
        """ + conflict + " RETURNING *",
        {
            "scale_id": scale["id"],
            "material": form.material,
            "sample_code": form.sample_code,
            "measured_on": form.measured_on,
            "baseline_fold_darkness": form.baseline_fold_darkness,
            "baseline_residue_mg": form.baseline_residue_mg,
            "scale_fold_darkness": form.fold_darkness,
            "scale_residue_mg": form.residue_mg,
        },
    ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM fold_scale_pairs WHERE scale_id=%s AND material=%s AND sample_code=%s",
            (scale["id"], form.material, form.sample_code),
        ).fetchone()
        return {"pair": row, "profiles": {}, "updated_mats": 0}
    fitted = refit_if_ready(conn, scale["id"], materials=(form.material,))
    return {"pair": row, "profiles": fitted["profiles"], "updated_mats": fitted["updated_mats"]}


def refit_if_ready(conn, scale_id, materials=None):
    """Fit whichever materials already have enough paired readings.

    A single pair cannot define a line; it is stored and used only once a
    second pair arrives.  This keeps early uploads from failing.
    """
    if conn.execute("SELECT 1 FROM fold_scales WHERE id=%s AND is_baseline", (scale_id,)).fetchone():
        return {"profiles": {}, "updated_mats": 0}
    ready = [
        material for material in (materials or MATERIALS)
        if len(pairs(conn, scale_id, material)) >= MIN_PAIRS
    ]
    if not ready:
        return {"profiles": {}, "updated_mats": 0}
    return refit(conn, scale_id, materials=ready)


def _fit_line(rows, x_key, y_key):
    x = np.array([row[x_key] for row in rows], dtype=float)
    y = np.array([row[y_key] for row in rows], dtype=float)
    if np.ptp(x) <= EPSILON:
        # No spread on this signal: the paired readings only reveal a constant
        # offset.  Assume unit slope plus that shift rather than failing a fit.
        return 1.0, float(np.mean(y) - np.mean(x))
    slope, intercept = np.polyfit(x, y, 1)
    return float(slope), float(intercept)


def _fit_profile(conn, scale_id, material):
    rows = pairs(conn, scale_id, material)
    if len(rows) < MIN_PAIRS:
        raise DomainError(
            409, f"{material} needs at least {MIN_PAIRS} paired standard readings on this ruler"
        )
    d_slope, d_intercept = _fit_line(rows, "scale_fold_darkness", "baseline_fold_darkness")
    r_slope, r_intercept = _fit_line(rows, "scale_residue_mg", "baseline_residue_mg")
    return conn.execute(
        """
        INSERT INTO fold_scale_profiles(scale_id,material,darkness_slope,darkness_intercept,
            residue_slope,residue_intercept,pair_count,fitted_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,now())
        ON CONFLICT (scale_id,material) DO UPDATE SET
            darkness_slope=excluded.darkness_slope,
            darkness_intercept=excluded.darkness_intercept,
            residue_slope=excluded.residue_slope,
            residue_intercept=excluded.residue_intercept,
            pair_count=excluded.pair_count,
            fitted_at=now()
        RETURNING *
        """,
        (scale_id, material, d_slope, d_intercept, r_slope, r_intercept, len(rows)),
    ).fetchone()


def _clamp(value, bounds):
    low, high = bounds
    return float(min(max(value, low), high))


def convert_reading(scale, profile_row, fold_darkness, residue_mg):
    """Return converted (fold, residue, status) in baseline-ruler units."""
    if scale["is_baseline"]:
        return float(fold_darkness), float(residue_mg), "converted"
    if profile_row is None:
        return None, None, "pending"
    fold = profile_row["darkness_slope"] * fold_darkness + profile_row["darkness_intercept"]
    residue = profile_row["residue_slope"] * residue_mg + profile_row["residue_intercept"]
    return (
        _clamp(fold, DARKNESS_RANGE),
        _clamp(residue, RESIDUE_RANGE),
        "converted",
    )


def refit(conn, scale_id, materials=None):
    """Refit per-material conversions and recompute any still-open readings."""
    from domain.intake import recompute_mat

    scale = conn.execute("SELECT * FROM fold_scales WHERE id=%s", (scale_id,)).fetchone()
    if scale is None:
        raise DomainError(404, "Fold ruler is not registered")
    materials = list(materials or MATERIALS)
    fitted = {}
    touched = set()
    for material in materials:
        if scale["is_baseline"]:
            continue
        found = pairs(conn, scale_id, material)
        if len(found) < MIN_PAIRS:
            continue
        fitted[material] = _fit_profile(conn, scale_id, material)

    # Apply fitted conversions to every captured reading on this ruler that is
    # still on an open (not yet sealed) handover.
    scans = conn.execute(
        """
        SELECT s.id,s.handover_id,s.mat_tag,s.material,s.raw_fold_darkness,s.raw_residue_mg
        FROM mat_scans s JOIN mat_handovers h ON h.id=s.handover_id
        WHERE s.scale_id=%s AND h.stage='collecting'
        ORDER BY s.id
        """,
        (scale_id,),
    ).fetchall()
    for scan in scans:
        applied = convert_reading(
            scale, profile(conn, scale_id, scan["material"]),
            scan["raw_fold_darkness"], scan["raw_residue_mg"],
        )
        conn.execute(
            "UPDATE mat_scans SET converted_fold_darkness=%s,converted_residue_mg=%s,"
            "conversion_status=%s WHERE id=%s",
            (applied[0], applied[1], applied[2], scan["id"]),
        )
        touched.add((scan["handover_id"], scan["mat_tag"]))
    for handover_id, mat_tag in sorted(touched):
        recompute_mat(conn, handover_id, mat_tag)
    return {"profiles": fitted, "updated_mats": len(touched)}

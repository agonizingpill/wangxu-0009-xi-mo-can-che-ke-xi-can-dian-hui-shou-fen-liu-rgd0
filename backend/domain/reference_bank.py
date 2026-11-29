"""Keep calibration references separately from unreviewed returned mats."""
from core.errors import DomainError

MIN_REFERENCES = 12
REFERENCE_LIMIT = 40


def add_reference(conn, form, *, seed=False):
    conflict = " ON CONFLICT(material,sample_code) DO NOTHING" if seed else ""
    return conn.execute(
        """
        INSERT INTO clean_fold_references (material,sample_code,measured_on,fold_darkness,residue_mg)
        VALUES (%(material)s,%(sample_code)s,%(measured_on)s,%(fold_darkness)s,%(residue_mg)s)
        """ + conflict + " RETURNING *",
        form.model_dump(),
    ).fetchone()


def references(conn, material, limit=REFERENCE_LIMIT):
    return conn.execute(
        "SELECT * FROM clean_fold_references WHERE material=%s ORDER BY id DESC LIMIT %s", (material, limit)
    ).fetchall()


def freeze(conn, materials):
    profiles = {}
    for material in sorted(set(materials)):
        rows = references(conn, material)
        if len(rows) < MIN_REFERENCES:
            raise DomainError(409, f"{material} needs at least {MIN_REFERENCES} independently checked fold references")
        profiles[material] = [
            {key: row[key] for key in ("id", "fold_darkness", "residue_mg")} for row in rows
        ]
    return profiles

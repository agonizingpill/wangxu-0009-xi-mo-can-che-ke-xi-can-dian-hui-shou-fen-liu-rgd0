"""Run a material-specific fold screen on the reconciled contents of a handover."""
from core.errors import DomainError
from core.jobs import enqueue
from domain.intake import handover
from domain.kde import assess, calibrate
from domain.reference_bank import freeze

KIND = "screen_mat_folds"


def request_screen(conn, handover_id):
    batch = handover(conn, handover_id, lock=True)
    if batch["stage"] == "collecting":
        raise DomainError(409, "Reconcile and seal the handover before fold screening")
    if batch["stage"] == "dispatched":
        raise DomainError(409, "A dispatched handover cannot be screened again")
    if batch["score_job_id"] is not None:
        job = conn.execute("SELECT id,kind,status FROM jobs WHERE id=%s", (batch["score_job_id"],)).fetchone()
        if job["status"] != "failed":
            return job
    materials = conn.execute(
        "SELECT DISTINCT material FROM returned_mats WHERE handover_id=%s", (handover_id,)
    ).fetchall()
    snapshot = freeze(conn, [row["material"] for row in materials])
    job = enqueue(conn, KIND, {"handover_id": handover_id, "references": snapshot})
    conn.execute("UPDATE mat_handovers SET score_job_id=%s WHERE id=%s", (job["id"], handover_id))
    return job


def screen(conn, handover_id, profiles):
    batch = handover(conn, handover_id, lock=True)
    if batch["stage"] != "sealed":
        raise DomainError(409, "Only sealed handovers can run a fold screen")
    rows = conn.execute(
        """
        SELECT id,mat_tag,material,
               COALESCE(sealed_fold_darkness,fold_darkness) AS fold_darkness,
               COALESCE(sealed_residue_mg,residue_mg) AS residue_mg,
               COALESCE(sealed_scale_id,scale_id) AS scale_id,
               wet,visible_soil
        FROM returned_mats WHERE handover_id=%s ORDER BY id
        """,
        (handover_id,),
    ).fetchall()
    models = {material: calibrate(references) for material, references in profiles.items()}
    counts = {"clean": 0, "dry_rewash": 0, "wet_rewash": 0}
    for row in rows:
        if row["fold_darkness"] is None or row["residue_mg"] is None:
            raise DomainError(409, f"{row['mat_tag']} has no calibrated fold reading")
        model, metadata = models[row["material"]]
        threshold = metadata["threshold_q10"]
        lane, reason, density = assess(row, model, threshold)
        counts[lane] += 1
        conn.execute(
            """
            INSERT INTO fold_screenings(mat_id,job_id,lane,reason,log_density,clean_threshold)
            VALUES (%s,%s,%s,%s,%s,%s)
            """,
            (row["id"], batch["score_job_id"], lane, reason, density, threshold),
        )
    conn.execute("UPDATE mat_handovers SET stage='sorting' WHERE id=%s", (handover_id,))
    return {
        "handover_id": handover_id, "lane_counts": counts,
        "material_profiles": {material: data[1] for material, data in models.items()},
    }

"""Integration checks for offline backfill, earliest-scan choice and sealing.

Set ``TEST_DATABASE_URL`` (and ``TEST_REDIS_URL``) to a disposable database to
run these.  They create their own tables via the migrations and truncate them
before each test.
"""
import os
from datetime import datetime, timedelta, timezone

import pytest

if not os.environ.get("TEST_DATABASE_URL"):
    pytest.skip("TEST_DATABASE_URL is not set", allow_module_level=True)

os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("PROJECT_ID", "wangxu-test")
os.environ.setdefault("JWT_SECRET", "x" * 40)

from core import bootstrap  # noqa: E402
from core.db import transaction  # noqa: E402
from core.errors import DomainError  # noqa: E402
from domain import fold_scale, intake  # noqa: E402
from domain.contracts import Handover, Mat  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def schema():
    bootstrap.migrate()
    with transaction() as conn:
        conn.execute("TRUNCATE mat_scans,returned_mats,mat_handovers RESTART IDENTITY CASCADE")


@pytest.fixture()
def handover_id():
    with transaction() as conn:
        conn.execute("TRUNCATE mat_scans,returned_mats,mat_handovers RESTART IDENTITY CASCADE")
        row = intake.add_handover(conn, Handover(
            handover_code="H-1", cart_name="车", collection_ticket="T-1", expected_mats=3,
        ))
    return row["id"]


def _mat(tag="CT-1", darkness=20.0, residue=0.4, **extra):
    return Mat(mat_tag=tag, material="cotton", fold_darkness=darkness,
               residue_mg=residue, wet=False, visible_soil=False, **extra)


def test_retry_does_not_double_count(handover_id):
    with transaction() as conn:
        body = _mat(client_ref="ref-1")
        intake.record_scan(conn, handover_id, body)
        intake.record_scan(conn, handover_id, body)
        assert intake.received_count(conn, handover_id) == 1


def test_late_scan_with_earlier_capture_wins(handover_id):
    now = datetime.now(timezone.utc)
    with transaction() as conn:
        intake.record_scan(conn, handover_id, _mat(darkness=30.0, captured_at=now))
        intake.record_scan(conn, handover_id, _mat(
            darkness=20.0, captured_at=now - timedelta(hours=2), client_ref="late",
        ))
        row = conn.execute(
            "SELECT * FROM returned_mats WHERE handover_id=%s", (handover_id,)
        ).fetchone()
        assert row["fold_darkness"] == 20.0
        assert row["chosen_scan_id"] == conn.execute(
            "SELECT id FROM mat_scans WHERE client_ref='late'"
        ).fetchone()["id"]


def test_uncalibrated_ruler_counts_but_blocks_seal(handover_id):
    with transaction() as conn:
        conn.execute("INSERT INTO fold_scales(scale_code) VALUES ('R-X') ON CONFLICT DO NOTHING")
        intake.record_scan(conn, handover_id, _mat(tag="AA", scale_code="R-X"))
        intake.record_scan(conn, handover_id, _mat(tag="BB"))
        intake.record_scan(conn, handover_id, _mat(tag="CC"))
        assert intake.received_count(conn, handover_id) == 3
        with pytest.raises(DomainError):
            intake.seal(conn, handover_id)


def test_calibration_unblocks_and_freezes_readings(handover_id):
    now = datetime.now(timezone.utc)
    with transaction() as conn:
        conn.execute("INSERT INTO fold_scales(scale_code) VALUES ('R-Y') ON CONFLICT DO NOTHING")
        intake.record_scan(conn, handover_id, _mat(tag="AA", darkness=20.0,
                                                    scale_code="R-Y", captured_at=now))
        intake.record_scan(conn, handover_id, _mat(tag="BB"))
        intake.record_scan(conn, handover_id, _mat(tag="CC"))
        scale = fold_scale.find_scale(conn, "R-Y")
        for i in range(3):
            conn.execute(
                "INSERT INTO fold_scale_pairs(scale_id,material,sample_code,measured_on,"
                "baseline_fold_darkness,baseline_residue_mg,scale_fold_darkness,scale_residue_mg)"
                " VALUES (%s,'cotton',%s,'2026-11-28',%s,0.4,%s,0.4)",
                (scale["id"], f"P{i}", 10.0 + i, 12.0 + i * 1.0),
            )
        fold_scale.refit(conn, scale["id"])
        row = conn.execute(
            "SELECT * FROM returned_mats WHERE handover_id=%s AND mat_tag='AA'", (handover_id,)
        ).fetchone()
        assert row["conversion_status"] == "converted"
        assert row["fold_darkness"] is not None

        intake.seal(conn, handover_id)
        frozen = conn.execute(
            "SELECT * FROM returned_mats WHERE handover_id=%s AND mat_tag='AA'", (handover_id,)
        ).fetchone()
        assert frozen["sealed_fold_darkness"] == frozen["fold_darkness"]
        assert frozen["sealed_scale_id"] is not None

        # Recalibrating after sealing must not rewrite the frozen reading.
        conn.execute(
            "INSERT INTO fold_scale_pairs(scale_id,material,sample_code,measured_on,"
            "baseline_fold_darkness,baseline_residue_mg,scale_fold_darkness,scale_residue_mg)"
            " VALUES (%s,'cotton','P9','2026-11-28',50.0,0.4,15.0,0.4)", (scale["id"],)
        )
        fold_scale.refit(conn, scale["id"])
        after = conn.execute(
            "SELECT * FROM returned_mats WHERE handover_id=%s AND mat_tag='AA'", (handover_id,)
        ).fetchone()
        assert after["sealed_fold_darkness"] == frozen["sealed_fold_darkness"]

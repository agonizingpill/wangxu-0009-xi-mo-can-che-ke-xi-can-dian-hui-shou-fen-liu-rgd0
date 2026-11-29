"""Unit tests for ruler conversion that need no database."""
import math

import pytest

from domain import fold_scale


def profile_row(slope, intercept, residue_slope=1.0, residue_intercept=0.0):
    return {
        "darkness_slope": slope,
        "darkness_intercept": intercept,
        "residue_slope": residue_slope,
        "residue_intercept": residue_intercept,
    }


def test_baseline_reading_passes_through():
    fold, residue, status = fold_scale.convert_reading(
        {"is_baseline": True}, None, 20.1, 0.4
    )
    assert (fold, residue, status) == (20.1, 0.4, "converted")


def test_uncalibrated_ruler_stays_pending():
    fold, residue, status = fold_scale.convert_reading(
        {"is_baseline": False}, None, 17.0, 0.3
    )
    assert fold is None and residue is None and status == "pending"


def test_replacement_ruler_uses_fitted_line():
    fit = profile_row(0.9, -2.0, residue_slope=1.05, residue_intercept=0.05)
    fold, residue, status = fold_scale.convert_reading(
        {"is_baseline": False}, fit, 17.0, 0.3
    )
    assert status == "converted"
    assert fold == pytest.approx(13.3)
    assert residue == pytest.approx(0.365)


def test_conversion_is_clamped_to_physical_range():
    fit = profile_row(2.0, 100.0)
    fold, _residue, _status = fold_scale.convert_reading(
        {"is_baseline": False}, fit, 50.0, 0.0
    )
    assert fold == 100.0


def test_constant_signal_fits_an_offset():
    """All standards sharing one residue value only reveal a shift, not a slope."""
    rows = [{"x": 0.4, "y": 0.45}, {"x": 0.4, "y": 0.42}]
    slope, intercept = fold_scale._fit_line(rows, "x", "y")
    assert slope == 1.0
    assert intercept == pytest.approx(0.035)


def test_fit_recovers_known_line():
    rows = [
        {"x": 10.0 + i, "y": 9.0 + 0.9 * i} for i in range(5)
    ]
    slope, intercept = fold_scale._fit_line(rows, "x", "y")
    assert slope == pytest.approx(0.9)
    assert intercept == pytest.approx(0.0, abs=1e-9)
    assert not math.isnan(slope)

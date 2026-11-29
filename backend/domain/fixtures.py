"""Independent card references and a partly received lantern market return."""
from datetime import date

from domain.contracts import Bin, FoldScale, FoldScalePair, Handover, Mat, ReferenceSample

MARKET = Handover(handover_code="LANTERN-1128", cart_name="拱桥晚集二号餐车",
                  collection_ticket="RETURN-1128-B", expected_mats=6)

# The instrument was re-ruled mid-season.  Paired standard-mats read on both
# rulers define the conversion back to RULER-BASE.
REPLACEMENT = FoldScale(scale_code="RULER-B2", label="11 月更换的折边标尺")

RETURNED = (
    Mat(mat_tag="CT-101", material="cotton", fold_darkness=20.0, residue_mg=0.42, wet=False, visible_soil=False),
    Mat(mat_tag="CT-102", material="cotton", fold_darkness=20.2, residue_mg=0.44, wet=True, visible_soil=False),
    Mat(mat_tag="CT-103", material="cotton", fold_darkness=19.8, residue_mg=0.41, wet=False, visible_soil=True),
    Mat(mat_tag="CT-104", material="cotton", fold_darkness=32.0, residue_mg=2.2, wet=False, visible_soil=False),
    Mat(mat_tag="SI-221", material="silicone", fold_darkness=14.5, residue_mg=0.24, wet=False, visible_soil=False),
)

BINS = (
    Bin(bin_code="COT-CLEAN-A", material="cotton", lane="clean", capacity=1),
    Bin(bin_code="COT-CLEAN-B", material="cotton", lane="clean", capacity=2),
    Bin(bin_code="COT-DRY-WASH", material="cotton", lane="dry_rewash", capacity=3),
    Bin(bin_code="COT-WET-WASH", material="cotton", lane="wet_rewash", capacity=2),
    Bin(bin_code="SIL-CLEAN-A", material="silicone", lane="clean", capacity=2),
)


def reference_cards():
    for material, center, residue in (("cotton", 20.0, 0.42), ("silicone", 14.4, 0.23)):
        for index in range(24):
            yield ReferenceSample(
                material=material, sample_code=f"CHECK-{index + 1:02d}", measured_on=date(2026, 11, 24 + index // 8),
                fold_darkness=round(center + ((index * 7) % 13 - 6) * 0.19, 3),
                residue_mg=round(residue + ((index * 5) % 11 - 5) * 0.012, 3),
            )


def scale_pairs():
    """Same standard mats read on RULER-B2 and on the original RULER-BASE.

    RULER-B2 reads roughly 10% low on darkness and 0.05 mg high on residue; the
    fit should recover those offsets from the paired readings alone.
    """
    for material, center, residue in (("cotton", 20.0, 0.42), ("silicone", 14.4, 0.23)):
        for index in range(6):
            baseline_fold = round(center + ((index * 5) % 9 - 4) * 0.4, 3)
            baseline_residue = round(residue + ((index * 3) % 7 - 3) * 0.05, 3)
            yield FoldScalePair(
                scale_code=REPLACEMENT.scale_code, material=material,
                sample_code=f"PAIR-{index + 1:02d}", measured_on=date(2026, 11, 24 + index // 3),
                baseline_fold_darkness=baseline_fold, baseline_residue_mg=baseline_residue,
                fold_darkness=round((baseline_fold + 2.0) / 0.9, 3),
                residue_mg=round((baseline_residue - 0.05) / 1.05, 3),
            )

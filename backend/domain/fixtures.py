"""Independent card references and a partly received lantern market return."""
from datetime import date

from domain.contracts import Bin, Handover, Mat, ReferenceSample

MARKET = Handover(handover_code="LANTERN-1128", cart_name="拱桥晚集二号餐车",
                  collection_ticket="RETURN-1128-B", expected_mats=6)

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

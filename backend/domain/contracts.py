"""Fold sampling and custody fields are the same for all three mat materials."""
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Code = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{1,36}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Material = Literal["cotton", "silicone", "polyester"]
Lane = Literal["clean", "dry_rewash", "wet_rewash"]


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Handover(Form):
    handover_code: Code
    cart_name: Label
    collection_ticket: Code
    expected_mats: int = Field(ge=1, le=200)


class FoldSignals(Form):
    material: Material
    fold_darkness: float = Field(ge=0, le=100)
    residue_mg: float = Field(ge=0, le=20)


class Mat(FoldSignals):
    mat_tag: Code
    wet: bool
    visible_soil: bool


class ReferenceSample(FoldSignals):
    sample_code: Code
    measured_on: date


class Bin(Form):
    bin_code: Code
    material: Material
    lane: Lane
    capacity: int = Field(ge=1, le=100)


class Assignment(Form):
    bin_id: int = Field(gt=0)


class Dispatch(Form):
    waybill: Code
    receiver: Label
    checked_count: int = Field(ge=1, le=100)

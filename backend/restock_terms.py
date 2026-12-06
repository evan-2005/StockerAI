"""Seller inputs for the single-SKU live comparison, in RM and whole units."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SKU_DEFAULTS = {"A": {"unit_cost": 10, "space_per_unit": 1},
                "B": {"unit_cost": 18, "space_per_unit": 2},
                "C": {"unit_cost": 30, "space_per_unit": 4}}


class RestockTerms(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sku: Literal["A", "B", "C"] = "A"
    minimum_order: int = Field(default=5, strict=True, ge=1, le=2**31 - 1)
    opening_cash: Decimal = Field(default=Decimal("500"), ge=0, max_digits=10, decimal_places=2)
    unit_cost: Decimal = Field(default_factory=lambda data: Decimal(SKU_DEFAULTS[data["sku"]]["unit_cost"]),
                               gt=0, max_digits=9, decimal_places=2)
    space_per_unit: int = Field(default_factory=lambda data: SKU_DEFAULTS[data["sku"]]["space_per_unit"],
                                strict=True, ge=1, le=2**31 - 1)
    capacity: int = Field(default=160, strict=True, ge=0, le=2**31 - 1)

    @property
    def capacity_units(self):
        return self.capacity // self.space_per_unit

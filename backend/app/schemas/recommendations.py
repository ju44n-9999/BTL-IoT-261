"""Explicit, bounded contracts for shopping advice."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class Preferences(BaseModel):
    model_config=ConfigDict(extra="forbid")
    max_price: float | None = Field(default=None,ge=0,le=1000000)
    budget_inclusive: bool = True
    category: Literal["beverage","snack"] | None = None
    kind: Literal["water","coffee","tea","soft_drink","energy_drink","snack"] | None = None
    max_sugar_g: float | None = Field(default=None,ge=0,le=1000)
    caffeine: Literal["any","free","with"] = "any"
    exclude_categories: list[Literal["water","coffee","tea","soft_drink","energy_drink","snack"]] = Field(default_factory=list,max_length=6)

class AdviceIn(BaseModel):
    model_config=ConfigDict(extra="forbid")
    machine_id: str = Field(min_length=1,max_length=64,pattern="^[A-Za-z0-9_-]+$")
    message: str = Field(default="",max_length=500)
    language: Literal["vi","en"] = "vi"
    preferences: Preferences = Field(default_factory=Preferences)

class ModelAdvice(BaseModel):
    """The model interprets needs; it cannot invent or mutate products."""
    model_config=ConfigDict(extra="forbid")
    category: Literal["any","beverage","snack"]
    kind: Literal["any","water","coffee","tea","soft_drink","energy_drink","snack"]
    sugar: Literal["any","free","low"]
    caffeine: Literal["any","free","with"]
    avoid_coffee: bool
    avoid_energy: bool
    goal: Literal["cheapest","energize","neutral"]
    unsupported: bool

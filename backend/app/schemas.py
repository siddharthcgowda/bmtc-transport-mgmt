"""Request validation (pydantic). Unknown fields are rejected so typos are not silently ignored."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .errors import ApiError


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def parse(model: type[BaseModel], data):
    if data is None:
        raise ApiError(400, "bad_request", "Expected a JSON body")
    return model.model_validate(data)


def parse_args(model: type[BaseModel], args) -> BaseModel:
    return model.model_validate({k: v for k, v in args.items()})


Direction = Literal["FROM_TTMC", "TO_TTMC"]
ComplaintCategory = Literal["OVERCROWDING", "DELAY", "SKIPPED_STOP", "STAFF_BEHAVIOUR", "BUS_CONDITION",
                            "CLEANLINESS", "SAFETY", "FARE_TICKETING", "OTHER"]
ComplaintStatus = Literal["OPEN", "IN_PROGRESS", "RESOLVED", "REJECTED"]


# ---------------------------------------------------------------- auth
class LoginIn(Strict):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)


# ---------------------------------------------------------------- public
class FareQuery(Strict):
    route: str = Field(min_length=1, max_length=20)
    direction: Direction
    board: str = Field(min_length=1, max_length=100)
    alight: str = Field(min_length=1, max_length=100)


class SearchQuery(Strict):
    origin: str = Field(alias="from", min_length=1, max_length=100)
    destination: str = Field(alias="to", min_length=1, max_length=100)


class Contact(Strict):
    name: str | None = Field(default=None, max_length=80)
    phone: str | None = Field(default=None, pattern=r"^[0-9+ -]{7,20}$")
    email: str | None = Field(default=None, max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")  # same rule as MongoDB


class ComplaintIn(Strict):
    kind: Literal["COMPLAINT", "FEEDBACK"] = "COMPLAINT"
    category: ComplaintCategory
    description: str = Field(min_length=10, max_length=2000)
    route_no: str | None = Field(default=None, max_length=20)
    bus_registration: str | None = Field(default=None, max_length=20)
    stop_id: int | None = Field(default=None, ge=1)
    incident_date: date | None = None
    rating: int | None = Field(default=None, ge=1, le=5)
    details: dict | None = None
    contact: Contact | None = None

    @field_validator("details")
    @classmethod
    def _small_details(cls, v):
        if v is not None and len(str(v)) > 2000:
            raise ValueError("details too large")
        return v


# ---------------------------------------------------------------- admin
class ComplaintUpdate(Strict):
    status: ComplaintStatus
    note: str | None = Field(default=None, max_length=1000)


class RecommendationIn(Strict):
    target_date: date
    reserve_fraction: float = Field(default=0.0, ge=0.0, le=0.5)
    forecast: bool = False          # run the ML one-day-ahead forecast first


class LineEdit(Strict):
    route_id: int = Field(ge=1)


class RejectIn(Strict):
    note: str | None = Field(default=None, max_length=255)


class AllocationIn(Strict):
    route_id: int = Field(ge=1)


class SwapIn(Strict):
    bus_a: int = Field(ge=1)
    bus_b: int = Field(ge=1)


class MaintenanceIn(Strict):
    bus_id: int = Field(ge=1)
    maint_type: Literal["SCHEDULED", "BREAKDOWN"]
    start_date: date
    end_date: date
    cost_inr: float | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=255)

    @field_validator("end_date")
    @classmethod
    def _order(cls, v, info):
        start = info.data.get("start_date")
        if start and v < start:
            raise ValueError("end_date must not be before start_date")
        if start and (v - start).days > 366:
            raise ValueError("a maintenance record may cover at most 366 days")
        return v


class BusUpdate(Strict):
    lifecycle: Literal["ACTIVE", "RETIRED"]


class PolicyUpdate(Strict):
    max_headway_min: int | None = Field(default=None, ge=1, le=240)
    default_reserve_fraction: float | None = Field(default=None, ge=0, le=0.5)


class FareSlabUpdate(Strict):
    fare_inr: float = Field(ge=0, le=1000)


class DateRange(Strict):
    start: date | None = Field(default=None, alias="from")
    end: date | None = Field(default=None, alias="to")


class Page(Strict):
    page: int = Field(default=1, ge=1, le=10_000)
    per_page: int = Field(default=25, ge=1, le=100)

"""Pydantic schemas for Subphase 7.4 Product Entity Matching."""

import uuid
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class MatchStatus(StrEnum):
    """Explicit matching outcome per extracted voice item (PRD FR-004 & FR-007)."""

    MATCHED = "MATCHED"
    AMBIGUOUS = "AMBIGUOUS"
    NOT_FOUND = "NOT_FOUND"


class MatchingMethod(StrEnum):
    """Matching stage that produced a candidate or match."""

    EXACT_NAME = "exact_name"
    EXACT_ALIAS = "exact_alias"
    NORMALIZED_NAME = "normalized_name"
    NORMALIZED_ALIAS = "normalized_alias"
    FUZZY_NAME = "fuzzy_name"
    FUZZY_ALIAS = "fuzzy_alias"
    CATEGORY_ASSISTED = "category_assisted"
    NONE = "none"


class CatalogProductRecord(BaseModel):
    """Read-only active catalog record snapshot scoped strictly to one store."""

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    store_id: uuid.UUID
    name: str
    normalized_name: str
    category: str
    unit: str
    active_aliases: tuple[str, ...] = ()
    active_normalized_aliases: tuple[str, ...] = ()


class ProductMatchCandidate(BaseModel):
    """Candidate active catalog product with distinguishing attributes for cashier review."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    product_name: str
    category: str
    unit: str
    matched_term: str
    matching_method: MatchingMethod
    similarity_score: float = Field(ge=0.0, le=1.0)
    score_is_calibrated: bool = False
    distinguishing_info: str


class ProductMatchResult(BaseModel):
    """Structured product entity matching output for a single voice item mention."""

    model_config = ConfigDict(extra="forbid")

    original_mention: str
    normalized_mention: str
    status: MatchStatus
    matched_product_id: uuid.UUID | None = None
    matched_product_name: str | None = None
    matched_product_unit: str | None = None
    matched_product_category: str | None = None
    matching_method: MatchingMethod
    matching_score: float | None = Field(default=None, ge=0.0, le=1.0)
    score_is_calibrated: bool = False
    candidates: list[ProductMatchCandidate] = Field(default_factory=list)
    reason: str

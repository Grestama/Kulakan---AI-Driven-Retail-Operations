"""Centralized Phase 6 Inventory & FEFO business policy helpers.

All policy choices not rigidly fixed by the PRD (timezone resolution, same-day expiry
cutoff, null-expiry eligibility, default warning window) are isolated here so future
policy changes require zero refactoring across services.
"""

from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.security.tokens import ensure_utc
from app.modules.inventory.exceptions import InvalidInventoryDataError

DEFAULT_BUSINESS_TIMEZONE = "Asia/Jakarta"
DEFAULT_EXPIRY_WARNING_DAYS = 3
MIN_EXPIRY_WARNING_DAYS = 1
MAX_EXPIRY_WARNING_DAYS = 365

# INV-POL-001: False => expiry_date < business_today is expired (same-day flagged urgent).
TREAT_SAME_DAY_AS_EXPIRED = False

# INV-POL-003: False => batches with expiration_status='unknown_needs_inspection' stay in
# 'pending_inspection' and are excluded from normal FEFO sales until inspected.
ALLOW_UNINSPECTED_ALLOCATION = False

_FALLBACK_TIMEZONES: dict[str, tzinfo] = {
    "UTC": UTC,
    "Asia/Jakarta": timezone(timedelta(hours=7)),
    "Asia/Makassar": timezone(timedelta(hours=8)),
    "Asia/Jayapura": timezone(timedelta(hours=9)),
}


def resolve_timezone(tz_name: str | None) -> tzinfo:
    """Resolve an IANA timezone string with deterministic fallback for Indonesian zones."""
    cleaned = (tz_name or DEFAULT_BUSINESS_TIMEZONE).strip()
    if not cleaned:
        raise InvalidInventoryDataError("Timezone cannot be empty.")
    try:
        return ZoneInfo(cleaned)
    except ZoneInfoNotFoundError:
        if cleaned in _FALLBACK_TIMEZONES:
            return _FALLBACK_TIMEZONES[cleaned]
        raise InvalidInventoryDataError(f"Unsupported or invalid timezone '{cleaned}'.") from None


def validate_timezone_name(tz_name: str) -> str:
    """Validate and return a normalized IANA timezone string."""
    cleaned = tz_name.strip()
    resolve_timezone(cleaned)
    return cleaned


def to_business_date(moment: datetime, tz_name: str | None = None) -> date:
    """Convert an aware/UTC timestamp into a calendar date in the store's business timezone."""
    tz = resolve_timezone(tz_name)
    return ensure_utc(moment).astimezone(tz).date()


def get_business_today(tz_name: str | None = None) -> date:
    """Return today's calendar date in the store's configured business timezone."""
    return to_business_date(datetime.now(UTC), tz_name)


def is_expiry_past(
    expiry_date: date | None,
    reference_date: date,
    *,
    treat_same_day_as_expired: bool = TREAT_SAME_DAY_AS_EXPIRED,
) -> bool:
    """Return True when a dated batch has crossed the configured expiration boundary."""
    if expiry_date is None:
        return False
    if treat_same_day_as_expired:
        return expiry_date <= reference_date
    return expiry_date < reference_date


def is_expiry_near(
    expiry_date: date | None,
    reference_date: date,
    *,
    threshold_days: int = DEFAULT_EXPIRY_WARNING_DAYS,
    treat_same_day_as_expired: bool = TREAT_SAME_DAY_AS_EXPIRED,
) -> bool:
    """Return True when a non-expired dated batch falls within the warning threshold window."""
    if expiry_date is None:
        return False
    if is_expiry_past(
        expiry_date,
        reference_date,
        treat_same_day_as_expired=treat_same_day_as_expired,
    ):
        return False
    return expiry_date <= reference_date + timedelta(days=threshold_days)


def classify_expiry_state(
    *,
    expiry_date: date | None,
    expiration_status: str,
    reference_date: date,
    threshold_days: int = DEFAULT_EXPIRY_WARNING_DAYS,
) -> tuple[str, int | None]:
    """Return `(expiry_state, days_until_expiry)` without inventing dates for NULL expiry."""
    if expiry_date is None:
        if expiration_status == "unknown_needs_inspection":
            return "unknown_needs_inspection", None
        return "not_applicable", None

    days_remaining = (expiry_date - reference_date).days
    if is_expiry_past(expiry_date, reference_date):
        return "expired", days_remaining
    if days_remaining == 0:
        return "expiring_today", 0
    if days_remaining <= threshold_days:
        return "near_expiry", days_remaining
    return "healthy", days_remaining


def classify_fefo_priority(
    *,
    expiry_date: date | None,
    expiration_status: str,
    batch_status: str,
    reference_date: date,
    threshold_days: int = DEFAULT_EXPIRY_WARNING_DAYS,
) -> tuple[str, int, str]:
    """Return ``(bucket, rank_1_to_6, usage_recommendation)`` for Phase 5 FEFO priority.

    Never fabricates a date or assigns a known FEFO rank when ``expiry_date`` is None.
    """
    if batch_status == "expired" or is_expiry_past(expiry_date, reference_date):
        return (
            "expired",
            1,
            "Kedaluwarsa — pisahkan dari penggunaan normal dan lakukan penyesuaian stok.",
        )
    if expiry_date is not None:
        days_remaining = (expiry_date - reference_date).days
        if days_remaining == 0:
            return (
                "expires_today",
                2,
                "Kedaluwarsa hari ini — prioritas mendesak sebelum akhir hari.",
            )
        if days_remaining <= threshold_days:
            return (
                "near_expiry",
                3,
                "Mendekati kedaluwarsa — prioritaskan pemakaian lebih dulu (FEFO).",
            )
        return (
            "safe",
            4,
            "Aman — gunakan mengikuti urutan tanggal kedaluwarsa paling awal.",
        )
    if expiration_status == "unknown_needs_inspection":
        return (
            "unknown_expiry",
            5,
            "Belum memiliki data kedaluwarsa — periksa label fisik; "
            "prioritas FEFO belum diketahui.",
        )
    return (
        "not_applicable",
        6,
        "Tanpa tanggal kedaluwarsa — gunakan urutan penerimaan paling awal (FIFO).",
    )


def is_batch_allocatable_for_sale(
    *,
    batch_status: str,
    remaining_quantity: int,
    expiry_date: date | None,
    requires_expiry_inspection: bool,
    reference_date: date,
) -> bool:
    """Return True only when a batch is eligible for normal FEFO sales allocation."""
    if batch_status != "active":
        return False
    if remaining_quantity <= 0:
        return False
    if requires_expiry_inspection and not ALLOW_UNINSPECTED_ALLOCATION:
        return False
    return not is_expiry_past(expiry_date, reference_date)

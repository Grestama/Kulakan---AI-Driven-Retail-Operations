"""Canonical Phase 12 Dashboard period filter enums."""

from enum import StrEnum


class DashboardPeriodPreset(StrEnum):
    """Supported store-timezone operational dashboard reporting periods."""

    TODAY = "today"
    YESTERDAY = "yesterday"
    LAST_7_DAYS = "last_7_days"
    CURRENT_MONTH = "current_month"
    CUSTOM = "custom"

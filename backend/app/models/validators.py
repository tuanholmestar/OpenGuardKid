"""Pydantic validators for structured JSON fields on Policy."""

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, field_validator

SHA256_HEX_PATTERN = re.compile(r"^[a-fA-F0-9]{64}$")
SCHEDULE_DAYS = 7
SCHEDULE_SLOTS_PER_DAY = 48

AppGroup = Literal[
    "Học tập",
    "Trò chơi",
    "Giải trí",
    "Khác",
    "study",
    "games",
    "entertainment",
    "other",
]


class GroupLimitsPayload(BaseModel):
    """Schema for Policy.group_limits_json."""

    model_config = ConfigDict(extra="forbid")

    study_unlimited: StrictBool
    study_min: StrictInt = Field(ge=0, le=720)
    games_min: StrictInt = Field(ge=0, le=720)
    entertainment_min: StrictInt = Field(ge=0, le=720)


class AppRulePayload(BaseModel):
    """Schema for each entry inside Policy.app_rules_json."""

    model_config = ConfigDict(extra="forbid")

    id: StrictStr = Field(min_length=1, max_length=64)
    name: StrictStr = Field(min_length=1, max_length=120)
    process_name: StrictStr = Field(min_length=1, max_length=120)
    sha256: StrictStr
    group: AppGroup
    blocked: StrictBool

    @field_validator("id", "name", "process_name")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned

    @field_validator("sha256")
    @classmethod
    def validate_sha256_hex(cls, value: str) -> str:
        cleaned = value.strip()
        if not SHA256_HEX_PATTERN.fullmatch(cleaned):
            raise ValueError("sha256 must be a 64-character hexadecimal string.")
        return cleaned.lower()


def validate_group_limits_json(value: Any) -> dict[str, Any]:
    """Validate Policy.group_limits_json structure and types."""
    if not isinstance(value, dict):
        raise ValueError("group_limits_json must be a JSON object.")
    validated = GroupLimitsPayload.model_validate(value)
    return validated.model_dump()


def validate_schedule_matrix_json(value: Any) -> list[list[int]]:
    """Validate that schedule_matrix_json is a 7x48 matrix containing only 0 or 1."""
    if not isinstance(value, list) or len(value) != SCHEDULE_DAYS:
        raise ValueError("schedule_matrix_json must be a list with exactly 7 rows.")

    normalized_matrix: list[list[int]] = []
    for row_idx, row in enumerate(value):
        if not isinstance(row, list) or len(row) != SCHEDULE_SLOTS_PER_DAY:
            raise ValueError(
                f"schedule_matrix_json row {row_idx} must be a list with exactly 48 slots."
            )
        normalized_row: list[int] = []
        for col_idx, cell in enumerate(row):
            if type(cell) is not int or cell not in (0, 1):
                raise ValueError(
                    f"schedule_matrix_json[{row_idx}][{col_idx}] must be integer 0 or 1."
                )
            normalized_row.append(cell)
        normalized_matrix.append(normalized_row)

    return normalized_matrix


def validate_app_rules_json(value: Any) -> list[dict[str, Any]]:
    """Validate Policy.app_rules_json list and each app rule item."""
    if not isinstance(value, list):
        raise ValueError("app_rules_json must be a JSON array.")
    return [AppRulePayload.model_validate(item).model_dump() for item in value]


def validate_blocked_web_categories_json(value: Any) -> list[str]:
    """Validate Policy.blocked_web_categories_json as a list of unique category IDs."""
    if not isinstance(value, list):
        raise ValueError("blocked_web_categories_json must be a JSON array.")

    seen: set[str] = set()
    normalized: list[str] = []
    for item in value:
        if type(item) is not str:
            raise ValueError("Each blocked web category entry must be a string.")
        cleaned = item.strip()
        if not cleaned:
            raise ValueError("Blocked web category entry must not be empty.")
        if "://" in cleaned or "/" in cleaned or "?" in cleaned:
            raise ValueError("Blocked web category entry must be a category ID, not a URL.")
        if cleaned in seen:
            raise ValueError(f"Duplicate blocked web category: {cleaned}")
        seen.add(cleaned)
        normalized.append(cleaned)

    return normalized


def _sanitize_domain(raw: str) -> str:
    """Normalize input to bare lowercase domain (NT2: no URL paths, schemes, or query strings)."""
    text = (raw or "").strip()
    if not text:
        return ""
    if "://" in text:
        from urllib.parse import urlparse

        text = urlparse(text).hostname or ""
    else:
        text = text.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        if ":" in text and not text.startswith("["):
            text = text.split(":", 1)[0]
    if text.endswith(".") and not text.endswith(".."):
        text = text[:-1]
    return text.lower()


def _is_valid_domain_label(domain: str) -> bool:
    if not domain or len(domain) > 253:
        return False
    if domain.startswith(".") or domain.endswith("."):
        return False
    labels = domain.split(".")
    if len(labels) < 2:
        return False
    for label in labels:
        if not label or len(label) > 63:
            return False
        if label.startswith("-") or label.endswith("-"):
            return False
        if not all(c.isascii() and (c.isalnum() or c == "-") for c in label):
            return False
    if labels[-1].isdigit():
        return False
    return True


def validate_domains_json(value: Any) -> list[str]:
    """Validate Policy.blocked_domains_json / allowed_domains_json as unique bare domains."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("domains_json must be a JSON array.")

    seen: set[str] = set()
    normalized: list[str] = []
    for item in value:
        if type(item) is not str:
            raise ValueError("Each domain entry must be a string.")
        raw = item.strip()
        if not raw:
            raise ValueError("Domain entry must not be empty.")
        if (
            "://" in raw
            or "/" in raw
            or "\\" in raw
            or "?" in raw
            or "#" in raw
            or ":" in raw
            or "@" in raw
            or any(ch.isspace() for ch in raw)
        ):
            raise ValueError(f"Domain entry must be a bare domain, not a URL/path: {item}")
        if raw.startswith(".") or ".." in raw:
            raise ValueError(f"Invalid domain: {item}. Use a bare domain (e.g. example.com).")
        cleaned = _sanitize_domain(raw)
        if not _is_valid_domain_label(cleaned):
            raise ValueError(f"Invalid domain: {item}. Use a bare domain (e.g. example.com).")
        if cleaned in seen:
            raise ValueError(f"Duplicate domain: {cleaned}")
        seen.add(cleaned)
        normalized.append(cleaned)

    return normalized

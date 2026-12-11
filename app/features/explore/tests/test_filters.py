"""Unit tests for the advanced explore filter parsers."""

from datetime import date, datetime

import pytest

from app.features.explore.filters import normalize_tags, parse_iso_date, parse_optional_int

pytestmark = pytest.mark.unit


def test_normalize_tags_returns_an_empty_list_for_empty_values():
    assert normalize_tags(None) == []
    assert normalize_tags("") == []
    assert normalize_tags("   ") == []
    assert normalize_tags([]) == []


def test_normalize_tags_splits_and_trims_comma_separated_values():
    assert normalize_tags(" tag1, tag2 ,, tag1 ") == ["tag1", "tag2"]


def test_normalize_tags_accepts_iterables_and_non_string_values():
    assert normalize_tags(["tag1", " tag2 "]) == ["tag1", "tag2"]
    assert normalize_tags(("tag1", 2)) == ["tag1", "2"]
    assert normalize_tags(7) == ["7"]


def test_parse_iso_date_accepts_dates_and_datetimes():
    assert parse_iso_date("2024-01-31") == date(2024, 1, 31)
    assert parse_iso_date(" 2024-01-31 ") == date(2024, 1, 31)
    assert parse_iso_date(date(2024, 1, 31)) == date(2024, 1, 31)
    assert parse_iso_date(datetime(2024, 1, 31, 23, 59)) == date(2024, 1, 31)


def test_parse_iso_date_rejects_missing_and_malformed_values():
    assert parse_iso_date(None) is None
    assert parse_iso_date("") is None
    assert parse_iso_date("31/01/2024") is None
    assert parse_iso_date("2024-13-01") is None
    assert parse_iso_date("not-a-date") is None


def test_parse_optional_int_accepts_non_negative_values():
    assert parse_optional_int(5) == 5
    assert parse_optional_int("5") == 5
    assert parse_optional_int(" 5 ") == 5
    assert parse_optional_int(0) == 0


def test_parse_optional_int_rejects_invalid_values():
    assert parse_optional_int(None) is None
    assert parse_optional_int("") is None
    assert parse_optional_int("5.0") is None
    assert parse_optional_int("not-a-number") is None
    assert parse_optional_int(-1) is None
    assert parse_optional_int(True) is None

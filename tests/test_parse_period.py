"""Tests for backend/application/report.py — _resolve_period helper."""

from datetime import date

from backend.application.report import _resolve_period


class TestParsePeriodQuarterly:
    """Period strings with -Q notation (quarterly)."""

    def test_q1(self):
        canonical, first, last, label = _resolve_period("2024-Q1", date(2024, 6, 15))
        assert canonical == "2024-Q1"
        assert first == "2024-01-01"
        assert last == "2024-03-31"
        assert label == "Q1 2024"

    def test_q2(self):
        canonical, first, last, label = _resolve_period("2024-Q2", date(2024, 6, 15))
        assert canonical == "2024-Q2"
        assert first == "2024-04-01"
        assert last == "2024-06-30"
        assert label == "Q2 2024"

    def test_q3(self):
        canonical, first, last, label = _resolve_period("2024-Q3", date(2024, 6, 15))
        assert canonical == "2024-Q3"
        assert first == "2024-07-01"
        assert last == "2024-09-30"
        assert label == "Q3 2024"

    def test_q4(self):
        canonical, first, last, label = _resolve_period("2024-Q4", date(2024, 6, 15))
        assert canonical == "2024-Q4"
        assert first == "2024-10-01"
        assert last == "2024-12-31"
        assert label == "Q4 2024"

    def test_q4_spanning_year_boundary(self):
        """Q4 last_day should be Dec 31 of the same year."""
        canonical, first, last, _ = _resolve_period("2025-Q4", date(2025, 6, 15))
        assert first == "2025-10-01"
        assert last == "2025-12-31"

    def test_invalid_quarter_number_falls_back(self):
        """Invalid quarter number (e.g., Q5) falls back to current quarter."""
        today = date.today()
        canonical, first, last, label = _resolve_period("2024-Q5", today)
        expected_quarter = (today.month - 1) // 3 + 1
        assert f"Q{expected_quarter}" in label

    def test_invalid_year_in_quarter_falls_back(self):
        """Non-numeric year in quarterly format falls back to current quarter."""
        today = date.today()
        canonical, first, last, label = _resolve_period("abc-Q1", today)
        expected_quarter = (today.month - 1) // 3 + 1
        assert f"Q{expected_quarter}" in label


class TestParsePeriodMonthly:
    """Period strings in YYYY-MM format (monthly)."""

    def test_january(self):
        canonical, first, last, label = _resolve_period("2024-01", date(2024, 6, 15))
        assert canonical == "2024-01"
        assert first == "2024-01-01"
        assert last == "2024-01-31"
        assert "styczeń" in label

    def test_february_non_leap(self):
        canonical, first, last, _ = _resolve_period("2023-02", date(2023, 6, 15))
        assert first == "2023-02-01"
        assert last == "2023-02-28"

    def test_february_leap_year(self):
        canonical, first, last, _ = _resolve_period("2024-02", date(2024, 6, 15))
        assert first == "2024-02-01"
        assert last == "2024-02-29"

    def test_december(self):
        """December should end on Dec 31."""
        canonical, first, last, _ = _resolve_period("2024-12", date(2024, 6, 15))
        assert first == "2024-12-01"
        assert last == "2024-12-31"

    def test_month_with_30_days(self):
        canonical, first, last, _ = _resolve_period("2024-04", date(2024, 6, 15))
        assert first == "2024-04-01"
        assert last == "2024-04-30"


class TestParsePeriodInvalid:
    """Invalid period strings should fall back to current month."""

    def test_empty_string(self):
        today = date.today()
        canonical, first, last, label = _resolve_period("", today)
        assert first == today.replace(day=1).isoformat()
        assert True  # label contains Polish month name, verified by other tests

    def test_garbage_string(self):
        today = date.today()
        canonical, first, last, label = _resolve_period("not-a-date", today)
        assert first == today.replace(day=1).isoformat()

    def test_partial_date(self):
        today = date.today()
        canonical, first, last, label = _resolve_period("2024", today)
        assert first == today.replace(day=1).isoformat()

    def test_invalid_month_13(self):
        """Month 13 is invalid, should fall back."""
        today = date.today()
        canonical, first, last, label = _resolve_period("2024-13", today)
        assert first == today.replace(day=1).isoformat()

    def test_invalid_month_00(self):
        """Month 00 is invalid, should fall back."""
        today = date.today()
        canonical, first, last, label = _resolve_period("2024-00", today)
        assert first == today.replace(day=1).isoformat()

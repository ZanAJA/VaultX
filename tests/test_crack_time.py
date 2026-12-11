"""Tests for the crack-time estimator (the Strength Lab logic)."""

import pytest

from ui.crack_time import CrackTimeEstimator


class TestEstimate:
    """Top-level estimate() returns a sensible verdict + entropy."""

    def test_empty_password(self):
        result = CrackTimeEstimator.estimate("")
        assert result["entropy"] == 0
        assert result["verdict"] == "empty"

    def test_common_password_verdict_is_instant(self):
        for pw in ["password", "123456", "qwerty", "letmein"]:
            result = CrackTimeEstimator.estimate(pw)
            assert result["is_common"] is True
            assert result["verdict"] == "instant"

    def test_short_simple_password_is_instant(self):
        # 4-char lowercase = ~18 bits, even non-common is trivially crackable
        result = CrackTimeEstimator.estimate("abcd")
        assert result["verdict"] in ("instant", "seconds")

    def test_long_strong_password_takes_centuries_or_more(self):
        # Mixed-class long password → should be very strong
        result = CrackTimeEstimator.estimate("X#9mP$qL2vN!8wR&5tY@3zA*")
        assert result["verdict"] in ("years", "centuries", "eternity")

    def test_entropy_increases_with_length(self):
        e_short = CrackTimeEstimator.estimate("aB1!")["entropy"]
        e_long = CrackTimeEstimator.estimate("aB1!" * 4)["entropy"]
        assert e_long > e_short

    def test_entropy_increases_with_charset(self):
        """Same-length password with more character classes = higher entropy."""
        lower_only = CrackTimeEstimator.estimate("abcdefghij")["entropy"]
        with_upper = CrackTimeEstimator.estimate("aBcDeFgHiJ")["entropy"]
        with_all = CrackTimeEstimator.estimate("aB1!cD2@eF")["entropy"]
        assert lower_only < with_upper < with_all


class TestCalculateEntropy:
    """Direct entropy calculation."""

    def test_empty_returns_zero(self):
        assert CrackTimeEstimator.calculate_entropy("") == 0.0

    def test_lowercase_only(self):
        # "abc" = 3 chars × log2(26) ≈ 14.1 bits
        e = CrackTimeEstimator.calculate_entropy("abc")
        assert 13 < e < 15

    def test_full_charset(self):
        # 8 chars × log2(95) ≈ 52.6 bits
        e = CrackTimeEstimator.calculate_entropy("aB1!aB1!")
        assert 50 < e < 55


class TestFormatDuration:
    """Human-readable duration formatting."""

    def test_instant_threshold(self):
        assert CrackTimeEstimator.format_duration(0) == "instant"
        assert CrackTimeEstimator.format_duration(0.0001) == "instant"

    def test_seconds(self):
        assert "sec" in CrackTimeEstimator.format_duration(5)

    def test_minutes(self):
        assert "min" in CrackTimeEstimator.format_duration(120)

    def test_hours(self):
        assert "hr" in CrackTimeEstimator.format_duration(7200)

    def test_days(self):
        assert "days" in CrackTimeEstimator.format_duration(86400 * 5)

    def test_years(self):
        assert "year" in CrackTimeEstimator.format_duration(86400 * 365 * 5)

    def test_huge_numbers(self):
        # Heat death of universe territory
        result = CrackTimeEstimator.format_duration(1e20)
        # Should still produce *something* readable, not crash or return raw float
        assert isinstance(result, str)
        assert len(result) > 0


class TestVerdictHelpers:
    """Color and label helpers should never crash on any verdict."""

    def test_color_for_every_verdict(self):
        verdicts = ["empty", "instant", "seconds", "minutes", "hours",
                     "days", "months", "years", "centuries", "eternity"]
        for v in verdicts:
            color = CrackTimeEstimator.verdict_color(v)
            assert color.startswith("#"), f"verdict_color({v!r}) returned {color!r}"

    def test_label_for_every_verdict(self):
        verdicts = ["empty", "instant", "seconds", "minutes", "hours",
                     "days", "months", "years", "centuries", "eternity"]
        for v in verdicts:
            label = CrackTimeEstimator.verdict_label(v)
            assert isinstance(label, str)
            assert len(label) > 0

    def test_unknown_verdict_returns_string(self):
        # Should not crash on unexpected input
        assert isinstance(CrackTimeEstimator.verdict_color("???"), str)
        assert isinstance(CrackTimeEstimator.verdict_label("???"), str)

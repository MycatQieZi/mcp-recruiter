"""Unit tests for normalizer functions."""

from __future__ import annotations

import pytest

from mcp_recruiter.scoring.normalizers import (
    capped_normalize,
    log_normalize,
    min_max_normalize,
    percentile_normalize,
)


class TestLogNormalize:
    """Test log_normalize function."""

    def test_zero_returns_zero(self):
        assert log_normalize(0, 100) == 0.0

    def test_negative_returns_zero(self):
        assert log_normalize(-5, 100) == 0.0

    def test_max_val_returns_one(self):
        """log_normalize(max_val, max_val) should be close to 1.0."""
        result = log_normalize(100, 100)
        assert abs(result - 1.0) < 0.01

    def test_mid_val(self):
        """Mid values should be between 0 and 1."""
        result = log_normalize(10, 100)
        assert 0 < result < 1


class TestMinMaxNormalize:
    """Test min_max_normalize function."""

    def test_empty_list(self):
        assert min_max_normalize([]) == []

    def test_single_value(self):
        """Single positive value should return [1.0]."""
        assert min_max_normalize([5.0]) == [1.0]

    def test_single_zero(self):
        """Single zero should return [0.0]."""
        assert min_max_normalize([0.0]) == [0.0]

    def test_two_values(self):
        """[0, 10] should normalize to [0.0, 1.0]."""
        result = min_max_normalize([0.0, 10.0])
        assert result == [0.0, 1.0]

    def test_equal_values(self):
        """All equal values should return 1.0 for positive, 0.0 for zero."""
        result = min_max_normalize([5.0, 5.0, 5.0])
        assert result == [1.0, 1.0, 1.0]


class TestCappedNormalize:
    """Test capped_normalize function."""

    def test_zero_returns_zero(self):
        assert capped_normalize(0, 100) == 0.0

    def test_at_cap_returns_one(self):
        assert capped_normalize(100, 100) == 1.0

    def test_above_cap_returns_one(self):
        assert capped_normalize(200, 100) == 1.0

    def test_below_cap(self):
        assert capped_normalize(50, 100) == 0.5


class TestPercentileNormalize:
    """Test percentile_normalize function."""

    def test_empty_list(self):
        assert percentile_normalize([]) == []

    def test_single_value(self):
        assert percentile_normalize([5.0]) == [1.0]

    def test_sorted_values(self):
        """Values should be normalized to their rank percentile."""
        result = percentile_normalize([1.0, 2.0, 3.0])
        assert result[0] < result[1] < result[2]

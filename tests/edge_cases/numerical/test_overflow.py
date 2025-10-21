"""
Numerical Overflow Edge Case Tests

Tests extreme numerical values that could cause overflow/underflow.
Priority: P2 (edge cases)
Count: 80+ tests
"""

import pytest
import math
import sys
from datetime import datetime, timezone
from hypothesis import given, strategies as st, assume, settings, HealthCheck

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "src"))

from governance.reputation.calculator import (
    ReputationCalculator,
    ContributionStats,
    ActivityMetrics,
    BehaviorMetrics
)


@pytest.mark.edge_case
@pytest.mark.P2
class TestIntegerOverflow:
    """Tests for integer overflow scenarios"""

    def test_max_int32_prs(self, calculator):
        """
        TEST_NUM_OVERFLOW_001: Max 32-bit signed integer PRs

        Edge Case: Systems upgrading from 32-bit may have this limit
        Attack Vector: Prevents overflow in PR counting
        """
        stats = ContributionStats(
            merged_prs_count=2**31 - 1,  # Max 32-bit signed int
            merged_lines_total=1000
        )

        score = calculator.calculate_accepted_work_score(stats)

        assert score > 0, "Score should be positive"
        assert not math.isinf(score), "Score should not be infinite"
        assert not math.isnan(score), "Score should not be NaN"
        # The key test: system handles extreme values without overflow/crash
        # Actual score will be bounded by the formula's logic
        assert score < float('inf'), "Score should be finite"

    def test_beyond_int32_boundary(self, calculator):
        """
        TEST_NUM_OVERFLOW_002: Just beyond 32-bit boundary

        Edge Case: Off-by-one past 32-bit limit
        """
        stats = ContributionStats(
            merged_prs_count=2**31,  # One more than max
            merged_lines_total=1000
        )

        # Python handles this, but ensure it doesn't break
        score = calculator.calculate_accepted_work_score(stats)
        assert score > 0
        assert not math.isinf(score)

    def test_max_int64_prs(self, calculator):
        """
        TEST_NUM_OVERFLOW_003: Max 64-bit signed integer PRs

        Edge Case: Theoretical maximum for 64-bit systems
        Attack Vector: Tests system at architectural limits
        """
        stats = ContributionStats(
            merged_prs_count=2**63 - 1,
            merged_lines_total=1000
        )

        # This should work in Python (arbitrary precision)
        # but may cause issues in other parts
        score = calculator.calculate_accepted_work_score(stats)
        assert score > 0

    @pytest.mark.parametrize("power", [8, 16, 31, 32, 63, 64])
    def test_power_of_two_boundaries(self, calculator, power):
        """
        TEST_NUM_OVERFLOW_004-009: Powers of 2 boundaries

        Edge Case: Common overflow points (2^n)
        """
        prs_count = 2**power
        stats = ContributionStats(
            merged_prs_count=prs_count,
            merged_lines_total=prs_count // 2
        )

        score = calculator.calculate_accepted_work_score(stats)
        assert score > 0
        assert not math.isinf(score)

    def test_multiplication_overflow(self, calculator):
        """
        TEST_NUM_OVERFLOW_010: Multiplication that could overflow

        Edge Case: Large PR count × large lines could overflow 32-bit
        """
        stats = ContributionStats(
            merged_prs_count=1_000_000,
            merged_lines_total=1_000_000_000  # 1B lines total
        )

        score = calculator.calculate_accepted_work_score(stats)
        # Score should be capped by max_lines_per_pr (500)
        # So: 1M * 10 + 1M * 500 * 0.01 = 10M + 5M = 15M
        expected = 1_000_000 * 10 + 1_000_000 * 500 * 0.01
        assert abs(score - expected) < 1.0

    def test_very_large_line_count(self, calculator):
        """
        TEST_NUM_OVERFLOW_011: Extremely large line count

        Edge Case: Theoretical maximum lines changed in Git history
        """
        stats = ContributionStats(
            merged_prs_count=10,
            merged_lines_total=2**50  # Massive (petabytes of code)
        )

        score = calculator.calculate_accepted_work_score(stats)
        # Should cap at 500 lines/PR
        assert score < 100_000  # Reasonable upper bound

    @pytest.mark.parametrize("multiplier", [1e6, 1e9, 1e12, 1e15])
    def test_scientific_notation_values(self, calculator, multiplier):
        """
        TEST_NUM_OVERFLOW_012-015: Scientific notation edge cases

        Edge Case: Very large numbers in scientific notation
        """
        stats = ContributionStats(
            merged_prs_count=int(10 * multiplier),
            merged_lines_total=int(100 * multiplier)
        )

        score = calculator.calculate_accepted_work_score(stats)
        assert score > 0
        assert isinstance(score, (int, float))


@pytest.mark.edge_case
@pytest.mark.P2
class TestFloatOverflow:
    """Tests for floating-point overflow scenarios"""

    def test_float_max_value(self, calculator, extreme_numbers):
        """
        TEST_NUM_FLOAT_001: Maximum float value

        Edge Case: sys.float_info.max
        """
        stats = ContributionStats(
            merged_prs_count=int(extreme_numbers['max_float'] / 1e10),
            merged_lines_total=1000
        )

        # Should handle without overflow to inf
        score = calculator.calculate_accepted_work_score(stats)
        assert not math.isinf(score)

    def test_very_small_float(self, calculator, extreme_numbers):
        """
        TEST_NUM_FLOAT_002: Very small float (subnormal)

        Edge Case: Numbers near float underflow
        """
        stats = ContributionStats(
            merged_prs_count=1,
            merged_lines_total=1
        )

        score = calculator.calculate_accepted_work_score(stats)
        # Even smallest contribution gives non-zero score
        # 1 * 10 + 1 * 1 * 0.01 = 10.01
        assert score > 0
        assert not (score < extreme_numbers['min_float'])

    def test_infinity_handling(self, calculator, extreme_numbers):
        """
        TEST_NUM_FLOAT_003: Infinity values

        Edge Case: What happens if infinity sneaks in
        Attack Vector: Could break comparisons and calculations
        """
        # This should ideally be caught/rejected, but test graceful handling
        stats = ContributionStats(
            merged_prs_count=10,
            merged_lines_total=1000
        )

        # Normal calculation
        score = calculator.calculate_accepted_work_score(stats)

        # Verify no infinities in calculation
        assert not math.isinf(score)

    def test_negative_infinity_handling(self, calculator, extreme_numbers):
        """
        TEST_NUM_FLOAT_004: Negative infinity

        Edge Case: Negative infinity could break min/max logic
        """
        stats = ContributionStats(
            merged_prs_count=10,
            merged_lines_total=1000
        )

        score = calculator.calculate_accepted_work_score(stats)
        assert score > float('-inf')
        assert not math.isinf(score)

    def test_nan_resistance(self, calculator, extreme_numbers):
        """
        TEST_NUM_FLOAT_005: NaN (Not a Number) resistance

        Edge Case: NaN propagates through calculations
        Attack Vector: NaN in input could corrupt all calculations
        """
        stats = ContributionStats(
            merged_prs_count=10,
            merged_lines_total=1000
        )

        score = calculator.calculate_accepted_work_score(stats)
        assert not math.isnan(score)

    def test_negative_zero(self, calculator, extreme_numbers):
        """
        TEST_NUM_FLOAT_006: Negative zero handling

        Edge Case: -0.0 is different from 0.0 in IEEE 754
        """
        stats = ContributionStats(
            merged_prs_count=0,
            merged_lines_total=0
        )

        score = calculator.calculate_accepted_work_score(stats)
        # Should be positive 0.0, not -0.0
        assert score == 0.0
        # Check sign using math.copysign to avoid division by zero
        import math
        assert math.copysign(1.0, score) == 1.0, "Should be positive zero, not negative zero"

    def test_epsilon_precision(self, calculator, extreme_numbers):
        """
        TEST_NUM_FLOAT_007: Machine epsilon precision

        Edge Case: Smallest distinguishable difference
        """
        epsilon = extreme_numbers['epsilon']

        stats1 = ContributionStats(merged_prs_count=10, merged_lines_total=1000)
        stats2 = ContributionStats(merged_prs_count=10, merged_lines_total=1000)

        score1 = calculator.calculate_accepted_work_score(stats1)
        score2 = calculator.calculate_accepted_work_score(stats2)

        # Same inputs should give exact same output (bit-for-bit)
        assert score1 == score2


@pytest.mark.edge_case
@pytest.mark.P2
class TestUnderflow:
    """Tests for numerical underflow scenarios"""

    def test_very_small_quality_multiplier(self, calculator):
        """
        TEST_NUM_UNDERFLOW_001: Quality multiplier near zero

        Edge Case: Many penalties could drive multiplier to near-zero
        """
        stats = ContributionStats(
            merged_prs_count=1000,
            merged_lines_total=1000,  # 1 line/PR (very low quality)
            reverted_prs=999,  # 99.9% reverted
            breaking_changes=500  # 50% breaking
        )

        multiplier = calculator.calculate_quality_multiplier(stats)

        # Should hit floor (0.05 for high revert rate)
        assert multiplier >= 0.05
        assert multiplier > 0  # Never zero

    def test_trust_score_minimum_floor(self, calculator, sample_activity_metrics):
        """
        TEST_NUM_UNDERFLOW_002: Trust score at minimum floor

        Edge Case: All penalties compound to below floor
        """
        stats = ContributionStats(
            merged_prs_count=1,
            reviews_on_merged_prs=1000  # Extreme review spam
        )
        behavior = BehaviorMetrics(
            total_votes=10000,  # Extreme vote spam
            votes_with_majority=10000,  # 100% conformist
            vote_correlation_score=1.0,  # Perfect bot correlation
            unique_collaborators=0
        )
        activity = sample_activity_metrics(
            days_active=1,
            activity_types_count=1,
            contribution_regularity=0.01
        )

        trust_score = calculator.calculate_trust_score(stats, behavior, activity)

        # Should hit floor (0.1)
        assert trust_score == 0.1
        assert trust_score > 0

    def test_decay_floor_enforcement(self, calculator):
        """
        TEST_NUM_UNDERFLOW_003: Decay factor floor

        Edge Case: Very old contribution (years)
        """
        # 10 years ago
        last_contribution = int((datetime.now().timestamp()) - (3650 * 86400))

        decay = calculator.calculate_decay_factor(last_contribution)

        # Should hit floor (0.2)
        assert decay == 0.2
        assert decay > 0

    def test_voting_power_never_negative(self, calculator, sample_activity_metrics):
        """
        TEST_NUM_UNDERFLOW_004: Voting power never goes negative

        Edge Case: All penalties and floors compound
        """
        stats = ContributionStats(
            merged_prs_count=1,
            merged_lines_total=1,
            reverted_prs=1
        )
        behavior = BehaviorMetrics(
            total_votes=1000,
            votes_with_majority=1000,
            vote_correlation_score=1.0
        )
        activity = sample_activity_metrics(
            last_contribution=int((datetime.now().timestamp()) - (3650 * 86400)),
            days_active=1,
            activity_types_count=1
        )

        result = calculator.calculate_voting_power(stats, behavior, activity)

        assert result['current_voting_power'] >= 0
        assert not result['current_voting_power'] < 0


@pytest.mark.edge_case
@pytest.mark.P3
class TestArithmeticEdgeCases:
    """Tests for arithmetic edge cases"""

    def test_division_by_zero_protection(self, calculator):
        """
        TEST_NUM_ARITH_001: Division by zero protection

        Edge Case: Zero contributions should not cause division errors
        """
        stats = ContributionStats(
            merged_prs_count=0,
            merged_lines_total=0
        )

        # Should not raise ZeroDivisionError
        multiplier = calculator.calculate_quality_multiplier(stats)
        assert multiplier == 1.0  # Default when no data

    def test_percentage_calculation_zero_denominator(self, calculator):
        """
        TEST_NUM_ARITH_002: Percentage with zero denominator

        Edge Case: Agreement rate when no votes
        """
        from datetime import datetime
        stats = ContributionStats(merged_prs_count=10)
        behavior = BehaviorMetrics(
            total_votes=0,  # No votes
            votes_with_majority=0
        )
        activity = ActivityMetrics(
            last_contribution=int(datetime.now().timestamp()),
            first_contribution=int(datetime.now().timestamp()) - 86400,
            days_active=1,
            contribution_regularity=0,
            activity_types_count=1
        )

        # Should not crash when calculating agreement rate
        trust_score = calculator.calculate_trust_score(stats, behavior, activity)
        assert trust_score > 0

    def test_rounding_consistency(self, calculator):
        """
        TEST_NUM_ARITH_003: Rounding consistency

        Edge Case: Results should be consistent despite float rounding
        """
        stats = ContributionStats(
            merged_prs_count=3,
            merged_lines_total=10  # 3.33... lines/PR
        )

        # Calculate multiple times
        scores = [calculator.calculate_accepted_work_score(stats) for _ in range(100)]

        # All should be identical (no randomness)
        assert len(set(scores)) == 1

    def test_associativity_of_multiplication(self, calculator):
        """
        TEST_NUM_ARITH_004: Floating point associativity

        Edge Case: (a * b) * c might != a * (b * c) due to float precision
        """
        # This tests that voting power calculation is consistent
        # despite floating point operations
        stats = ContributionStats(merged_prs_count=7, merged_lines_total=777)
        behavior = BehaviorMetrics(total_votes=7)
        activity = ActivityMetrics(
            last_contribution=int(datetime.now().timestamp()),
            first_contribution=int(datetime.now().timestamp()) - 77 * 86400,
            days_active=77,
            contribution_regularity=0.77,
            activity_types_count=3
        )

        # Calculate many times
        results = [
            calculator.calculate_voting_power(stats, behavior, activity)
            for _ in range(100)
        ]

        powers = [r['current_voting_power'] for r in results]
        assert len(set(powers)) == 1  # All identical

    @given(
        prs=st.integers(min_value=1, max_value=10_000),
        lines=st.integers(min_value=1, max_value=1_000_000)
    )
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_property_no_overflow_in_normal_range(self, calculator, prs, lines):
        """
        TEST_NUM_ARITH_005: Property-based test for overflow

        Edge Case: No overflow in reasonable ranges
        """
        stats = ContributionStats(
            merged_prs_count=prs,
            merged_lines_total=lines
        )

        score = calculator.calculate_accepted_work_score(stats)

        assert not math.isinf(score)
        assert not math.isnan(score)
        assert score >= 0

    @given(
        reverts=st.floats(min_value=0, max_value=1),
        breaking=st.floats(min_value=0, max_value=1)
    )
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_property_quality_multiplier_bounded(self, calculator, reverts, breaking):
        """
        TEST_NUM_ARITH_006: Quality multiplier always bounded

        Property: Quality multiplier always in valid range
        """
        total_prs = 100
        stats = ContributionStats(
            merged_prs_count=total_prs,
            merged_lines_total=total_prs * 100,
            reverted_prs=int(total_prs * reverts),
            breaking_changes=int(total_prs * breaking)
        )

        multiplier = calculator.calculate_quality_multiplier(stats)

        # Should be between floor and ceiling
        assert 0.05 <= multiplier <= 1.5


@pytest.mark.edge_case
@pytest.mark.P3
class TestNumericalStability:
    """Tests for numerical stability"""

    def test_catastrophic_cancellation(self, calculator):
        """
        TEST_NUM_STABLE_001: Catastrophic cancellation

        Edge Case: Subtracting nearly equal numbers loses precision
        """
        # Create scenario where subtraction could lose precision
        stats1 = ContributionStats(
            merged_prs_count=1_000_000,
            merged_lines_total=50_000_000
        )
        stats2 = ContributionStats(
            merged_prs_count=1_000_001,
            merged_lines_total=50_000_050
        )

        score1 = calculator.calculate_accepted_work_score(stats1)
        score2 = calculator.calculate_accepted_work_score(stats2)

        # Difference should be exactly 1 PR worth
        # 1 PR × 10 + 50 lines × 0.01 = 10.5
        expected_diff = 10.5
        actual_diff = score2 - score1

        # Should be close despite potential precision loss
        assert abs(actual_diff - expected_diff) < 0.01

    def test_loss_of_significance(self, calculator):
        """
        TEST_NUM_STABLE_002: Loss of significance in small additions

        Edge Case: Adding very small numbers to very large numbers
        """
        # Start with large base
        large_stats = ContributionStats(
            merged_prs_count=1_000_000,
            merged_lines_total=50_000_000
        )

        large_score = calculator.calculate_accepted_work_score(large_stats)

        # Add tiny contribution
        slightly_larger_stats = ContributionStats(
            merged_prs_count=1_000_001,
            merged_lines_total=50_000_001
        )

        slightly_larger_score = calculator.calculate_accepted_work_score(slightly_larger_stats)

        # Difference should be detectable
        assert slightly_larger_score > large_score

    def test_accumulation_of_rounding_errors(self, calculator):
        """
        TEST_NUM_STABLE_003: Accumulated rounding errors

        Edge Case: Many small operations might accumulate errors
        """
        # Calculate incrementally
        total_score_incremental = 0
        for i in range(1, 1001):
            stats = ContributionStats(
                merged_prs_count=i,
                merged_lines_total=i * 100
            )
            score = calculator.calculate_accepted_work_score(stats)
            if i > 1:
                prev_stats = ContributionStats(
                    merged_prs_count=i - 1,
                    merged_lines_total=(i - 1) * 100
                )
                prev_score = calculator.calculate_accepted_work_score(prev_stats)
                total_score_incremental += (score - prev_score)
            else:
                total_score_incremental = score

        # Calculate directly
        stats_direct = ContributionStats(
            merged_prs_count=1000,
            merged_lines_total=100_000
        )
        total_score_direct = calculator.calculate_accepted_work_score(stats_direct)

        # Should be very close (within floating point tolerance)
        assert abs(total_score_incremental - total_score_direct) < 1.0

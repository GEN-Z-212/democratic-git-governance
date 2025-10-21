"""
Investigation of formula calculations to understand discrepancies
"""

import sys
from pathlib import Path
import json

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from governance.reputation.calculator import (
    ReputationCalculator,
    ContributionStats
)

# Load config
config_path = Path(__file__).parent.parent / ".governance" / "config.json"
with open(config_path) as f:
    config = json.load(f)

calculator = ReputationCalculator(config['reputation_config'])

# Test case from the failing test
stats = ContributionStats(
    merged_prs_count=10,
    merged_lines_total=0,  # THIS IS THE KEY - default is 0!
    reverted_prs=2,
    breaking_changes=1,
    security_contributions=3
)

print("Input stats:")
print(f"  merged_prs_count: {stats.merged_prs_count}")
print(f"  merged_lines_total: {stats.merged_lines_total}")
print(f"  reverted_prs: {stats.reverted_prs}")
print(f"  breaking_changes: {stats.breaking_changes}")
print(f"  security_contributions: {stats.security_contributions}")

print("\nManual calculation:")
multiplier = 1.0
print(f"  Base: {multiplier}")

# Revert penalty
revert_penalty = 0.8 * (stats.reverted_prs / stats.merged_prs_count)
multiplier -= revert_penalty
print(f"  After revert penalty (-{revert_penalty:.2f}): {multiplier:.2f}")

# Breaking penalty
breaking_penalty = 0.6 * (stats.breaking_changes / stats.merged_prs_count)
multiplier -= breaking_penalty
print(f"  After breaking penalty (-{breaking_penalty:.2f}): {multiplier:.2f}")

# Low-quality PR penalty (THE HIDDEN FACTOR)
avg_lines = stats.merged_lines_total / stats.merged_prs_count
low_quality_threshold = 20
if avg_lines < low_quality_threshold:
    low_quality_penalty = 0.5
    size_ratio = avg_lines / low_quality_threshold  # 0/20 = 0
    penalty_amount = low_quality_penalty * (1.0 - size_ratio)  # 0.5 * 1.0 = 0.5
    multiplier -= penalty_amount
    print(f"  After low-quality penalty (-{penalty_amount:.2f}): {multiplier:.2f}")
    print(f"    (avg_lines={avg_lines}, threshold={low_quality_threshold}, size_ratio={size_ratio:.2f})")

# Security bonus
security_bonus = 0.5 * (stats.security_contributions / stats.merged_prs_count)
multiplier += security_bonus
print(f"  After security bonus (+{security_bonus:.2f}): {multiplier:.2f}")

# Clamp to limits
min_mult = 0.3
max_mult = 1.5
clamped = max(min_mult, min(max_mult, multiplier))
print(f"  After clamping to [{min_mult}, {max_mult}]: {clamped:.2f}")

actual = calculator.calculate_quality_multiplier(stats)
print(f"\nActual result from calculator: {actual:.2f}")

print("\n" + "="*60)
print("Test with lines set:")
stats2 = ContributionStats(
    merged_prs_count=10,
    merged_lines_total=1000,  # Now set to reasonable value
    reverted_prs=2,
    breaking_changes=1,
    security_contributions=3
)

print("\nInput stats (with lines):")
print(f"  merged_prs_count: {stats2.merged_prs_count}")
print(f"  merged_lines_total: {stats2.merged_lines_total}")
print(f"  avg_lines_per_pr: {stats2.merged_lines_total / stats2.merged_prs_count}")

actual2 = calculator.calculate_quality_multiplier(stats2)
print(f"\nActual result: {actual2:.2f}")

# Manual calculation
multiplier2 = 1.0
multiplier2 -= 0.8 * (2 / 10)  # -0.16
multiplier2 -= 0.6 * (1 / 10)  # -0.06
# No low-quality penalty (100 lines > 20)
multiplier2 += 0.5 * (3 / 10)  # +0.15
print(f"Expected (no low-quality penalty): {multiplier2:.2f}")
print(f"Match: {abs(actual2 - multiplier2) < 0.01}")

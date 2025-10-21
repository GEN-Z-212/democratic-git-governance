"""
Voting Power Calculation Engine

Calculates contributor voting power based on:
1. Accepted Work Score (from contributions)
2. Trust Score (anti-bot detection)
3. Decay Factor (inactivity penalty)
"""

import json
import math
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict


@dataclass
class ContributionStats:
    """Statistics about a contributor's work"""
    merged_prs_count: int = 0
    merged_lines_total: int = 0
    tests_merged: int = 0
    critical_fixes_merged: int = 0
    security_contributions: int = 0
    reviews_on_merged_prs: int = 0
    substantive_review_comments: int = 0
    bugs_caught_in_review: int = 0
    valid_bug_reports: int = 0
    merged_documentation_commits: int = 0
    reverted_prs: int = 0
    breaking_changes: int = 0


@dataclass
class ActivityMetrics:
    """Metrics about contributor activity patterns"""
    last_contribution: int  # Unix timestamp
    first_contribution: int  # Unix timestamp
    days_active: int
    contribution_regularity: float
    activity_types_count: int


@dataclass
class BehaviorMetrics:
    """Metrics for bot detection"""
    total_votes: int = 0
    votes_with_majority: int = 0
    vote_correlation_score: float = 0.0
    helpful_votes_received: int = 0
    unique_collaborators: int = 0


class ReputationCalculator:
    """Calculates contributor voting power"""

    def __init__(self, config: Dict):
        """
        Initialize calculator with configuration

        Args:
            config: Reputation configuration from .governance/config.json
        """
        self.config = config
        self.contribution_scores = config["contribution_scores"]
        self.quality_metrics = config["quality_metrics"]
        self.voting_power_limits = config["voting_power_limits"]
        self.decay_config = config["decay_config"]

    def calculate_accepted_work_score(self, stats: ContributionStats) -> float:
        """
        Calculate Accepted Work Score from contribution statistics

        SECURITY FIX: Now includes quality checks to prevent spam attacks

        Args:
            stats: Contribution statistics

        Returns:
            Accepted work score (before quality multiplier)
        """
        score = 0.0

        # Code contributions with minimum lines requirement
        # FIX: Prevent trivial PR spam - only give base score for PRs >= 50 lines
        if stats.merged_prs_count > 0:
            min_lines_for_base = self.contribution_scores.get("min_lines_for_pr_base", 50)
            avg_lines_per_pr = stats.merged_lines_total / stats.merged_prs_count

            if avg_lines_per_pr >= min_lines_for_base:
                # Full base score for substantial PRs
                score += stats.merged_prs_count * self.contribution_scores["merged_pr_base"]
            else:
                # Reduced base score for small PRs (proportional to size)
                size_ratio = avg_lines_per_pr / min_lines_for_base
                score += stats.merged_prs_count * self.contribution_scores["merged_pr_base"] * size_ratio

        # Lines contribution (capped per PR)
        if stats.merged_prs_count > 0:
            avg_lines_per_pr = min(
                stats.merged_lines_total / stats.merged_prs_count,
                self.contribution_scores["max_lines_per_pr"]
            )
            score += stats.merged_prs_count * avg_lines_per_pr * self.contribution_scores["lines_per_point"]

        # Test contributions
        score += stats.tests_merged * self.contribution_scores["tests_bonus"]

        # Critical fixes
        score += stats.critical_fixes_merged * self.contribution_scores["critical_bug_fix"]

        # Security contributions
        score += stats.security_contributions * self.contribution_scores["security_improvement"]

        # Review contributions with quality check
        # FIX: Prevent review spam - require minimum substantive ratio
        if stats.reviews_on_merged_prs > 0:
            review_config = self.config.get("review_quality_config", {})
            min_substantive_ratio = review_config.get("min_substantive_ratio", 0.30)

            substantive_ratio = stats.substantive_review_comments / stats.reviews_on_merged_prs

            if substantive_ratio >= min_substantive_ratio:
                # High quality reviews - full credit
                score += stats.reviews_on_merged_prs * self.contribution_scores["review_base"]
            else:
                # Low quality reviews - reduced credit
                # Give full credit for substantive reviews, reduced credit for simple approvals
                review_base_simple = self.contribution_scores.get("review_base_for_simple", 1)
                score += stats.substantive_review_comments * self.contribution_scores["review_base"]
                score += (stats.reviews_on_merged_prs - stats.substantive_review_comments) * review_base_simple

        # Additional review bonuses
        score += stats.substantive_review_comments * self.contribution_scores["substantive_comment"]
        score += stats.bugs_caught_in_review * self.contribution_scores["bug_caught_in_review"]

        # Issue contributions
        score += stats.valid_bug_reports * self.contribution_scores["bug_report_confirmed"]

        # Documentation
        score += stats.merged_documentation_commits * self.contribution_scores["documentation_commit"]

        return score

    def calculate_quality_multiplier(self, stats: ContributionStats) -> float:
        """
        Calculate quality multiplier based on work quality

        SECURITY FIX: Now includes penalty for low-quality PRs

        Args:
            stats: Contribution statistics

        Returns:
            Quality multiplier (clamped between min and max)
        """
        if stats.merged_prs_count == 0:
            return 1.0

        multiplier = 1.0

        # Penalty for reverted PRs (increased from 0.5 to 0.8)
        revert_rate = stats.reverted_prs / stats.merged_prs_count
        multiplier -= revert_rate * self.quality_metrics["revert_penalty"]

        # Penalty for breaking changes (increased from 0.3 to 0.6)
        breaking_rate = stats.breaking_changes / stats.merged_prs_count
        multiplier -= breaking_rate * self.quality_metrics["breaking_change_penalty"]

        # FIX: Penalty for low-quality PRs (tiny PRs)
        if stats.merged_prs_count > 0:
            avg_lines = stats.merged_lines_total / stats.merged_prs_count
            low_quality_threshold = self.quality_metrics.get("low_quality_pr_threshold", 20)

            if avg_lines < low_quality_threshold:
                # Penalize accounts with consistently tiny PRs
                low_quality_penalty = self.quality_metrics.get("low_quality_penalty", 0.5)
                size_ratio = avg_lines / low_quality_threshold
                multiplier -= low_quality_penalty * (1.0 - size_ratio)

        # Bonus for security contributions
        security_rate = stats.security_contributions / stats.merged_prs_count
        multiplier += security_rate * self.quality_metrics["security_bonus"]

        # CRITICAL FIX: Dynamic minimum based on revert rate (prevents spam attacks)
        # For accounts with high revert rates, dramatically reduce the floor
        min_mult = self.quality_metrics["min_multiplier"]
        if stats.merged_prs_count >= 5:  # Only apply to meaningful sample size
            if revert_rate >= 0.80:  # 80%+ reverted = malicious
                min_mult = 0.05  # Near-zero power
            elif revert_rate >= 0.50:  # 50-80% reverted = very low quality
                min_mult = 0.10

        # Clamp to configured limits
        max_mult = self.quality_metrics["max_multiplier"]

        return max(min_mult, min(max_mult, multiplier))

    def calculate_trust_score(
        self,
        stats: ContributionStats,
        behavior: BehaviorMetrics,
        activity: ActivityMetrics,
        contribution_dates: Optional[List[int]] = None,
        community_average_velocity: Optional[float] = None
    ) -> float:
        """
        Calculate trust score (anti-bot detection)

        SECURITY FIX: Now includes timing entropy and reputation velocity checks

        Args:
            stats: Contribution statistics
            behavior: Behavior metrics
            activity: Activity metrics
            contribution_dates: List of contribution timestamps (for timing entropy)
            community_average_velocity: Average reputation velocity for community

        Returns:
            Trust score (multiplicative factor)
        """
        # Start with base trust
        trust_score = 1.0

        # Get trust configuration
        trust_config = self.config.get("trust_score_config", {})
        red_flags = trust_config.get("red_flags", {})
        penalties = trust_config.get("penalties", {})
        green_flags = trust_config.get("green_flags", {})
        bonuses = trust_config.get("bonuses", {})

        # RED FLAG 1: Vote-to-Contribution Ratio
        if stats.merged_prs_count > 0:
            vote_contrib_ratio = behavior.total_votes / max(stats.merged_prs_count, 1)

            if vote_contrib_ratio > red_flags.get("vote_to_contribution_severe", 10):
                trust_score *= penalties.get("vote_spam_severe", 0.5)
            elif vote_contrib_ratio > red_flags.get("vote_to_contribution_moderate", 5):
                trust_score *= penalties.get("vote_spam_moderate", 0.7)

        # RED FLAG 2: Agreement Rate Anomaly
        if behavior.total_votes > 0:
            agreement_rate = behavior.votes_with_majority / behavior.total_votes

            if agreement_rate > red_flags.get("agreement_rate_too_high", 0.95):
                trust_score *= penalties.get("agreement_anomaly", 0.6)
            elif agreement_rate < red_flags.get("agreement_rate_too_low", 0.20):
                trust_score *= penalties.get("agreement_anomaly", 0.7)

        # RED FLAG 3: Low Activity Diversity
        if activity.activity_types_count < red_flags.get("low_activity_diversity_threshold", 2):
            trust_score *= penalties.get("low_diversity", 0.8)

        # RED FLAG 4: Correlated Voting Patterns
        if behavior.vote_correlation_score > red_flags.get("correlation_severe", 0.90):
            trust_score *= penalties.get("correlation_severe", 0.2)
        elif behavior.vote_correlation_score > red_flags.get("correlation_moderate", 0.85):
            trust_score *= penalties.get("correlation_moderate", 0.5)

        # RED FLAG 5: Review Spam (NEW FIX)
        if stats.merged_prs_count > 0 and stats.reviews_on_merged_prs > 0:
            review_contrib_ratio = stats.reviews_on_merged_prs / max(stats.merged_prs_count, 1)

            # Check if user is review spamming (many reviews, few contributions)
            if review_contrib_ratio > red_flags.get("review_to_contribution_severe", 50):
                trust_score *= penalties.get("review_spam", 0.6)

            # Check review quality (substantive ratio)
            if stats.reviews_on_merged_prs > 5:  # Only check if significant review activity
                substantive_ratio = stats.substantive_review_comments / stats.reviews_on_merged_prs
                low_substantive_threshold = red_flags.get("low_substantive_review_ratio", 0.20)

                if substantive_ratio < low_substantive_threshold:
                    trust_score *= penalties.get("low_review_quality", 0.7)

        # RED FLAG 6: Low PR Quality (NEW FIX)
        if stats.merged_prs_count > 3:  # Only check if meaningful sample size
            avg_lines = stats.merged_lines_total / stats.merged_prs_count
            low_pr_quality_threshold = red_flags.get("low_pr_quality_ratio", 0.50)

            # Calculate what percentage of PRs are likely low quality (< 20 lines)
            # This is an estimate based on average
            if avg_lines < 30:  # Very low average suggests many tiny PRs
                trust_score *= penalties.get("low_pr_quality", 0.7)

        # GREEN FLAG 1: Long-term Consistent Participation
        if (activity.days_active > green_flags.get("long_term_days", 180) and
            activity.contribution_regularity > green_flags.get("long_term_regularity", 0.6)):
            trust_score *= bonuses.get("long_term_participation", 1.2)

        # GREEN FLAG 2: Peer Recognition
        if stats.merged_prs_count > 0:
            recognition_ratio = behavior.helpful_votes_received / stats.merged_prs_count
            if recognition_ratio > green_flags.get("peer_recognition_ratio", 0.5):
                trust_score *= bonuses.get("peer_recognition", 1.15)

        # GREEN FLAG 3: Diverse Collaboration
        if behavior.unique_collaborators > green_flags.get("diverse_collaborators", 10):
            trust_score *= bonuses.get("diverse_collaboration", 1.1)

        # GREEN FLAG 4: Proof of Personhood (verified unique human)
        # SECURITY FIX (Finding #11): Apply ×1.3 bonus if verified
        # Note: This is applied by the verifier module when integrated
        # The bonus is in config but requires external verification provider
        # See src/governance/verification/proof_of_personhood.py for integration

        # CRITICAL FIX: RED FLAG 7: Timing Entropy (bot detection)
        if contribution_dates and len(contribution_dates) >= 5:
            timing_entropy = self.calculate_timing_entropy(contribution_dates)
            if timing_entropy < red_flags.get("timing_entropy_threshold", 2.5):
                trust_score *= penalties.get("timing_regular", 0.7)
                # Log for debugging
                if timing_entropy < 1.5:
                    print(f"  ⚠️  Very low timing entropy detected: {timing_entropy:.2f} (possible bot)")

        # CRITICAL FIX: RED FLAG 8: Reputation Velocity (rapid growth detection)
        if stats.merged_prs_count > 0:
            velocity_ratio = self.calculate_reputation_velocity(stats, activity, community_average_velocity)
            if velocity_ratio > red_flags.get("reputation_velocity_multiplier", 4.0):
                trust_score *= penalties.get("rapid_reputation", 0.7)
                # Log for debugging
                if velocity_ratio > 10.0:
                    print(f"  ⚠️  Very high reputation velocity: {velocity_ratio:.1f}x average (possible bot farm)")

        # SECURITY FIX (Finding #9): RED FLAG 9: Vote Pattern Anomaly (vote buying detection)
        # Detect sudden behavioral changes that could indicate vote buying
        if behavior.total_votes >= 10:  # Need meaningful sample size
            # Calculate vote pattern consistency
            pattern_anomaly = self.detect_vote_pattern_anomaly(behavior, contribution_dates)

            if pattern_anomaly > red_flags.get("vote_pattern_anomaly_threshold", 0.70):
                # High anomaly score suggests sudden behavioral shift
                trust_score *= penalties.get("vote_pattern_anomaly", 0.6)
                # Log for investigation
                if pattern_anomaly > 0.85:
                    print(f"  ⚠️  Vote pattern anomaly detected: {pattern_anomaly:.2f} (possible vote buying)")

        # Clamp to limits
        limits = trust_config.get("limits", {})
        min_trust = limits.get("min_trust_score", 0.1)
        max_trust = limits.get("max_trust_score", 1.5)

        return max(min_trust, min(max_trust, trust_score))

    def calculate_decay_factor(self, last_contribution_timestamp: int, reference_time: Optional[int] = None) -> float:
        """
        Calculate decay factor based on inactivity

        SECURITY FIX (Finding #4): Made deterministic by using reference_time parameter
        instead of datetime.now(). This ensures nodes compute identical state.

        Args:
            last_contribution_timestamp: Unix timestamp of last contribution
            reference_time: Reference timestamp for decay calculation (e.g., latest commit time).
                           If None, uses current time (for backward compatibility, but non-deterministic).

        Returns:
            Decay factor (1.0 = no decay, 0.2 = maximum decay)
        """
        if reference_time is None:
            # Fallback to current time for backward compatibility
            # WARNING: This is non-deterministic and should only be used for testing
            reference_time = int(datetime.now().timestamp())

        days_since = (reference_time - last_contribution_timestamp) / 86400

        grace_period = self.decay_config["grace_period_days"]

        if days_since <= grace_period:
            return 1.0

        days_decaying = days_since - grace_period
        decay_rate = self.decay_config["decay_rate_per_day"]
        decay_factor = 1.0 - (days_decaying * decay_rate)

        # Clamp to minimum
        min_decay = self.decay_config["minimum_decay_factor"]
        return max(min_decay, decay_factor)

    def calculate_voting_power(
        self,
        stats: ContributionStats,
        behavior: BehaviorMetrics,
        activity: ActivityMetrics,
        contribution_dates: Optional[List[int]] = None,
        community_average_velocity: Optional[float] = None,
        reference_time: Optional[int] = None
    ) -> Dict[str, float]:
        """
        Calculate complete voting power for a contributor

        SECURITY FIX (Finding #4): Now accepts reference_time for deterministic decay calculation

        Args:
            stats: Contribution statistics
            behavior: Behavior metrics
            activity: Activity metrics
            contribution_dates: List of contribution timestamps (for timing entropy)
            community_average_velocity: Average reputation velocity for community
            reference_time: Reference timestamp for decay calculation (for determinism)

        Returns:
            Dictionary with breakdown of voting power calculation
        """
        # If no merged contributions, no voting power
        if stats.merged_prs_count == 0:
            return {
                "accepted_work_score": 0.0,
                "quality_multiplier": 0.0,
                "trust_score": 0.0,
                "decay_factor": 0.0,
                "newbie_multiplier": 0.0,
                "current_voting_power": 0.0
            }

        # Calculate base accepted work
        base_work = self.calculate_accepted_work_score(stats)

        # Apply quality multiplier
        quality_mult = self.calculate_quality_multiplier(stats)
        accepted_work = base_work * quality_mult

        # Calculate trust score with timing entropy and velocity checks
        trust_score = self.calculate_trust_score(
            stats,
            behavior,
            activity,
            contribution_dates,
            community_average_velocity
        )

        # Calculate decay factor (deterministic with reference_time)
        decay_factor = self.calculate_decay_factor(activity.last_contribution, reference_time)

        # Calculate voting power
        voting_power = accepted_work * trust_score * decay_factor

        # Apply newbie progression if applicable
        newbie_multiplier = 1.0
        if activity.days_active < self.voting_power_limits["newbie_days_threshold"]:
            newbie_progress = activity.days_active / self.voting_power_limits["newbie_days_threshold"]
            newbie_multiplier = 0.3 + (0.7 * newbie_progress)
            voting_power *= newbie_multiplier

        # Apply hard cap
        max_power = self.voting_power_limits["maximum_individual_power"]
        voting_power = min(voting_power, max_power)

        # FIX: Apply minimum floor ONLY to trusted, established contributors
        # This prevents bot accounts from benefiting from the floor
        if voting_power > 0:
            is_established = activity.days_active >= self.voting_power_limits["newbie_days_threshold"]
            has_real_work = stats.merged_prs_count >= self.voting_power_limits.get("minimum_prs_for_established", 5)
            is_trusted = trust_score >= self.voting_power_limits.get("minimum_trust_for_established", 0.8)

            if is_established and has_real_work and is_trusted:
                min_power = self.voting_power_limits["minimum_established_power"]
                voting_power = max(voting_power, min_power)

        return {
            "accepted_work_score": accepted_work,
            "quality_multiplier": quality_mult,
            "trust_score": trust_score,
            "decay_factor": decay_factor,
            "newbie_multiplier": newbie_multiplier,
            "current_voting_power": voting_power
        }

    def calculate_timing_entropy(self, contribution_dates: List[int]) -> float:
        """
        Calculate Shannon entropy of contribution timing

        Low entropy suggests bot behavior (contributions at regular intervals).
        High entropy suggests human behavior (irregular timing).

        Args:
            contribution_dates: List of contribution timestamps

        Returns:
            Shannon entropy (0.0 = regular bot, higher = human)
        """
        if len(contribution_dates) < 5:
            return 3.0  # Not enough data, assume human

        # Convert timestamps to hours of day (0-23)
        hours = [(int(ts) % 86400) // 3600 for ts in contribution_dates]

        # Count frequency of each hour
        hour_counts = {}
        for hour in hours:
            hour_counts[hour] = hour_counts.get(hour, 0) + 1

        # Calculate Shannon entropy
        import math
        total = len(hours)
        entropy = 0.0

        for count in hour_counts.values():
            if count > 0:
                p = count / total
                entropy -= p * math.log2(p)

        return entropy

    def calculate_reputation_velocity(
        self,
        stats: ContributionStats,
        activity: ActivityMetrics,
        community_average_velocity: float = None
    ) -> float:
        """
        Calculate reputation gain velocity and compare to community average

        Rapid reputation gain suggests bot/farm behavior.

        Args:
            stats: Contribution statistics
            activity: Activity metrics
            community_average_velocity: Average reputation/day for community

        Returns:
            Velocity multiplier (> 1.0 = faster than average)
        """
        if activity.days_active == 0:
            return 0.0

        # Calculate this contributor's velocity
        total_score = (
            stats.merged_prs_count * 10 +
            stats.merged_lines_total * 0.01 +
            stats.reviews_on_merged_prs * 5
        )

        velocity = total_score / max(activity.days_active, 1)

        # If no community average provided, use a reasonable default
        if community_average_velocity is None:
            community_average_velocity = 2.0  # ~2 points per day

        if community_average_velocity == 0:
            return 1.0

        velocity_ratio = velocity / community_average_velocity

        return velocity_ratio

    def calculate_activity_regularity(
        self,
        contribution_dates: List[int],
        first_contribution: int,
        reference_time: Optional[int] = None
    ) -> float:
        """
        Calculate activity regularity score

        SECURITY FIX: Now accepts reference_time for deterministic calculation

        Args:
            contribution_dates: List of contribution timestamps
            first_contribution: Timestamp of first contribution
            reference_time: Reference timestamp for calculation (for determinism)

        Returns:
            Regularity score (0.0 to 1.0)
        """
        if not contribution_dates:
            return 0.0

        if reference_time is None:
            # Fallback to current time (non-deterministic, for testing only)
            reference_time = int(datetime.now().timestamp())

        days_active = (reference_time - first_contribution) / 86400

        if days_active < 1:
            return 1.0

        # Count unique days with contributions
        unique_days = len(set(int(ts / 86400) for ts in contribution_dates))

        # Expected contribution days (assume 10% of days should have activity)
        expected_days = days_active * 0.1

        regularity = min(unique_days / max(expected_days, 1), 1.0)

        return regularity

    def count_activity_types(self, stats: ContributionStats) -> int:
        """
        Count how many different types of activities contributor has done

        Args:
            stats: Contribution statistics

        Returns:
            Number of activity types (1-5)
        """
        count = 0

        if stats.merged_prs_count > 0:
            count += 1
        if stats.reviews_on_merged_prs > 0:
            count += 1
        if stats.valid_bug_reports > 0:
            count += 1
        if stats.merged_documentation_commits > 0:
            count += 1
        # Community activities would be tracked separately
        # This is a simplified version

        return count

    def detect_vote_pattern_anomaly(
        self,
        behavior: BehaviorMetrics,
        contribution_dates: Optional[List[int]] = None
    ) -> float:
        """
        Detect anomalous voting patterns that could indicate vote buying

        SECURITY FIX (Finding #9): Detects sudden behavioral changes

        This detects:
        - Sudden changes in agreement rate (bought accounts voting differently)
        - Unusual vote-to-contribution timing patterns
        - Voting behavior inconsistent with contribution activity

        Args:
            behavior: Behavior metrics
            contribution_dates: List of contribution timestamps

        Returns:
            Anomaly score (0.0 = normal, 1.0 = highly anomalous)
        """
        anomaly_score = 0.0

        # Check 1: Agreement rate extremes (should be moderate for genuine users)
        # Bought votes tend to cluster at extremes (always agree or always disagree)
        if behavior.total_votes > 0:
            agreement_rate = behavior.votes_with_majority / behavior.total_votes

            # Natural voting has some disagreement
            # Extremes suggest automated or bought behavior
            if agreement_rate > 0.95:  # Always agree
                anomaly_score += 0.4
            elif agreement_rate < 0.10:  # Always disagree
                anomaly_score += 0.4
            elif 0.40 <= agreement_rate <= 0.60:  # Healthy disagreement
                anomaly_score -= 0.1  # Reduce anomaly score (more natural)

        # Check 2: Vote correlation consistency
        # Sudden high correlation after low correlation suggests coordination
        if behavior.vote_correlation_score > 0.0:
            # High correlation is suspicious if previously independent
            if behavior.vote_correlation_score > 0.85:
                anomaly_score += 0.3

        # Check 3: Voting-to-contribution ratio shift
        # Bought accounts suddenly vote more without contributing more
        # This is a simplified heuristic - full implementation would track historical ratios
        if behavior.total_votes > 0:
            # If someone votes a lot but contributes little, suspicious
            # (This is already caught by vote_spam, but we double-check)
            vote_bias = min(behavior.total_votes / 10.0, 1.0)  # Normalize
            anomaly_score += vote_bias * 0.2

        # Check 4: Collaboration diversity vs voting activity
        # Genuine contributors collaborate widely, bought accounts isolated
        if behavior.total_votes > 20:  # Significant voting activity
            if behavior.unique_collaborators < 3:  # But isolated
                anomaly_score += 0.3

        # Clamp to [0, 1]
        return max(0.0, min(1.0, anomaly_score))

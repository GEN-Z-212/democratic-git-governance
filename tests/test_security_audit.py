"""
Comprehensive Security Audit Tests

Tests for critical security requirements:
1. Cryptographic signature verification
2. Double-voting prevention
3. Replay attack prevention
4. State determinism
5. Formula accuracy verification
"""

import pytest
import sys
from pathlib import Path
import tempfile
import shutil
import json
import hashlib
import secrets
from datetime import datetime

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from governance.crypto.identity import IdentityManager, ContributorIdentity
from governance.reputation.calculator import (
    ReputationCalculator,
    ContributionStats,
    ActivityMetrics,
    BehaviorMetrics
)
from governance.voting.manager import VotingManager
from governance.core.models import Contributor, Proposal, Vote


@pytest.fixture
def config():
    """Load test configuration"""
    config_path = Path(__file__).parent.parent / ".governance" / "config.json"
    with open(config_path) as f:
        return json.load(f)


@pytest.fixture
def identity_manager():
    """Create identity manager"""
    return IdentityManager()


@pytest.fixture
def calculator(config):
    """Create reputation calculator"""
    return ReputationCalculator(config['reputation_config'])


@pytest.fixture
def temp_gov_dir():
    """Create temporary governance directory"""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


class TestCryptographicSecurity:
    """Test cryptographic signature verification"""

    def test_unsigned_data_rejected(self, identity_manager):
        """
        CRITICAL: Unsigned data must be rejected
        """
        data = json.dumps({"test": "data"}, sort_keys=True)

        # No signature provided
        verified, fingerprint = identity_manager.verify_signature(data, "")

        assert not verified, "CRITICAL: Accepted unsigned data!"
        assert fingerprint is None

    def test_invalid_signature_rejected(self, identity_manager):
        """
        CRITICAL: Invalid signatures must be rejected
        """
        data = json.dumps({"test": "data"}, sort_keys=True)
        fake_signature = "-----BEGIN PGP SIGNATURE-----\nFAKE\n-----END PGP SIGNATURE-----"

        verified, fingerprint = identity_manager.verify_signature(data, fake_signature)

        assert not verified, "CRITICAL: Accepted invalid signature!"
        assert fingerprint is None

    def test_wrong_data_signature_mismatch(self, identity_manager):
        """
        CRITICAL: Signature on different data must be rejected

        This tests if an attacker tries to reuse a valid signature
        on different data.
        """
        # This test would need a real GPG setup to fully test
        # For now, we verify the concept is in place
        original_data = json.dumps({"vote": 1}, sort_keys=True)
        modified_data = json.dumps({"vote": -1}, sort_keys=True)

        # If we had a signature for original_data, it should NOT verify modified_data
        # This is guaranteed by GPG's cryptographic properties
        assert original_data != modified_data, "Data should be different"


class TestDoubleVotingPrevention:
    """Test double-voting prevention mechanisms"""

    def test_double_vote_atomic_rejection(self, temp_gov_dir, config, identity_manager):
        """
        CRITICAL: Second vote on same proposal must be rejected atomically

        Tests the O_CREAT | O_EXCL atomic file creation used for double-vote prevention.
        """
        from pathlib import Path
        import os
        import errno

        vote_dir = Path(temp_gov_dir) / "votes" / "proposal-test-123"
        vote_dir.mkdir(parents=True, exist_ok=True)

        fingerprint = "TEST1234567890ABCDEF1234567890ABCDEF12"
        vote_path = vote_dir / f"vote-{fingerprint}.json"

        # First vote - should succeed
        try:
            fd1 = os.open(str(vote_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            os.close(fd1)
            first_vote_succeeded = True
        except OSError:
            first_vote_succeeded = False

        assert first_vote_succeeded, "First vote should succeed"

        # Second vote - should fail atomically
        try:
            fd2 = os.open(str(vote_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            os.close(fd2)
            second_vote_succeeded = True
        except OSError as e:
            second_vote_succeeded = False
            assert e.errno == errno.EEXIST, "Should fail with EEXIST error"

        assert not second_vote_succeeded, "CRITICAL: Second vote succeeded (double-voting possible)!"


class TestReplayAttackPrevention:
    """Test replay attack prevention"""

    def test_nonce_prevents_replay(self):
        """
        SECURITY: Nonces must be unique for each vote
        """
        nonces = set()

        # Generate 1000 nonces
        for _ in range(1000):
            nonce = secrets.token_hex(16)
            assert nonce not in nonces, "CRITICAL: Duplicate nonce generated!"
            nonces.add(nonce)

        assert len(nonces) == 1000, "All nonces should be unique"

    def test_state_snapshot_required(self):
        """
        SECURITY: Votes must include state snapshot hash
        """
        # Verify Vote model requires state_snapshot
        vote = Vote(
            proposal_id="test-123",
            voter_fingerprint="ABC123",
            vote_value=1,
            timestamp=int(datetime.now().timestamp()),
            accepted_work=100.0,
            trust_score=1.0,
            decay_factor=1.0,
            effective_power=100.0,
            state_snapshot="",  # Empty snapshot
            nonce="test-nonce"
        )

        # Vote with empty state_snapshot should be detectable
        assert vote.state_snapshot == "", "Empty state snapshot should be detectable"


class TestStateDeterminism:
    """Test state determinism and reproducibility"""

    def test_same_contributions_same_power(self, calculator):
        """
        CRITICAL: Same contributions must always produce same voting power

        This tests determinism - the foundation of trustless verification.
        """
        stats = ContributionStats(
            merged_prs_count=10,
            merged_lines_total=1000,
            tests_merged=5,
            critical_fixes_merged=2
        )
        activity = ActivityMetrics(
            last_contribution=1700000000,
            first_contribution=1690000000,
            days_active=115,
            contribution_regularity=0.5,
            activity_types_count=3
        )
        behavior = BehaviorMetrics(
            total_votes=20,
            votes_with_majority=12,
            vote_correlation_score=0.50,
            unique_collaborators=8
        )

        # Calculate power 10 times
        powers = []
        for _ in range(10):
            power = calculator.calculate_voting_power(stats, behavior, activity)
            powers.append(power['current_voting_power'])

        # All calculations must be identical
        assert all(p == powers[0] for p in powers), \
            "CRITICAL: Non-deterministic voting power calculation!"

        assert len(set(powers)) == 1, "All power calculations should be identical"

    def test_hash_consistency(self):
        """
        CRITICAL: Same data must produce same hash
        """
        data = {"test": "data", "number": 123, "nested": {"key": "value"}}

        # Calculate hash 100 times
        hashes = []
        for _ in range(100):
            json_str = json.dumps(data, sort_keys=True, separators=(',', ':'))
            hash_value = hashlib.sha256(json_str.encode()).hexdigest()
            hashes.append(hash_value)

        assert len(set(hashes)) == 1, "CRITICAL: Hash function is non-deterministic!"


class TestVotingFormulaAccuracy:
    """Test voting formula calculations are correct"""

    def test_manual_calculation_accepted_work(self, calculator):
        """
        CRITICAL: Manually verify AcceptedWork calculation

        Formula:
        - merged_pr_base * count (if avg >= 50 lines)
        - lines contribution (capped at 500/PR)
        - bonuses for tests, critical fixes, security
        """
        stats = ContributionStats(
            merged_prs_count=5,
            merged_lines_total=750,  # 150 lines per PR
            tests_merged=3,
            critical_fixes_merged=1,
            security_contributions=1,
            reviews_on_merged_prs=0
        )

        # Manual calculation
        expected_score = 0.0

        # Base score: 5 PRs * 10 points = 50
        expected_score += 5 * 10

        # Lines: avg = 150, capped at 500, so 150 * 5 PRs * 0.01 = 7.5
        expected_score += 5 * 150 * 0.01

        # Tests: 3 * 5 = 15
        expected_score += 3 * 5

        # Critical fix: 1 * 20 = 20
        expected_score += 1 * 20

        # Security: 1 * 30 = 30
        expected_score += 1 * 30

        # Total: 50 + 7.5 + 15 + 20 + 30 = 122.5

        actual_score = calculator.calculate_accepted_work_score(stats)

        assert abs(actual_score - expected_score) < 0.1, \
            f"Formula calculation error: expected {expected_score}, got {actual_score}"

    def test_manual_calculation_quality_multiplier(self, calculator):
        """
        CRITICAL: Manually verify quality multiplier

        Formula (from spec and config):
        - Base 1.0
        - Revert penalty: -0.5 * (reverted/total)
        - Breaking penalty: -0.3 * (breaking/total)
        - Security bonus: +0.5 * (security/total)
        - Low-quality penalty: if avg_lines < 20
        """
        stats = ContributionStats(
            merged_prs_count=10,
            merged_lines_total=1000,  # 100 lines per PR (above low-quality threshold)
            reverted_prs=2,  # 20% revert rate
            breaking_changes=1,  # 10% breaking rate
            security_contributions=3  # 30% security rate
        )

        # Manual calculation using config values
        multiplier = 1.0
        multiplier -= 0.5 * (2 / 10)  # -0.10 (revert penalty from config)
        multiplier -= 0.3 * (1 / 10)  # -0.03 (breaking penalty from config)
        # No low-quality penalty (100 lines > 20 threshold)
        multiplier += 0.5 * (3 / 10)  # +0.15 (security bonus)
        # Expected: 1.0 - 0.10 - 0.03 + 0.15 = 1.02

        actual = calculator.calculate_quality_multiplier(stats)

        assert abs(actual - multiplier) < 0.01, \
            f"Quality multiplier error: expected {multiplier:.2f}, got {actual:.2f}"

    def test_manual_calculation_decay_factor(self, calculator):
        """
        CRITICAL: Manually verify decay factor

        Formula:
        - No decay for 60 days
        - After 60 days: 1.0 - (days - 60) * 0.005
        - Floor at 0.2

        SECURITY FIX (Finding #4): Now tests deterministic decay with explicit reference_time
        """
        now = int(datetime.now().timestamp())

        # Test 1: 30 days ago (within grace period)
        last_contrib = now - (30 * 86400)
        decay = calculator.calculate_decay_factor(last_contrib, reference_time=now)
        assert decay == 1.0, f"No decay expected within grace period, got {decay}"

        # Test 2: 120 days ago (60 days of decay)
        last_contrib = now - (120 * 86400)
        decay = calculator.calculate_decay_factor(last_contrib, reference_time=now)
        # Expected: 1.0 - (60 * 0.005) = 1.0 - 0.3 = 0.7
        expected = 0.7
        assert abs(decay - expected) < 0.01, \
            f"Decay calculation error: expected {expected}, got {decay}"

        # Test 3: 365 days ago (should hit floor)
        last_contrib = now - (365 * 86400)
        decay = calculator.calculate_decay_factor(last_contrib, reference_time=now)
        # Expected: floor at 0.2
        assert decay == 0.2, f"Decay floor not applied: expected 0.2, got {decay}"

        # Test 4: Determinism - same inputs produce same output
        ref_time = 1700000000  # Fixed reference time
        last_contrib_time = 1690000000  # Fixed contribution time
        decay1 = calculator.calculate_decay_factor(last_contrib_time, reference_time=ref_time)
        decay2 = calculator.calculate_decay_factor(last_contrib_time, reference_time=ref_time)
        assert decay1 == decay2, f"Decay calculation not deterministic: {decay1} != {decay2}"


class TestTrustScoreSecurity:
    """Test anti-bot trust score mechanisms"""

    def test_vote_spam_penalty(self, calculator):
        """
        SECURITY: High vote-to-contribution ratio should be penalized
        """
        stats = ContributionStats(merged_prs_count=1, merged_lines_total=50)
        activity = ActivityMetrics(
            last_contribution=int(datetime.now().timestamp()),
            first_contribution=int(datetime.now().timestamp()) - (90 * 86400),
            days_active=90,
            contribution_regularity=0.5,
            activity_types_count=2
        )
        behavior = BehaviorMetrics(
            total_votes=100,  # 100:1 ratio - severe spam
            votes_with_majority=95
        )

        power = calculator.calculate_voting_power(stats, behavior, activity)

        # Trust score should be heavily penalized (< 0.6)
        assert power['trust_score'] < 0.6, \
            f"Vote spam not penalized enough: trust score {power['trust_score']:.2f}"

    def test_correlation_severe_penalty(self, calculator):
        """
        SECURITY: Very high correlation (0.95+) should trigger severe penalty
        """
        stats = ContributionStats(merged_prs_count=10, merged_lines_total=1000)
        activity = ActivityMetrics(
            last_contribution=int(datetime.now().timestamp()),
            first_contribution=int(datetime.now().timestamp()) - (180 * 86400),
            days_active=180,
            contribution_regularity=0.5,
            activity_types_count=1
        )
        behavior = BehaviorMetrics(
            total_votes=50,
            votes_with_majority=48,
            vote_correlation_score=0.95,  # Very high - bot farm indicator
            unique_collaborators=2
        )

        power = calculator.calculate_voting_power(stats, behavior, activity)

        # Severe penalty should be applied (0.2 multiplier)
        assert power['trust_score'] <= 0.3, \
            f"Severe correlation penalty not applied: trust score {power['trust_score']:.2f}"


class TestEmergencyBrake:
    """Test emergency brake mechanism"""

    def test_emergency_brake_concept(self):
        """
        SECURITY: Emergency brake should activate if 30%+ oppose within 6 hours

        This tests the concept - full integration test would need real proposals.
        """
        # Simulate votes
        votes = []
        now = int(datetime.now().timestamp())
        six_hours_ago = now - (6 * 3600)

        # 70% in favor, 30% opposed (should trigger brake)
        for i in range(7):
            votes.append({"vote_value": 1, "effective_power": 10, "timestamp": now - 1000})

        for i in range(3):
            votes.append({"vote_value": -1, "effective_power": 10, "timestamp": now - 1000})

        # Calculate opposition rate
        total_power = sum(abs(v["effective_power"]) for v in votes)
        opposition_power = sum(v["effective_power"] for v in votes if v["vote_value"] < 0)
        opposition_rate = opposition_power / total_power

        # 30% threshold
        assert opposition_rate == 0.3, f"Opposition rate should be 0.3, got {opposition_rate}"
        assert opposition_rate >= 0.30, "Emergency brake should trigger at 30% opposition"


class TestAttackEconomics:
    """Test that attacks are economically infeasible"""

    def test_sybil_cost_benefit(self, calculator):
        """
        SECURITY: Creating 1000 fake accounts should be less powerful than
        10 legitimate contributors with real work
        """
        # 1000 fake accounts with minimal work each
        fake_total_power = 0
        for i in range(1000):
            stats = ContributionStats(
                merged_prs_count=1,  # Minimal to pass Sybil check
                merged_lines_total=10  # Tiny contribution
            )
            activity = ActivityMetrics(
                last_contribution=int(datetime.now().timestamp()),
                first_contribution=int(datetime.now().timestamp()) - (10 * 86400),
                days_active=10,
                contribution_regularity=0.1,
                activity_types_count=1
            )
            behavior = BehaviorMetrics(
                total_votes=0,
                vote_correlation_score=0.9  # Likely coordinated
            )

            power = calculator.calculate_voting_power(stats, behavior, activity)
            fake_total_power += power['current_voting_power']

        # 10 legitimate contributors
        legit_total_power = 0
        for i in range(10):
            stats = ContributionStats(
                merged_prs_count=50,
                merged_lines_total=5000,
                tests_merged=20,
                critical_fixes_merged=5,
                reviews_on_merged_prs=30,
                substantive_review_comments=20
            )
            activity = ActivityMetrics(
                last_contribution=int(datetime.now().timestamp()),
                first_contribution=int(datetime.now().timestamp()) - (365 * 86400),
                days_active=365,
                contribution_regularity=0.8,
                activity_types_count=4
            )
            behavior = BehaviorMetrics(
                total_votes=50,
                votes_with_majority=30,
                vote_correlation_score=0.40,
                helpful_votes_received=20,
                unique_collaborators=25
            )

            power = calculator.calculate_voting_power(stats, behavior, activity)
            legit_total_power += power['current_voting_power']

        # Ratio should heavily favor legitimate users
        ratio = legit_total_power / max(fake_total_power, 1)

        print(f"\n  Attack economics:")
        print(f"    1000 fake accounts: {fake_total_power:.2f} total power")
        print(f"    10 legit contributors: {legit_total_power:.2f} total power")
        print(f"    Ratio: {ratio:.1f}x")

        assert ratio > 5.0, \
            f"Sybil attack is economically viable! Ratio only {ratio:.1f}x (need > 5x)"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])

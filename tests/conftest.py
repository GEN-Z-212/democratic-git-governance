"""
Global Pytest Configuration and Fixtures

Provides fixtures for all test modules including:
- GPG test keys
- Git repositories
- Calculator instances
- Sample data
- Network mocks
- Time freezing
"""

import pytest
import tempfile
import shutil
import json
import os
import sys
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import secrets

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from governance.reputation.calculator import (
    ReputationCalculator,
    ContributionStats,
    ActivityMetrics,
    BehaviorMetrics
)
from governance.crypto.identity import IdentityManager, ContributorIdentity
from governance.core.models import Contributor, Proposal, Vote


# ============================================================================
# Configuration Fixtures
# ============================================================================

@pytest.fixture(scope="session")
def config():
    """Load test configuration"""
    config_path = Path(__file__).parent.parent / ".governance" / "config.json"
    with open(config_path) as f:
        return json.load(f)


@pytest.fixture(scope="session")
def reputation_config(config):
    """Get reputation configuration with all required keys"""
    base_config = config.get('reputation_config', {})

    # Ensure all required keys exist with defaults
    if "contribution_scores" not in base_config:
        base_config["contribution_scores"] = {
            "merged_pr_base": 10,
            "min_lines_for_pr_base": 50,
            "lines_per_point": 0.01,
            "max_lines_per_pr": 500
        }

    if "quality_metrics" not in base_config:
        base_config["quality_metrics"] = {
            "revert_penalty": 0.8,
            "breaking_change_penalty": 0.6,
            "min_multiplier": 0.3,
            "max_multiplier": 1.5
        }

    if "voting_power_limits" not in base_config:
        base_config["voting_power_limits"] = {
            "maximum_individual_power": 10000.0,
            "minimum_established_power": 0.1
        }

    if "decay_config" not in base_config:
        base_config["decay_config"] = {
            "grace_period_days": 60,
            "decay_rate_per_day": 0.005,
            "minimum_decay_factor": 0.2
        }

    return base_config


# ============================================================================
# Time Fixtures
# ============================================================================

@pytest.fixture
def now_timestamp():
    """Current timestamp"""
    return int(datetime.now(timezone.utc).timestamp())


@pytest.fixture
def freeze_time():
    """Freeze time at a specific moment"""
    from freezegun import freeze_time as fg_freeze_time
    return fg_freeze_time


@pytest.fixture
def past_timestamp():
    """Helper to create past timestamps"""
    def _past(days_ago):
        return int((datetime.now(timezone.utc).timestamp()) - (days_ago * 86400))
    return _past


@pytest.fixture
def future_timestamp():
    """Helper to create future timestamps"""
    def _future(days_ahead):
        return int((datetime.now(timezone.utc).timestamp()) + (days_ahead * 86400))
    return _future


# ============================================================================
# GPG Fixtures
# ============================================================================

@pytest.fixture(scope="session")
def test_gpg_home():
    """Create temporary GPG home for testing"""
    gpg_home = tempfile.mkdtemp(prefix="gpg_test_")
    yield gpg_home
    shutil.rmtree(gpg_home, ignore_errors=True)


@pytest.fixture(scope="session")
def test_gpg_keys(test_gpg_home):
    """Generate multiple test GPG keys with different properties"""
    try:
        import gnupg
    except ImportError:
        pytest.skip("GPG not available")

    gpg = gnupg.GPG(gnupghome=test_gpg_home)
    keys = {}

    # Strong key (4096-bit RSA)
    strong_input = gpg.gen_key_input(
        name_real="Strong Test User",
        name_email="strong@test.com",
        key_type="RSA",
        key_length=4096
    )
    keys['strong'] = str(gpg.gen_key(strong_input))

    # Standard key (2048-bit RSA)
    standard_input = gpg.gen_key_input(
        name_real="Standard Test User",
        name_email="standard@test.com",
        key_type="RSA",
        key_length=2048
    )
    keys['standard'] = str(gpg.gen_key(standard_input))

    # Weak key (1024-bit RSA - for testing rejection)
    weak_input = gpg.gen_key_input(
        name_real="Weak Test User",
        name_email="weak@test.com",
        key_type="RSA",
        key_length=1024
    )
    keys['weak'] = str(gpg.gen_key(weak_input))

    # Expiring key (expires in 30 days)
    expiring_input = gpg.gen_key_input(
        name_real="Expiring Test User",
        name_email="expiring@test.com",
        key_type="RSA",
        key_length=2048,
        expire_date='30d'
    )
    keys['expiring'] = str(gpg.gen_key(expiring_input))

    yield keys


@pytest.fixture
def identity_manager(test_gpg_home):
    """Create IdentityManager instance"""
    try:
        return IdentityManager(gpg_home=test_gpg_home)
    except RuntimeError:
        pytest.skip("GPG not available")


# ============================================================================
# Git Repository Fixtures
# ============================================================================

@pytest.fixture
def temp_git_repo(tmp_path):
    """Create temporary Git repository"""
    import git

    repo_path = tmp_path / "test_repo"
    repo_path.mkdir()

    repo = git.Repo.init(repo_path)

    # Configure user
    repo.config_writer().set_value("user", "name", "Test User").release()
    repo.config_writer().set_value("user", "email", "test@test.com").release()

    # Create initial commit
    readme = repo_path / "README.md"
    readme.write_text("# Test Repository")
    repo.index.add([str(readme)])
    repo.index.commit("Initial commit")

    yield repo_path, repo

    shutil.rmtree(repo_path, ignore_errors=True)


@pytest.fixture
def temp_governance_repo(tmp_path, config):
    """Create temporary governance repository with config"""
    import git

    repo_path = tmp_path / "governance"
    repo_path.mkdir()

    repo = git.Repo.init(repo_path)
    repo.config_writer().set_value("user", "name", "Test User").release()
    repo.config_writer().set_value("user", "email", "test@test.com").release()

    # Create .governance directory with config
    gov_dir = repo_path / ".governance"
    gov_dir.mkdir()

    config_file = gov_dir / "config.json"
    with open(config_file, 'w') as f:
        json.dump(config, f, indent=2)

    # Create required directories
    (repo_path / "contributors").mkdir()
    (repo_path / "proposals").mkdir()
    (repo_path / "votes").mkdir()
    (repo_path / "state").mkdir()

    # Initial commit
    repo.index.add([str(config_file)])
    repo.index.commit("Initial governance setup")

    yield repo_path, repo

    shutil.rmtree(repo_path, ignore_errors=True)


# ============================================================================
# Calculator Fixtures
# ============================================================================

@pytest.fixture
def calculator(config):
    """Create ReputationCalculator instance"""
    return ReputationCalculator(config['reputation_config'])


@pytest.fixture
def custom_calculator():
    """Create calculator with custom config"""
    def _calc(custom_config):
        return ReputationCalculator(custom_config)
    return _calc


# ============================================================================
# Data Model Fixtures
# ============================================================================

@pytest.fixture
def sample_contribution_stats():
    """Factory for creating ContributionStats"""
    def _stats(**kwargs):
        defaults = {
            'merged_prs_count': 10,
            'merged_lines_total': 1000,
            'tests_merged': 3,
            'critical_fixes_merged': 1,
            'security_contributions': 0,
            'reviews_on_merged_prs': 5,
            'substantive_review_comments': 4,
            'bugs_caught_in_review': 1,
            'valid_bug_reports': 2,
            'merged_documentation_commits': 1,
            'reverted_prs': 0,
            'breaking_changes': 0
        }
        defaults.update(kwargs)
        return ContributionStats(**defaults)
    return _stats


@pytest.fixture
def sample_activity_metrics(now_timestamp):
    """Factory for creating ActivityMetrics"""
    def _activity(**kwargs):
        defaults = {
            'last_contribution': now_timestamp,
            'first_contribution': now_timestamp - (90 * 86400),
            'days_active': 90,
            'contribution_regularity': 0.5,
            'activity_types_count': 3
        }
        defaults.update(kwargs)
        return ActivityMetrics(**defaults)
    return _activity


@pytest.fixture
def sample_behavior_metrics():
    """Factory for creating BehaviorMetrics"""
    def _behavior(**kwargs):
        defaults = {
            'total_votes': 10,
            'votes_with_majority': 6,
            'vote_correlation_score': 0.5,
            'helpful_votes_received': 3,
            'unique_collaborators': 8
        }
        defaults.update(kwargs)
        return BehaviorMetrics(**defaults)
    return _behavior


@pytest.fixture
def sample_contributor(sample_contribution_stats, sample_activity_metrics, sample_behavior_metrics):
    """Factory for creating Contributor"""
    def _contributor(**kwargs):
        identity = ContributorIdentity(
            fingerprint="A" * 40,
            public_key="-----BEGIN PGP PUBLIC KEY BLOCK-----\ntest\n-----END PGP PUBLIC KEY BLOCK-----"
        )

        return Contributor(
            identity=identity,
            contributions=kwargs.get('contributions', sample_contribution_stats()),
            activity=kwargs.get('activity', sample_activity_metrics()),
            behavior=kwargs.get('behavior', sample_behavior_metrics()),
            computed_scores=kwargs.get('computed_scores', {}),
            state_hash=kwargs.get('state_hash', ''),
            last_updated=kwargs.get('last_updated', int(datetime.now().timestamp()))
        )
    return _contributor


# ============================================================================
# Extreme Value Fixtures
# ============================================================================

@pytest.fixture
def extreme_numbers():
    """Extreme numerical values for edge case testing"""
    import math
    return {
        'max_int32': 2**31 - 1,
        'min_int32': -(2**31),
        'max_int64': 2**63 - 1,
        'min_int64': -(2**63),
        'max_uint64': 2**64 - 1,
        'infinity': float('inf'),
        'neg_infinity': float('-inf'),
        'nan': float('nan'),
        'negative_zero': -0.0,
        'epsilon': sys.float_info.epsilon,
        'min_float': sys.float_info.min,
        'max_float': sys.float_info.max,
        'smallest_normal': sys.float_info.min,
        'largest_denormal': sys.float_info.min - sys.float_info.epsilon,
    }


@pytest.fixture
def extreme_strings():
    """Extreme string values for edge case testing"""
    return {
        'empty': '',
        'single_char': 'a',
        'very_long': 'a' * 1_000_000,
        'unicode_emoji': '😀🎉🚀💯',
        'unicode_rtl': 'مرحبا العالم',  # Arabic RTL
        'unicode_combining': 'e\u0301',  # é with combining accent
        'unicode_zero_width': 'test\u200bzero\u200bwidth',
        'control_chars': '\x00\x01\x02\x03',
        'null_byte': 'test\x00null',
        'newlines': 'line1\nline2\r\nline3',
        'quotes': 'test"with\'quotes`',
        'backslashes': 'test\\with\\backslashes',
        'sql_injection': "'; DROP TABLE users; --",
        'json_special': '{"test": "value", "null": null}',
        'xml_special': '<test>&lt;&gt;&amp;</test>',
        'path_traversal': '../../../etc/passwd',
        'max_unicode': '\U0010ffff',  # Highest valid Unicode
    }


@pytest.fixture
def extreme_timestamps():
    """Extreme timestamp values for edge case testing"""
    return {
        'epoch': 0,
        'negative': -1,
        'year_1970': 0,
        'year_2000': 946684800,
        'year_2038': 2147483647,  # 32-bit overflow
        'year_2038_plus_1': 2147483648,
        'year_3000': 32503680000,
        'far_future': 99999999999,
        'max_int': 2**63 - 1,
        'now': int(datetime.now().timestamp()),
    }


# ============================================================================
# Collection Fixtures
# ============================================================================

@pytest.fixture
def empty_collections():
    """Empty collection instances"""
    return {
        'list': [],
        'dict': {},
        'set': set(),
        'tuple': (),
        'string': '',
    }


@pytest.fixture
def large_collections():
    """Very large collection instances"""
    return {
        'list_1k': list(range(1000)),
        'list_10k': list(range(10_000)),
        'list_100k': list(range(100_000)),
        'dict_1k': {i: f"value_{i}" for i in range(1000)},
        'nested_deep': {'level': {'level': {'level': {'level': {'level': 'deep'}}}}},
    }


# ============================================================================
# Mock Fixtures
# ============================================================================

@pytest.fixture
def mock_network_failure():
    """Mock network failures"""
    import responses
    @responses.activate
    def _failure():
        responses.add(responses.GET, "http://test.com", status=500)
    return _failure


@pytest.fixture
def mock_disk_full():
    """Mock disk full error"""
    from unittest.mock import patch, Mock
    def _disk_full():
        with patch('builtins.open') as mock_open:
            mock_open.side_effect = OSError(28, "No space left on device")
            yield mock_open
    return _disk_full


# ============================================================================
# Parametrize Helpers
# ============================================================================

@pytest.fixture
def boundary_values():
    """Generate boundary test values"""
    def _boundaries(min_val, max_val, step=1):
        return [
            min_val - step,
            min_val,
            min_val + step,
            (min_val + max_val) // 2,
            max_val - step,
            max_val,
            max_val + step,
        ]
    return _boundaries


@pytest.fixture
def threshold_values():
    """Generate values around a threshold"""
    def _threshold(threshold, epsilon=0.01):
        return [
            threshold - 2 * epsilon,
            threshold - epsilon,
            threshold - epsilon / 2,
            threshold,
            threshold + epsilon / 2,
            threshold + epsilon,
            threshold + 2 * epsilon,
        ]
    return _threshold


# ============================================================================
# Random Data Generators
# ============================================================================

@pytest.fixture
def random_fingerprint():
    """Generate random GPG fingerprint"""
    def _fingerprint():
        return ''.join(secrets.choice('0123456789ABCDEF') for _ in range(40))
    return _fingerprint


@pytest.fixture
def random_hash():
    """Generate random SHA-256 hash"""
    def _hash():
        return hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    return _hash


@pytest.fixture
def random_nonce():
    """Generate random nonce"""
    def _nonce(length=16):
        return secrets.token_hex(length)
    return _nonce


# ============================================================================
# Assertion Helpers
# ============================================================================

@pytest.fixture
def assert_deterministic():
    """Assert function is deterministic (same inputs = same outputs)"""
    def _assert_deterministic(func, *args, iterations=100, **kwargs):
        first_result = func(*args, **kwargs)
        for _ in range(iterations - 1):
            result = func(*args, **kwargs)
            assert result == first_result, f"Non-deterministic: {result} != {first_result}"
        return first_result
    return _assert_deterministic


@pytest.fixture
def assert_monotonic_increasing():
    """Assert function is monotonically increasing"""
    def _assert_monotonic(func, values, **kwargs):
        results = [func(v, **kwargs) for v in values]
        for i in range(len(results) - 1):
            assert results[i] <= results[i + 1], \
                f"Not monotonic: {results[i]} > {results[i + 1]} at index {i}"
    return _assert_monotonic


@pytest.fixture
def assert_within_range():
    """Assert value is within expected range"""
    def _within_range(value, min_val, max_val, inclusive=True):
        if inclusive:
            assert min_val <= value <= max_val, \
                f"Value {value} not in range [{min_val}, {max_val}]"
        else:
            assert min_val < value < max_val, \
                f"Value {value} not in range ({min_val}, {max_val})"
    return _within_range


@pytest.fixture
def assert_float_equal():
    """Assert floats are equal within epsilon"""
    def _float_equal(a, b, epsilon=1e-9):
        assert abs(a - b) < epsilon, f"Floats not equal: {a} != {b} (diff: {abs(a-b)})"
    return _float_equal


# ============================================================================
# Performance Measurement
# ============================================================================

@pytest.fixture
def measure_time():
    """Measure execution time"""
    import time
    def _measure(func, *args, **kwargs):
        start = time.perf_counter()
        result = func(*args, **kwargs)
        duration = time.perf_counter() - start
        return result, duration
    return _measure


@pytest.fixture
def measure_memory():
    """Measure memory usage"""
    import tracemalloc
    def _measure(func, *args, **kwargs):
        tracemalloc.start()
        result = func(*args, **kwargs)
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return result, {'current': current, 'peak': peak}
    return _measure


# ============================================================================
# Pytest Hooks
# ============================================================================

def pytest_configure(config):
    """Configure pytest"""
    # Register custom markers
    config.addinivalue_line("markers", "P0: Critical priority")
    config.addinivalue_line("markers", "P1: High priority")
    config.addinivalue_line("markers", "P2: Medium priority")
    config.addinivalue_line("markers", "P3: Low priority")


def pytest_collection_modifyitems(config, items):
    """Modify test collection"""
    # Add markers based on test path
    for item in items:
        if "security" in str(item.fspath):
            item.add_marker(pytest.mark.security)
        if "integration" in str(item.fspath):
            item.add_marker(pytest.mark.integration)
        if "edge_cases" in str(item.fspath):
            item.add_marker(pytest.mark.edge_case)
        if "concurrency" in str(item.fspath):
            item.add_marker(pytest.mark.concurrency)
        if "chaos" in str(item.fspath):
            item.add_marker(pytest.mark.chaos)

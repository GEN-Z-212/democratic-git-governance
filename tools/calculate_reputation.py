#!/usr/bin/env python3
"""
Standalone Reputation Calculator

Allows anyone to independently calculate a contributor's voting power
without trusting any node.

Usage:
    python calculate_reputation.py <governance-repo> <gpg-fingerprint>
"""

import sys
import json
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from governance.gossip.node import GossipNode


def main():
    if len(sys.argv) < 3:
        print("Usage: python calculate_reputation.py <governance-repo> <gpg-fingerprint>")
        print()
        print("Example:")
        print("  python calculate_reputation.py /path/to/gov ABCD1234...")
        sys.exit(1)

    governance_dir = sys.argv[1]
    fingerprint = sys.argv[2].upper()

    print("=" * 70)
    print("INDEPENDENT REPUTATION CALCULATOR")
    print("=" * 70)
    print()
    print(f"Governance repository: {governance_dir}")
    print(f"Contributor: {fingerprint}")
    print()

    # Create node and sync
    print("Syncing with repository...")
    node = GossipNode(governance_dir)
    node.sync()
    print()

    # Get contributor
    contributor = node.get_contributor(fingerprint)

    if not contributor:
        print(f"ERROR: Contributor {fingerprint} not found")
        print()
        print("Make sure:")
        print("  1. The fingerprint is correct")
        print("  2. The contributor is registered")
        print("  3. You have synced the repository")
        sys.exit(1)

    # Print detailed breakdown
    print("=" * 70)
    print("VOTING POWER BREAKDOWN")
    print("=" * 70)
    print()

    scores = contributor.computed_scores

    print(f"Accepted Work Score: {scores.get('accepted_work_score', 0):.2f}")
    print(f"  ├─ Base score from contributions")
    print(f"  └─ Quality Multiplier: {scores.get('quality_multiplier', 1.0):.2f}")
    print()

    print(f"Trust Score: {scores.get('trust_score', 1.0):.2f}")
    print(f"  ├─ Anti-bot detection score")
    print(f"  └─ Range: 0.1 (bot) to 1.5 (trusted)")
    print()

    print(f"Decay Factor: {scores.get('decay_factor', 1.0):.2f}")
    print(f"  ├─ Activity-based decay")
    print(f"  └─ Last contribution: {contributor.activity.last_contribution}")
    print()

    if contributor.activity.days_active < 30:
        newbie_mult = scores.get('newbie_multiplier', 1.0)
        print(f"Newbie Multiplier: {newbie_mult:.2f}")
        print(f"  ├─ Progressive ramp-up over 30 days")
        print(f"  └─ Days active: {contributor.activity.days_active}")
        print()

    print("=" * 70)
    print(f"CURRENT VOTING POWER: {scores.get('current_voting_power', 0):.2f}")
    print("=" * 70)
    print()

    # Print contribution stats
    print("CONTRIBUTION STATISTICS:")
    print(f"  Merged PRs: {contributor.contributions.merged_prs_count}")
    print(f"  Lines changed: {contributor.contributions.merged_lines_total}")
    print(f"  Reviews: {contributor.contributions.reviews_on_merged_prs}")
    print(f"  Bug reports: {contributor.contributions.valid_bug_reports}")
    print()

    # Print warnings if any
    if scores.get('trust_score', 1.0) < 0.5:
        print("⚠️  WARNING: Low trust score detected")
        print("   This contributor may be exhibiting bot-like behavior")
        print()

    if scores.get('quality_multiplier', 1.0) < 0.5:
        print("⚠️  WARNING: Low quality multiplier")
        print("   This contributor has many reverted or low-quality PRs")
        print()

    # Verification info
    print("VERIFICATION:")
    print(f"  ✓ All values calculated independently from Git history")
    print(f"  ✓ No trusted third parties required")
    print(f"  ✓ State hash: {contributor.state_hash[:16]}...")
    print()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Standalone Vote Tally Verifier

Independently verifies vote tallies for a proposal without trusting any node.

Usage:
    python verify_vote_tally.py <governance-repo> <proposal-id>
"""

import sys
import json
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from governance.gossip.node import GossipNode
from governance.core.models import Vote


def main():
    if len(sys.argv) < 3:
        print("Usage: python verify_vote_tally.py <governance-repo> <proposal-id>")
        print()
        print("Example:")
        print("  python verify_vote_tally.py /path/to/gov proposal-1234567890")
        sys.exit(1)

    governance_dir = sys.argv[1]
    proposal_id = sys.argv[2]

    print("=" * 70)
    print("INDEPENDENT VOTE TALLY VERIFIER")
    print("=" * 70)
    print()

    # Create node and sync
    print("Syncing with repository...")
    node = GossipNode(governance_dir)
    node.sync()
    print()

    # Get proposal
    proposal = node.voting_manager.get_proposal(proposal_id)

    if not proposal:
        print(f"ERROR: Proposal {proposal_id} not found")
        sys.exit(1)

    print(f"Proposal: {proposal.title}")
    print(f"Type: {proposal.proposal_type}")
    print(f"Status: {proposal.status}")
    print()

    # Get all votes
    votes = node.voting_manager.get_votes_for_proposal(proposal_id)

    print(f"Found {len(votes)} votes")
    print()

    # Verify each vote signature
    print("Verifying signatures...")
    valid_votes = []
    invalid_votes = []

    for vote in votes:
        is_valid = node.voting_manager.verify_vote_signature(vote)

        if is_valid:
            valid_votes.append(vote)
        else:
            invalid_votes.append(vote)

    print(f"  ✓ Valid signatures: {len(valid_votes)}")
    if invalid_votes:
        print(f"  ✗ Invalid signatures: {len(invalid_votes)}")
    print()

    # Calculate tallies independently
    votes_for = sum(v.effective_power for v in valid_votes if v.vote_value > 0)
    votes_against = sum(v.effective_power for v in valid_votes if v.vote_value < 0)
    total_power = votes_for + votes_against

    # Print results
    print("=" * 70)
    print("INDEPENDENT TALLY RESULTS")
    print("=" * 70)
    print()

    print(f"Votes FOR:     {votes_for:>10.2f} voting power")
    print(f"Votes AGAINST: {votes_against:>10.2f} voting power")
    print(f"Total Cast:    {total_power:>10.2f} voting power")
    print()

    if total_power > 0:
        approval_rate = votes_for / total_power
        print(f"Approval Rate: {approval_rate:.1%}")
        print(f"Threshold:     {proposal.approval_threshold:.1%}")
        print()

        if approval_rate >= proposal.approval_threshold:
            print("✓ Proposal PASSES approval threshold")
        else:
            print("✗ Proposal FAILS approval threshold")
    else:
        print("⚠️  No votes cast yet")

    print()

    # Compare with proposal's stored tallies
    print("=" * 70)
    print("VERIFICATION AGAINST STORED TALLIES")
    print("=" * 70)
    print()

    print(f"Stored FOR:     {proposal.votes_for:>10.2f}")
    print(f"Calculated FOR: {votes_for:>10.2f}")
    match_for = abs(proposal.votes_for - votes_for) < 0.01
    print(f"  {'✓ MATCH' if match_for else '✗ MISMATCH'}")
    print()

    print(f"Stored AGAINST:     {proposal.votes_against:>10.2f}")
    print(f"Calculated AGAINST: {votes_against:>10.2f}")
    match_against = abs(proposal.votes_against - votes_against) < 0.01
    print(f"  {'✓ MATCH' if match_against else '✗ MISMATCH'}")
    print()

    if match_for and match_against:
        print("✓ ALL TALLIES VERIFIED - Node calculations are correct")
    else:
        print("✗ TALLY MISMATCH DETECTED - Possible node manipulation")

    print()

    # Show breakdown by voter (anonymous)
    if len(valid_votes) <= 20:
        print("VOTE BREAKDOWN:")
        for i, vote in enumerate(valid_votes, 1):
            vote_str = "FOR" if vote.vote_value > 0 else "AGAINST"
            print(f"  {i:2d}. {vote.voter_fingerprint[:16]}... : {vote_str:7s} ({vote.effective_power:.2f})")
    else:
        print(f"(Too many votes to display - {len(valid_votes)} total)")

    print()


if __name__ == "__main__":
    main()

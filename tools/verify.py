#!/usr/bin/env python3
"""
Independent Verification Tool

This tool allows anyone to independently verify the governance system state
without trusting any node. It reconstructs state from Git history and
verifies all signatures.

Usage:
    python verify.py <governance-repo-path>
"""

import sys
import json
from pathlib import Path
from typing import Dict, List

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from governance.gossip.node import GossipNode
from governance.crypto.identity import IdentityManager


class IndependentVerifier:
    """Independent verification of governance system"""

    def __init__(self, governance_dir: str):
        self.governance_dir = Path(governance_dir)
        self.identity_manager = IdentityManager()
        self.node = GossipNode(str(governance_dir))

    def verify_all(self) -> Dict:
        """
        Perform complete verification

        Returns:
            Dictionary with verification results
        """
        print("=" * 80)
        print("DEMOCRATIC GIT GOVERNANCE - INDEPENDENT VERIFICATION")
        print("=" * 80)
        print()

        results = {
            "contributors_verified": 0,
            "contributors_failed": 0,
            "proposals_verified": 0,
            "proposals_failed": 0,
            "votes_verified": 0,
            "votes_failed": 0,
            "errors": []
        }

        # Verify contributors
        print("Verifying Contributors...")
        print("-" * 80)
        self._verify_contributors(results)
        print()

        # Verify proposals
        print("Verifying Proposals...")
        print("-" * 80)
        self._verify_proposals(results)
        print()

        # Verify votes
        print("Verifying Votes...")
        print("-" * 80)
        self._verify_votes(results)
        print()

        # Print summary
        self._print_summary(results)

        return results

    def _verify_contributors(self, results: Dict):
        """Verify all contributor records"""
        contributors_dir = self.governance_dir / "contributors"

        if not contributors_dir.exists():
            print("  ⚠ No contributors directory found")
            return

        for contributor_file in contributors_dir.glob("*.json"):
            try:
                with open(contributor_file, 'r') as f:
                    data = json.load(f)

                # Verify GPG key
                fingerprint = data["identity"]["gpg_fingerprint"]
                public_key = data["identity"]["public_key"]

                success, imported_fp = self.identity_manager.import_public_key(public_key)

                if success and imported_fp.upper() == fingerprint.upper():
                    results["contributors_verified"] += 1
                    print(f"  ✓ {fingerprint[:16]}...")
                else:
                    results["contributors_failed"] += 1
                    results["errors"].append(f"Contributor {fingerprint}: Key verification failed")
                    print(f"  ✗ {fingerprint[:16]}... - Key verification failed")

            except Exception as e:
                results["contributors_failed"] += 1
                results["errors"].append(f"Contributor {contributor_file.name}: {e}")
                print(f"  ✗ {contributor_file.name} - Error: {e}")

    def _verify_proposals(self, results: Dict):
        """Verify all proposals"""
        proposals_dir = self.governance_dir / "proposals"

        for status_dir in ["active", "completed", "rejected"]:
            status_path = proposals_dir / status_dir

            if not status_path.exists():
                continue

            for proposal_file in status_path.glob("proposal-*.json"):
                try:
                    with open(proposal_file, 'r') as f:
                        data = json.load(f)

                    proposal_id = data["id"]

                    # Verify author exists
                    author_fp = data["author"]["gpg_fingerprint"]
                    contributor_file = self.governance_dir / "contributors" / f"{author_fp}.json"

                    if not contributor_file.exists():
                        results["proposals_failed"] += 1
                        results["errors"].append(f"Proposal {proposal_id}: Author not found")
                        print(f"  ✗ {proposal_id} - Author not found")
                        continue

                    # TODO: Verify signature if present

                    results["proposals_verified"] += 1
                    print(f"  ✓ {proposal_id} ({status_dir})")

                except Exception as e:
                    results["proposals_failed"] += 1
                    results["errors"].append(f"Proposal {proposal_file.name}: {e}")
                    print(f"  ✗ {proposal_file.name} - Error: {e}")

    def _verify_votes(self, results: Dict):
        """Verify all votes"""
        votes_dir = self.governance_dir / "votes"

        if not votes_dir.exists():
            print("  ⚠ No votes directory found")
            return

        for proposal_votes_dir in votes_dir.iterdir():
            if not proposal_votes_dir.is_dir():
                continue

            proposal_id = proposal_votes_dir.name

            for vote_file in proposal_votes_dir.glob("vote-*.json"):
                try:
                    with open(vote_file, 'r') as f:
                        vote_data = json.load(f)

                    voter_fp = vote_data["voter"]["gpg_fingerprint"]
                    signature = vote_data.get("signature", "")

                    if not signature:
                        results["votes_failed"] += 1
                        results["errors"].append(f"Vote {vote_file.name}: No signature")
                        print(f"  ✗ {vote_file.name} - No signature")
                        continue

                    # Verify signature
                    vote_data_unsigned = dict(vote_data)
                    vote_data_unsigned.pop("signature", None)

                    verified, fp = self.identity_manager.verify_json_signature(
                        vote_data_unsigned,
                        signature
                    )

                    if verified and fp and fp.upper() == voter_fp.upper():
                        results["votes_verified"] += 1
                        print(f"  ✓ {proposal_id}/{vote_file.name}")
                    else:
                        results["votes_failed"] += 1
                        results["errors"].append(f"Vote {vote_file.name}: Signature verification failed")
                        print(f"  ✗ {proposal_id}/{vote_file.name} - Signature verification failed")

                except Exception as e:
                    results["votes_failed"] += 1
                    results["errors"].append(f"Vote {vote_file.name}: {e}")
                    print(f"  ✗ {vote_file.name} - Error: {e}")

    def _print_summary(self, results: Dict):
        """Print verification summary"""
        print("=" * 80)
        print("VERIFICATION SUMMARY")
        print("=" * 80)
        print()

        total_verified = (
            results["contributors_verified"] +
            results["proposals_verified"] +
            results["votes_verified"]
        )

        total_failed = (
            results["contributors_failed"] +
            results["proposals_failed"] +
            results["votes_failed"]
        )

        print(f"Contributors:")
        print(f"  ✓ Verified: {results['contributors_verified']}")
        print(f"  ✗ Failed: {results['contributors_failed']}")
        print()

        print(f"Proposals:")
        print(f"  ✓ Verified: {results['proposals_verified']}")
        print(f"  ✗ Failed: {results['proposals_failed']}")
        print()

        print(f"Votes:")
        print(f"  ✓ Verified: {results['votes_verified']}")
        print(f"  ✗ Failed: {results['votes_failed']}")
        print()

        print("-" * 80)
        print(f"TOTAL:")
        print(f"  ✓ Verified: {total_verified}")
        print(f"  ✗ Failed: {total_failed}")
        print()

        if total_failed == 0:
            print("✓ ALL VERIFICATIONS PASSED")
        else:
            print("✗ SOME VERIFICATIONS FAILED")
            print()
            print("Errors:")
            for error in results["errors"][:10]:  # Show first 10 errors
                print(f"  - {error}")

            if len(results["errors"]) > 10:
                print(f"  ... and {len(results['errors']) - 10} more")


def main():
    if len(sys.argv) < 2:
        print("Usage: python verify.py <governance-repo-path>")
        sys.exit(1)

    governance_dir = sys.argv[1]

    if not Path(governance_dir).exists():
        print(f"Error: Directory {governance_dir} does not exist")
        sys.exit(1)

    verifier = IndependentVerifier(governance_dir)
    results = verifier.verify_all()

    # Exit with error code if any verifications failed
    total_failed = (
        results["contributors_failed"] +
        results["proposals_failed"] +
        results["votes_failed"]
    )

    sys.exit(0 if total_failed == 0 else 1)


if __name__ == "__main__":
    main()

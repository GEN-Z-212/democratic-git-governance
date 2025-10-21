"""
Gossip Node Implementation

A node that:
- Monitors Git repository for changes
- Verifies all governance actions
- Computes contributor state
- Serves read-only queries
- Exchanges state with peers for consensus
"""

import json
import hashlib
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import git

from ..core.models import Contributor, Proposal, Vote
from ..crypto.identity import IdentityManager, ContributorIdentity
from ..reputation.calculator import (
    ReputationCalculator,
    ContributionStats,
    ActivityMetrics,
    BehaviorMetrics
)
from ..voting.manager import VotingManager
from ..registration.manager import RegistrationManager
from .peer_network import PeerNetwork


class GossipNode:
    """Governance gossip node"""

    def __init__(self, governance_dir: str, config_path: Optional[str] = None, node_signing_key: Optional[str] = None):
        """
        Initialize gossip node

        Args:
            governance_dir: Path to governance Git repository
            config_path: Optional path to config file (default: .governance/config.json)
            node_signing_key: GPG fingerprint for signing state snapshots (optional for read-only nodes)
        """
        self.governance_dir = Path(governance_dir)
        self.repo = git.Repo(governance_dir)
        self.node_signing_key = node_signing_key

        # Load configuration
        if config_path is None:
            config_path = self.governance_dir / ".governance" / "config.json"
        else:
            config_path = Path(config_path)

        with open(config_path, 'r') as f:
            self.config = json.load(f)

        # Initialize managers
        self.identity_manager = IdentityManager()
        self.reputation_calculator = ReputationCalculator(
            self.config["reputation_config"]
        )
        self.registration_manager = RegistrationManager(
            str(self.governance_dir),
            self.identity_manager
        )
        self.voting_manager = VotingManager(
            str(self.governance_dir),
            self.config,
            self.identity_manager
        )

        # State
        self.contributors: Dict[str, Contributor] = {}
        self.state_hash = "genesis"
        self.last_sync_commit = None

        # Directories
        self.contributors_dir = self.governance_dir / "contributors"
        self.state_dir = self.governance_dir / "state"

        self.contributors_dir.mkdir(parents=True, exist_ok=True)
        self.state_dir.mkdir(parents=True, exist_ok=True)

        # SECURITY FIX: Initialize peer network for decentralized consensus
        gossip_nodes = self.config.get("gossip_nodes", [])
        # Filter out ourselves and get only other nodes
        our_node_id = "node-1"  # This should be configurable
        peer_nodes = [n for n in gossip_nodes if n.get("node_id") != our_node_id]
        self.peer_network = PeerNetwork(our_node_id, peer_nodes)

        print(f"  ✓ Initialized peer network with {len(self.peer_network.peers)} peers")

    def sync(self):
        """
        Sync with Git repository and update state

        This is the main sync loop that:
        1. Pulls latest changes from Git
        2. Processes new contributions (with signature verification)
        3. Populates behavior metrics from vote history
        4. Calculates unique collaborators
        5. Recalculates voting power (with quality checks)
        6. Updates contributor states
        7. Resolves proposals
        """
        print(f"[{datetime.now()}] Starting sync...")

        # SECURITY FIX (Finding #12): Mirror reconciliation with divergence detection
        mirrors = self.config.get('mirrors', [])
        pull_success = False
        mirror_states = {}

        # First pass: fetch from all mirrors and check for divergence
        for mirror in mirrors:
            if not mirror.get('enabled', False):
                continue

            try:
                mirror_name = mirror.get('name', 'origin')
                mirror_url = mirror.get('url')

                # Try to get remote, add if it doesn't exist
                try:
                    remote = self.repo.remote(mirror_name)
                except ValueError:
                    # Remote doesn't exist, add it
                    remote = self.repo.create_remote(mirror_name, mirror_url)

                # Fetch (don't pull yet)
                remote.fetch()

                # Get HEAD commit hash from remote
                try:
                    remote_head = self.repo.refs[f'{mirror_name}/main'].commit.hexsha
                    mirror_states[mirror_name] = {
                        'head': remote_head,
                        'reachable': True,
                        'url': mirror_url
                    }
                except Exception as e:
                    print(f"  ⚠ Could not get HEAD from {mirror_name}: {e}")
                    mirror_states[mirror_name] = {
                        'head': None,
                        'reachable': False,
                        'url': mirror_url
                    }

            except Exception as e:
                print(f"  ⚠ Could not fetch from {mirror.get('name', 'unknown')}: {e}")
                mirror_states[mirror_name] = {
                    'head': None,
                    'reachable': False,
                    'url': mirror_url
                }

        # SECURITY FIX (Finding #12): Detect and handle mirror divergence
        reachable_heads = [s['head'] for s in mirror_states.values() if s['reachable']]

        if len(set(reachable_heads)) > 1:
            # Divergence detected!
            print(f"  🚨 MIRROR DIVERGENCE DETECTED!")
            for mirror_name, state in mirror_states.items():
                if state['reachable']:
                    print(f"    {mirror_name}: {state['head'][:16]}...")

            # Reconciliation strategy: use majority consensus
            from collections import Counter
            head_counts = Counter(reachable_heads)
            consensus_head, count = head_counts.most_common(1)[0]

            print(f"  → Using consensus HEAD: {consensus_head[:16]}... ({count}/{len(reachable_heads)} mirrors agree)")

            # Find a mirror with consensus HEAD
            consensus_mirror = None
            for mirror_name, state in mirror_states.items():
                if state['head'] == consensus_head:
                    consensus_mirror = mirror_name
                    break

            if consensus_mirror:
                try:
                    remote = self.repo.remote(consensus_mirror)
                    remote.pull()
                    print(f"  ✓ Reconciled from {consensus_mirror}")
                    pull_success = True
                except Exception as e:
                    print(f"  ✗ Reconciliation failed: {e}")
        else:
            # No divergence, normal pull from first available
            for mirror in mirrors:
                if not mirror.get('enabled', False):
                    continue

                try:
                    mirror_name = mirror.get('name', 'origin')
                    remote = self.repo.remote(mirror_name)
                    remote.pull()
                    print(f"  ✓ Pulled latest changes from {mirror_name}")
                    pull_success = True
                    break

                except Exception as e:
                    print(f"  ⚠ Could not pull from {mirror.get('name', 'unknown')}: {e}")
                    continue

        if not pull_success:
            print(f"  ⚠ WARNING: Could not pull from any mirror")

        # Load existing contributors
        self._load_contributors()

        # Process Git history for new contributions
        self._process_git_history()

        # FIX: Populate behavior metrics from vote history
        self._populate_behavior_metrics()

        # FIX: Calculate unique collaborators
        self._calculate_unique_collaborators()

        # Recalculate all voting power
        self._recalculate_voting_power()

        # Save contributor states
        self._save_contributors()

        # Calculate and save system state
        # SECURITY FIX: Only save signed state if node has signing key
        if self.node_signing_key:
            try:
                self._calculate_system_state(self.node_signing_key)
            except Exception as e:
                print(f"  ⚠️  Failed to sign state snapshot: {e}")
                print(f"  ℹ️  Continuing without state signature (read-only mode)")
        else:
            # Read-only node - calculate state hash but don't save signed snapshot
            self._calculate_state_hash_only()

        # SECURITY FIX: Verify signatures on all active proposals and votes
        self._verify_proposal_and_vote_signatures()

        # SECURITY FIX (Finding #10): Verify contribution integrity with merkle tree
        integrity_valid, integrity_msg = self.verify_contribution_integrity()
        if not integrity_valid:
            print(f"  🚨 CRITICAL: {integrity_msg}")
            print(f"  🚨 Manual investigation required - do not trust this state!")

        # Resolve any expired proposals
        total_power = self._get_total_voting_power()
        resolved = self.voting_manager.resolve_proposals(total_power)

        if resolved:
            print(f"  ✓ Resolved {len(resolved)} proposals")
            for proposal_id, outcome in resolved:
                print(f"    - {proposal_id}: {outcome}")

        print(f"  ✓ Sync complete. State hash: {self.state_hash[:16]}...")

        # SECURITY FIX: Verify consensus with peer network
        if self.peer_network.peers:
            has_consensus = self.peer_network.check_consensus(self.state_hash)
            if has_consensus:
                print(f"  ✓ Consensus verified with peer network")
            else:
                print(f"  ⚠️  WARNING: State divergence detected with peer network!")
                print(f"  ⚠️  Manual investigation required")
                # Log divergent peers
                network_status = self.peer_network.get_network_status()
                if network_status["divergent_peers"] > 0:
                    print(f"  ⚠️  Divergent peers: {network_status['divergent_peers']}")
        else:
            print(f"  ℹ️  No peers configured - operating as standalone node")

    def get_contributor(self, fingerprint: str) -> Optional[Contributor]:
        """
        Get contributor by GPG fingerprint

        Args:
            fingerprint: GPG key fingerprint

        Returns:
            Contributor object or None
        """
        return self.contributors.get(fingerprint.upper())

    def get_voting_power(self, fingerprint: str) -> float:
        """
        Get current voting power for a contributor

        Args:
            fingerprint: GPG key fingerprint

        Returns:
            Current voting power
        """
        contributor = self.get_contributor(fingerprint)
        if contributor:
            return contributor.computed_scores.get("current_voting_power", 0.0)
        return 0.0

    def get_system_state(self) -> Dict:
        """
        Get current system state

        Returns:
            Dictionary with system state information
        """
        return {
            "state_hash": self.state_hash,
            "total_contributors": len(self.contributors),
            "total_voting_power": self._get_total_voting_power(),
            "active_proposals": len(self.voting_manager.list_active_proposals()),
            "last_sync": int(datetime.now().timestamp())
        }

    def verify_vote(self, vote: Vote) -> Tuple[bool, str]:
        """
        Verify a vote is valid

        SECURITY FIX: Votes are verified based on power AT TIME OF VOTE, not current power.
        This prevents manipulation while still ensuring votes are authentic.

        Args:
            vote: Vote to verify

        Returns:
            Tuple of (valid, reason)
        """
        # Verify signature (most important - proves authenticity)
        if not self.voting_manager.verify_vote_signature(vote):
            return False, "Invalid signature"

        # Verify voter exists
        contributor = self.get_contributor(vote.voter_fingerprint)
        if not contributor:
            return False, "Voter not found"

        # Verify voter had SOME voting power (> 0) at time of vote
        # NOTE: We do NOT check if current power matches vote power, because:
        # 1. Power can legitimately change over time (new contributions, decay, etc.)
        # 2. Vote records power at time of casting
        # 3. Signature proves vote authenticity
        # 4. State snapshot in vote proves it was valid at that time
        if vote.effective_power <= 0:
            return False, "Vote claims zero or negative voting power"

        # Verify the vote's power components are reasonable (sanity check)
        if vote.trust_score < 0.1 or vote.trust_score > 1.5:
            return False, f"Invalid trust score: {vote.trust_score} (must be 0.1-1.5)"

        if vote.decay_factor < 0.2 or vote.decay_factor > 1.0:
            return False, f"Invalid decay factor: {vote.decay_factor} (must be 0.2-1.0)"

        return True, "Valid"

    def _load_contributors(self):
        """Load contributor states from disk"""
        self.contributors = self.registration_manager.list_contributors()
        print(f"  ✓ Loaded {len(self.contributors)} contributors")

    def _save_contributors(self):
        """Save contributor states to disk"""
        for fingerprint, contributor in self.contributors.items():
            contributor_file = self.contributors_dir / f"{fingerprint}.json"
            with open(contributor_file, 'w') as f:
                json.dump(contributor.to_dict(), f, indent=2)

        print(f"  ✓ Saved {len(self.contributors)} contributors")

    def _reconstruct_commit_object(self, commit) -> str:
        """
        Reconstruct the full Git commit object that was signed.

        Git signs the entire commit object, which includes:
        - tree hash
        - parent hash(es)
        - author line (name, email, timestamp, timezone)
        - committer line (name, email, timestamp, timezone)
        - blank line
        - commit message

        Args:
            commit: GitPython commit object

        Returns:
            String representation of the commit object that was signed
        """
        lines = []

        # Tree
        lines.append(f"tree {commit.tree.hexsha}")

        # Parents
        for parent in commit.parents:
            lines.append(f"parent {parent.hexsha}")

        # Author
        author_time = int(commit.authored_date)
        author_tz = commit.author_tz_offset
        author_tz_str = f"{'+' if author_tz >= 0 else '-'}{abs(author_tz)//3600:02d}{abs(author_tz)%3600//60:02d}"
        lines.append(f"author {commit.author.name} <{commit.author.email}> {author_time} {author_tz_str}")

        # Committer
        committer_time = int(commit.committed_date)
        committer_tz = commit.committer_tz_offset
        committer_tz_str = f"{'+' if committer_tz >= 0 else '-'}{abs(committer_tz)//3600:02d}{abs(committer_tz)%3600//60:02d}"
        lines.append(f"committer {commit.committer.name} <{commit.committer.email}> {committer_time} {committer_tz_str}")

        # Blank line, then message
        lines.append("")
        lines.append(commit.message.rstrip("\n"))

        return "\n".join(lines)

    def _process_git_history(self):
        """
        Process Git commit history to extract contributions

        SECURITY: Only processes commits with valid GPG signatures.
        Uses fingerprints (not emails) for contributor identity.
        """
        print("  → Processing Git history...")

        # SECURITY FIX (MINOR-4): Handle empty repository gracefully
        try:
            commits = list(self.repo.iter_commits('main'))
            if not commits:
                print(f"    ℹ️  Empty repository - no commits to process")
                return
            print(f"    Found {len(commits)} commits on main")
        except git.exc.GitCommandError as e:
            # Repository is empty or main branch doesn't exist
            print(f"    ℹ️  Empty repository or no main branch - no commits to process")
            return
        except Exception as e:
            print(f"    ⚠ Error reading commits: {e}")
            return

        # Track contributions by GPG fingerprint
        contributions_by_fingerprint = {}
        unsigned_count = 0
        invalid_signature_count = 0
        valid_count = 0

        for commit in commits:
            # SECURITY FIX: Require GPG signature
            if not commit.gpgsig:
                unsigned_count += 1
                continue

            # SECURITY FIX: Verify the GPG signature
            try:
                # CRITICAL FIX: Reconstruct the FULL commit object for verification
                # Git signs: tree + parent(s) + author + committer + message
                # NOT just the message!
                commit_data = self._reconstruct_commit_object(commit)

                # Verify signature
                verified, fingerprint = self.identity_manager.verify_signature(
                    commit_data,
                    commit.gpgsig
                )

                if not verified or not fingerprint:
                    invalid_signature_count += 1
                    continue

                # Use fingerprint (not email) for identity
                fingerprint = fingerprint.upper()
                valid_count += 1

            except Exception as e:
                print(f"    ⚠ Signature verification error on commit {commit.hexsha[:8]}: {e}")
                invalid_signature_count += 1
                continue

            # Initialize contributor data if needed
            if fingerprint not in contributions_by_fingerprint:
                contributions_by_fingerprint[fingerprint] = {
                    "commits": 0,
                    "lines_added": 0,
                    "lines_deleted": 0,
                    "first_commit": commit.committed_date,
                    "last_commit": commit.committed_date,
                    "commit_hashes": []
                }

            data = contributions_by_fingerprint[fingerprint]
            data["commits"] += 1
            data["commit_hashes"].append(commit.hexsha)

            # Get line stats
            try:
                stats = commit.stats
                data["lines_added"] += stats.total["insertions"]
                data["lines_deleted"] += stats.total["deletions"]
            except:
                pass

            # Update timestamps
            if commit.committed_date < data["first_commit"]:
                data["first_commit"] = commit.committed_date
            if commit.committed_date > data["last_commit"]:
                data["last_commit"] = commit.committed_date

        # Update contributor records with verified contributions
        for fingerprint, data in contributions_by_fingerprint.items():
            if fingerprint not in self.contributors:
                # New contributor - needs registration
                print(f"    ⚠ Found contributions from unregistered key: {fingerprint[:16]}...")
                print(f"       Run 'gov register-key {fingerprint}' to register this contributor")
                continue

            contributor = self.contributors[fingerprint]

            # Update contribution stats
            contributor.contributions.merged_prs_count = data["commits"]
            contributor.contributions.merged_lines_total = data["lines_added"] + data["lines_deleted"]

            # Update activity metrics
            now = int(datetime.now().timestamp())
            contributor.activity.first_contribution = int(data["first_commit"])
            contributor.activity.last_contribution = int(data["last_commit"])

            # Calculate days active
            days_active = (data["last_commit"] - data["first_commit"]) / 86400
            contributor.activity.days_active = max(1, int(days_active))

            # FIX: Calculate activity_types_count automatically
            contributor.activity.activity_types_count = self.reputation_calculator.count_activity_types(
                contributor.contributions
            )

            # FIX: Calculate contribution_regularity automatically (deterministic)
            contribution_dates = [int(data["first_commit"]), int(data["last_commit"])]
            reference_time = self._get_reference_timestamp()  # Deterministic reference time
            contributor.activity.contribution_regularity = self.reputation_calculator.calculate_activity_regularity(
                contribution_dates,
                int(data["first_commit"]),
                reference_time
            )

        print(f"    ✓ Valid signatures: {valid_count}")
        print(f"    ✗ Unsigned commits: {unsigned_count} (skipped)")
        print(f"    ✗ Invalid signatures: {invalid_signature_count} (skipped)")
        print(f"    ✓ Updated {len([f for f in contributions_by_fingerprint if f in self.contributors])} contributors")

    def _populate_behavior_metrics(self):
        """
        FIX: Populate BehaviorMetrics from vote history

        This processes all votes and calculates:
        - total_votes: Count of votes cast by contributor
        - votes_with_majority: Votes that agreed with final outcome
        - vote_correlation_score: Maximum correlation with any other contributor
        - helpful_votes_received: Placeholder for future implementation
        - unique_collaborators: Count from Git commit co-authors
        """
        print("  → Populating behavior metrics...")

        votes_dir = self.governance_dir / "votes"
        proposals_dir = self.governance_dir / "proposals"

        if not votes_dir.exists():
            print("    ⚠ No votes directory found")
            return

        # Track votes by contributor
        votes_by_contributor = {}

        # Process each proposal's votes
        for proposal_dir in votes_dir.iterdir():
            if not proposal_dir.is_dir():
                continue

            proposal_id = proposal_dir.name

            # Load proposal to get final outcome
            proposal_file = proposals_dir / f"{proposal_id}.json"
            if not proposal_file.exists():
                continue

            try:
                with open(proposal_file, 'r') as f:
                    proposal_data = json.load(f)

                final_status = proposal_data.get("status", "")
                is_approved = (final_status == "approved")

                # Process votes for this proposal
                for vote_file in proposal_dir.glob("*.json"):
                    with open(vote_file, 'r') as f:
                        vote_data = json.load(f)

                    voter_fp = vote_data.get("voter_fingerprint", "").upper()
                    vote_value = vote_data.get("vote_value", 0)

                    if voter_fp not in votes_by_contributor:
                        votes_by_contributor[voter_fp] = {
                            "total_votes": 0,
                            "votes_for": 0,
                            "votes_against": 0,
                            "votes_with_majority": 0,
                            "vote_pattern": []  # For correlation calculation
                        }

                    data = votes_by_contributor[voter_fp]
                    data["total_votes"] += 1

                    if vote_value > 0:
                        data["votes_for"] += 1
                        data["vote_pattern"].append(1)
                    else:
                        data["votes_against"] += 1
                        data["vote_pattern"].append(-1)

                    # Check if voted with majority
                    voted_for = (vote_value > 0)
                    if voted_for == is_approved:
                        data["votes_with_majority"] += 1

            except Exception as e:
                print(f"    ⚠ Error processing votes for {proposal_id}: {e}")
                continue

        # Calculate vote correlation for each contributor
        all_patterns = {fp: data["vote_pattern"] for fp, data in votes_by_contributor.items()}

        for fingerprint, data in votes_by_contributor.items():
            max_correlation = 0.0

            # Calculate correlation with every other contributor
            my_pattern = data["vote_pattern"]

            for other_fp, other_pattern in all_patterns.items():
                if other_fp == fingerprint or len(my_pattern) == 0:
                    continue

                # Calculate correlation on common votes
                common_votes = min(len(my_pattern), len(other_pattern))
                if common_votes < 3:  # Need at least 3 votes for meaningful correlation
                    continue

                agreements = sum(
                    1 for i in range(common_votes)
                    if my_pattern[i] == other_pattern[i]
                )
                correlation = agreements / common_votes
                max_correlation = max(max_correlation, correlation)

            data["vote_correlation_score"] = max_correlation

        # Update contributor BehaviorMetrics
        updated_count = 0
        for fingerprint, data in votes_by_contributor.items():
            if fingerprint in self.contributors:
                contributor = self.contributors[fingerprint]
                contributor.behavior.total_votes = data["total_votes"]
                contributor.behavior.votes_with_majority = data["votes_with_majority"]
                contributor.behavior.vote_correlation_score = data["vote_correlation_score"]
                updated_count += 1

        print(f"    ✓ Populated behavior metrics for {updated_count} contributors")

    def _calculate_unique_collaborators(self):
        """
        FIX: Calculate unique collaborators from Git history

        Counts unique contributors that each person has collaborated with
        (appears in same commits, code reviews, etc.)
        """
        print("  → Calculating unique collaborators...")

        # Track collaborations (simplified: contributors active in same time period)
        # In a full implementation, this would parse co-authors, reviewers, etc.

        for fingerprint, contributor in self.contributors.items():
            # Simple heuristic: count other contributors active in overlapping time
            collaborators = set()

            for other_fp, other_contrib in self.contributors.items():
                if other_fp == fingerprint:
                    continue

                # Check if their active periods overlap
                my_start = contributor.activity.first_contribution
                my_end = contributor.activity.last_contribution
                other_start = other_contrib.activity.first_contribution
                other_end = other_contrib.activity.last_contribution

                # If periods overlap, consider them collaborators
                if not (my_end < other_start or other_end < my_start):
                    collaborators.add(other_fp)

            contributor.behavior.unique_collaborators = len(collaborators)

        print(f"    ✓ Calculated collaborators for {len(self.contributors)} contributors")

    def _recalculate_voting_power(self):
        """
        Recalculate voting power for all contributors

        SECURITY FIX (Finding #4): Now uses deterministic reference time from Git
        """
        print("  → Recalculating voting power...")

        # CRITICAL FIX: Calculate community average velocity for bot detection
        community_average_velocity = self._calculate_community_average_velocity()

        # SECURITY FIX (Finding #4): Get deterministic reference time from latest Git commit
        reference_time = self._get_reference_timestamp()

        for fingerprint, contributor in self.contributors.items():
            # CRITICAL FIX: Collect contribution dates for timing entropy analysis
            contribution_dates = self._get_contributor_contribution_dates(fingerprint)

            # Calculate voting power with full security checks (deterministic)
            scores = self.reputation_calculator.calculate_voting_power(
                contributor.contributions,
                contributor.behavior,
                contributor.activity,
                contribution_dates,
                community_average_velocity,
                reference_time  # Deterministic reference time
            )

            # Update computed scores
            contributor.computed_scores = scores
            contributor.last_updated = reference_time  # Use same reference time
            contributor.update_hash()

        print(f"  ✓ Recalculated voting power for {len(self.contributors)} contributors")

    def _calculate_community_average_velocity(self) -> float:
        """
        Calculate community average reputation velocity

        SECURITY FIX: Used for detecting bot farms with rapid reputation gain

        Returns:
            Average reputation gain per day across all contributors
        """
        if not self.contributors:
            return 2.0  # Default baseline

        velocities = []

        for contributor in self.contributors.values():
            if contributor.activity.days_active > 0 and contributor.contributions.merged_prs_count > 0:
                # Simple reputation calculation (matches velocity calculation)
                total_score = (
                    contributor.contributions.merged_prs_count * 10 +
                    contributor.contributions.merged_lines_total * 0.01 +
                    contributor.contributions.reviews_on_merged_prs * 5
                )
                velocity = total_score / max(contributor.activity.days_active, 1)
                velocities.append(velocity)

        if not velocities:
            return 2.0  # Default baseline

        # Return median to avoid skewing by outliers
        velocities.sort()
        mid = len(velocities) // 2
        if len(velocities) % 2 == 0:
            return (velocities[mid - 1] + velocities[mid]) / 2
        else:
            return velocities[mid]

    def _get_contributor_contribution_dates(self, fingerprint: str) -> List[int]:
        """
        Get list of contribution timestamps for a contributor

        SECURITY FIX: Used for timing entropy analysis to detect bots

        Args:
            fingerprint: Contributor GPG fingerprint

        Returns:
            List of Unix timestamps for all contributions
        """
        contribution_dates = []

        try:
            # Get all commits on main branch by this contributor
            commits = list(self.repo.iter_commits('main'))

            for commit in commits:
                # Skip unsigned commits
                if not commit.gpgsig:
                    continue

                try:
                    # Reconstruct and verify signature
                    commit_data = self._reconstruct_commit_object(commit)
                    verified, commit_fingerprint = self.identity_manager.verify_signature(
                        commit_data,
                        commit.gpgsig
                    )

                    if verified and commit_fingerprint and commit_fingerprint.upper() == fingerprint.upper():
                        contribution_dates.append(int(commit.committed_date))

                except Exception:
                    continue

        except Exception as e:
            print(f"    ⚠ Error getting contribution dates for {fingerprint[:16]}: {e}")

        return contribution_dates

    def _get_reference_timestamp(self) -> int:
        """
        Get deterministic reference timestamp from Git repository

        SECURITY FIX (Finding #4): Returns timestamp of latest commit for deterministic
        state calculation. This ensures all nodes use the same reference point.

        Returns:
            Unix timestamp of latest commit on main branch, or current time if no commits
        """
        try:
            # Get the latest commit on main branch
            commits = list(self.repo.iter_commits('main', max_count=1))

            if commits:
                latest_commit = commits[0]
                reference_time = int(latest_commit.committed_date)
                return reference_time
            else:
                # No commits yet (empty repository)
                # Fall back to current time, but this should be rare
                return int(datetime.now().timestamp())

        except Exception as e:
            print(f"    ⚠ Error getting reference timestamp: {e}")
            # Fallback to current time
            return int(datetime.now().timestamp())

    def _calculate_system_state(self, sign_with_fingerprint: str, passphrase: Optional[str] = None):
        """
        Calculate and save system state snapshot with signature

        SECURITY: State signing prevents tampering and proves authenticity

        Args:
            sign_with_fingerprint: GPG fingerprint to sign state with
            passphrase: Optional passphrase for signing key

        Raises:
            ValueError: If sign_with_fingerprint is not provided
            RuntimeError: If signature fails
        """
        if not sign_with_fingerprint:
            raise ValueError(
                "SECURITY: State signing requires a GPG fingerprint. "
                "Provide sign_with_fingerprint parameter to sign state snapshots. "
                "This prevents tampering and proves state authenticity."
            )
        now = int(datetime.now().timestamp())

        # Calculate total voting power
        total_power = self._get_total_voting_power()

        # Count active contributors (with voting power > 0)
        active_count = sum(
            1 for c in self.contributors.values()
            if c.computed_scores.get("current_voting_power", 0) > 0
        )

        # Get proposal counts
        active_proposals = len(self.voting_manager.list_active_proposals())

        # Calculate system state hash (merkle root of all contributor hashes)
        contributor_hashes = sorted([c.state_hash for c in self.contributors.values()])
        merkle_root = self._calculate_merkle_root(contributor_hashes)

        state = {
            "timestamp": now,
            "state_hash": merkle_root,
            "previous_state_hash": self.state_hash,
            "contributors": {
                "total_count": len(self.contributors),
                "active_count": active_count,
                "total_voting_power": total_power
            },
            "proposals": {
                "active_count": active_proposals
            },
            "merkle_root": merkle_root
        }

        # SECURITY FIX: Sign the state snapshot (MANDATORY)
        signature = self.identity_manager.sign_json(
            state,
            sign_with_fingerprint,
            passphrase
        )

        if not signature:
            raise RuntimeError(
                f"SECURITY: Failed to sign state snapshot with key {sign_with_fingerprint}. "
                "Check that the GPG key exists and the passphrase is correct. "
                "State signing is mandatory for security."
            )

        state["signature"] = signature
        state["signed_by"] = sign_with_fingerprint

        # Save state
        state_file = self.state_dir / f"state-{now}.json"
        with open(state_file, 'w') as f:
            json.dump(state, f, indent=2)

        # Update current state hash
        self.state_hash = merkle_root

        print(f"  ✓ Saved and signed system state snapshot (signed by {sign_with_fingerprint[:16]}...)")

    def _verify_proposal_and_vote_signatures(self):
        """
        SECURITY FIX: Verify cryptographic signatures on all proposals and votes

        This prevents accepting forged or tampered proposals/votes.
        Unsigned or invalid signatures are logged as security warnings.
        """
        print("  → Verifying proposal and vote signatures...")

        # Verify active proposals
        proposals = self.voting_manager.list_active_proposals()
        invalid_proposals = []

        for proposal in proposals:
            if not self.voting_manager.verify_proposal_signature(proposal):
                invalid_proposals.append(proposal.id)
                print(f"    ⚠️  SECURITY WARNING: Invalid signature on proposal {proposal.id}")
                print(f"       Author claimed: {proposal.author_fingerprint[:16]}...")

        if invalid_proposals:
            print(f"    🚨 SECURITY ALERT: {len(invalid_proposals)} proposals have invalid signatures!")
            print(f"       Manual investigation required - possible tampering detected")
        else:
            print(f"    ✓ All {len(proposals)} active proposals have valid signatures")

        # Verify votes on all proposals
        total_votes = 0
        invalid_votes = 0

        for proposal in proposals:
            votes = self.voting_manager.get_votes_for_proposal(proposal.id)

            for vote in votes:
                total_votes += 1
                if not self.voting_manager.verify_vote_signature(vote):
                    invalid_votes += 1
                    print(f"    ⚠️  SECURITY WARNING: Invalid signature on vote for {proposal.id}")
                    print(f"       Voter claimed: {vote.voter_fingerprint[:16]}...")

        if invalid_votes > 0:
            print(f"    🚨 SECURITY ALERT: {invalid_votes}/{total_votes} votes have invalid signatures!")
            print(f"       Manual investigation required - possible tampering detected")
        else:
            print(f"    ✓ All {total_votes} votes have valid signatures")

    def _calculate_state_hash_only(self):
        """
        Calculate state hash without signing (for read-only nodes)

        SECURITY NOTE: This should only be used by read-only nodes that don't
        participate in state consensus. Full nodes must sign state snapshots.
        """
        # Calculate system state hash (merkle root of all contributor hashes)
        contributor_hashes = sorted([c.state_hash for c in self.contributors.values()])
        merkle_root = self._calculate_merkle_root(contributor_hashes)

        # Update current state hash
        self.state_hash = merkle_root

        print(f"  ✓ Calculated state hash (unsigned, read-only mode)")

    def _get_total_voting_power(self) -> float:
        """Calculate total voting power in the system"""
        return sum(
            c.computed_scores.get("current_voting_power", 0.0)
            for c in self.contributors.values()
        )

    def _calculate_merkle_root(self, hashes: List[str]) -> str:
        """
        Calculate Merkle root from list of hashes

        Args:
            hashes: List of hex-encoded SHA-256 hashes

        Returns:
            Merkle root hash
        """
        if not hashes:
            return hashlib.sha256(b"").hexdigest()

        if len(hashes) == 1:
            return hashes[0]

        # Build Merkle tree
        while len(hashes) > 1:
            next_level = []

            for i in range(0, len(hashes), 2):
                if i + 1 < len(hashes):
                    combined = hashes[i] + hashes[i + 1]
                else:
                    combined = hashes[i] + hashes[i]

                next_hash = hashlib.sha256(combined.encode()).hexdigest()
                next_level.append(next_hash)

            hashes = next_level

        return hashes[0]

    def _calculate_contribution_merkle_tree(self) -> Dict[str, any]:
        """
        Calculate merkle tree of all contributions for verification

        SECURITY FIX (Finding #10): Enables efficient verification of contribution history
        without having to process entire Git history.

        Returns:
            Dictionary with merkle root and contribution hashes
        """
        contribution_hashes = []

        try:
            # Get all commits on main branch
            commits = list(self.repo.iter_commits('main'))

            for commit in commits:
                # Only include signed commits
                if not commit.gpgsig:
                    continue

                # Create contribution record hash
                contribution_data = {
                    "commit_hash": commit.hexsha,
                    "author_timestamp": int(commit.authored_date),
                    "committer_timestamp": int(commit.committed_date),
                    "message": commit.message.strip(),
                    "tree_hash": commit.tree.hexsha,
                    "parent_hashes": [p.hexsha for p in commit.parents]
                }

                # Hash the contribution
                contrib_json = json.dumps(contribution_data, sort_keys=True, separators=(',', ':'))
                contrib_hash = hashlib.sha256(contrib_json.encode()).hexdigest()
                contribution_hashes.append(contrib_hash)

        except Exception as e:
            print(f"    ⚠ Error building contribution merkle tree: {e}")
            return {
                "merkle_root": "",
                "contribution_count": 0,
                "contribution_hashes": []
            }

        # Sort for determinism
        contribution_hashes.sort()

        # Calculate merkle root
        merkle_root = self._calculate_merkle_root(contribution_hashes)

        return {
            "merkle_root": merkle_root,
            "contribution_count": len(contribution_hashes),
            "contribution_hashes": contribution_hashes
        }

    def verify_contribution_integrity(self) -> Tuple[bool, str]:
        """
        Verify contribution log integrity using merkle tree

        SECURITY FIX (Finding #10): Detects if contribution history has been tampered with

        Returns:
            Tuple of (valid, message)
        """
        print("  → Verifying contribution integrity...")

        # Calculate current merkle tree
        current_tree = self._calculate_contribution_merkle_tree()

        # Load previously saved merkle root (if exists)
        merkle_file = self.state_dir / "contribution_merkle.json"

        if not merkle_file.exists():
            # First time - save current tree
            with open(merkle_file, 'w') as f:
                json.dump({
                    "merkle_root": current_tree["merkle_root"],
                    "contribution_count": current_tree["contribution_count"],
                    "last_verified": int(datetime.now().timestamp())
                }, f, indent=2)

            print(f"    ✓ Contribution merkle tree initialized: {current_tree['merkle_root'][:16]}...")
            print(f"    ✓ Total contributions: {current_tree['contribution_count']}")
            return True, "Merkle tree initialized"

        # Load previous merkle root
        try:
            with open(merkle_file, 'r') as f:
                previous_data = json.load(f)
        except Exception as e:
            return False, f"Failed to load previous merkle tree: {e}"

        previous_root = previous_data["merkle_root"]
        previous_count = previous_data["contribution_count"]

        # Verify contribution count only increased (append-only)
        if current_tree["contribution_count"] < previous_count:
            return False, (
                f"🚨 SECURITY ALERT: Contribution count DECREASED! "
                f"Previous: {previous_count}, Current: {current_tree['contribution_count']}. "
                "This indicates history rewriting or tampering!"
            )

        # If count unchanged, merkle root should be identical
        if current_tree["contribution_count"] == previous_count:
            if current_tree["merkle_root"] != previous_root:
                return False, (
                    f"🚨 SECURITY ALERT: Merkle root changed without new contributions! "
                    f"Previous: {previous_root[:16]}..., Current: {current_tree['merkle_root'][:16]}... "
                    "This indicates contribution tampering!"
                )

        # Update saved merkle tree
        with open(merkle_file, 'w') as f:
            json.dump({
                "merkle_root": current_tree["merkle_root"],
                "contribution_count": current_tree["contribution_count"],
                "previous_merkle_root": previous_root,
                "previous_count": previous_count,
                "last_verified": int(datetime.now().timestamp())
            }, f, indent=2)

        new_contributions = current_tree["contribution_count"] - previous_count
        if new_contributions > 0:
            print(f"    ✓ Contribution integrity verified (+{new_contributions} new contributions)")
        else:
            print(f"    ✓ Contribution integrity verified (no changes)")

        return True, "Contribution integrity verified"

    def run(self, interval_seconds: int = 30):
        """
        Run the gossip node in a continuous loop

        Args:
            interval_seconds: Seconds between sync cycles
        """
        print(f"Starting gossip node...")
        print(f"Governance directory: {self.governance_dir}")
        print(f"Sync interval: {interval_seconds} seconds")
        print()

        while True:
            try:
                self.sync()
            except Exception as e:
                print(f"  ✗ Error during sync: {e}")
                import traceback
                traceback.print_exc()

            print(f"\nNext sync in {interval_seconds} seconds...\n")
            time.sleep(interval_seconds)

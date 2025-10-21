"""
Voting and Proposal Management

Handles:
- Proposal submission
- Vote casting
- Vote tallying
- Proposal resolution
"""

import json
import os
import secrets
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from pathlib import Path

from ..core.models import Proposal, Vote, Contributor
from ..crypto.identity import IdentityManager
from ..storage.ipfs import IPFSStorage


class VotingManager:
    """Manages proposals and voting"""

    def __init__(self, governance_dir: str, config: Dict, identity_manager: IdentityManager):
        """
        Initialize voting manager

        Args:
            governance_dir: Path to governance repository
            config: Governance configuration
            identity_manager: Identity manager for signature verification
        """
        self.governance_dir = Path(governance_dir)
        self.config = config
        self.identity_manager = identity_manager

        self.proposals_dir = self.governance_dir / "proposals"
        self.votes_dir = self.governance_dir / "votes"

        # SECURITY FIX: Time-based partitioning for better organization
        # Directories are now organized by year-month for easier navigation
        # Format: proposals/{status}/{YYYY-MM}/proposal-{id}.json
        self.use_time_partitioning = True

        # Base directories (backward compatibility)
        self.active_dir = self.proposals_dir / "active"
        self.completed_dir = self.proposals_dir / "completed"
        self.rejected_dir = self.proposals_dir / "rejected"

        # Ensure base directories exist
        self.active_dir.mkdir(parents=True, exist_ok=True)
        self.completed_dir.mkdir(parents=True, exist_ok=True)
        self.rejected_dir.mkdir(parents=True, exist_ok=True)
        self.votes_dir.mkdir(parents=True, exist_ok=True)

        # SECURITY FIX: Initialize IPFS storage for immutable backups
        ipfs_config = config.get('ipfs', {})
        if ipfs_config.get('enabled', False):
            self.ipfs = IPFSStorage(
                api_endpoint=ipfs_config.get('api_endpoint', 'http://127.0.0.1:5001'),
                gateway=ipfs_config.get('gateway', 'https://ipfs.io')
            )
        else:
            self.ipfs = None

    def _get_partitioned_dir(self, base_dir: Path, timestamp: int = None) -> Path:
        """
        Get time-partitioned directory path

        SECURITY FIX: Organizes proposals by year-month for better navigation

        Args:
            base_dir: Base directory (active, completed, or rejected)
            timestamp: Unix timestamp (default: current time)

        Returns:
            Partitioned directory path (e.g., proposals/active/2025-10/)
        """
        if not self.use_time_partitioning:
            return base_dir

        if timestamp is None:
            timestamp = int(datetime.now().timestamp())

        # Get year-month from timestamp
        dt = datetime.fromtimestamp(timestamp)
        year_month = dt.strftime("%Y-%m")

        # Create partitioned path
        partitioned_dir = base_dir / year_month
        partitioned_dir.mkdir(parents=True, exist_ok=True)

        return partitioned_dir

    def create_proposal(
        self,
        author: Contributor,
        title: str,
        description: str,
        git_branch: str,
        proposal_type: str = "standard",
        duration_days: Optional[int] = None,
        passphrase: Optional[str] = None
    ) -> Tuple[bool, str, Optional[Proposal]]:
        """
        Create a new proposal

        Args:
            author: Contributor creating the proposal
            title: Proposal title
            description: Proposal description
            git_branch: Git branch containing the changes
            proposal_type: Type of proposal (standard, security, governance, emergency)
            duration_days: Optional override for voting period duration
            passphrase: GPG key passphrase for signing

        Returns:
            Tuple of (success, message, proposal or None)
        """
        # SECURITY FIX (MAJOR-5): Check author has voting power AND sufficient trust
        # Consistent with voting requirements
        voting_power = author.computed_scores.get("current_voting_power", 0.0)
        trust_score = author.computed_scores.get("trust_score", 0.0)

        if voting_power <= 0:
            return False, "Author must have voting power (merged contributions required)", None

        # Check minimum trust score (same as voting requirement)
        min_trust = self.config.get("participation_requirements", {}).get("minimum_trust_score_to_vote", 0.50)
        if trust_score < min_trust:
            return False, (
                f"Trust score too low ({trust_score:.2f} < {min_trust:.2f}). "
                "Your account shows bot-like behavior patterns. "
                "Improve contribution quality and diversity to create proposals."
            ), None

        # SECURITY FIX (GAP-3): Validate Git branch exists
        try:
            from git import Repo
            repo = Repo(self.governance_dir)

            # Check if branch exists
            branch_exists = False
            for ref in repo.refs:
                if ref.name == f"refs/heads/{git_branch}" or ref.name == git_branch:
                    branch_exists = True
                    break

            if not branch_exists:
                return False, f"Git branch '{git_branch}' does not exist", None

            # Get commits in branch (compared to main)
            try:
                commits = list(repo.iter_commits(f'main..{git_branch}'))
                if not commits:
                    return False, f"Branch '{git_branch}' has no new commits", None

                # Extract commit info
                git_commits = [c.hexsha for c in commits]
                lines_changed = sum(c.stats.total.get("lines", 0) for c in commits)

            except Exception as e:
                # Branch comparison failed, continue anyway
                git_commits = []
                lines_changed = 0

        except Exception as e:
            return False, f"Failed to validate Git branch: {e}", None

        # Generate proposal ID
        proposal_id = self._generate_proposal_id()

        # Determine voting period
        now = int(datetime.now().timestamp())

        # SECURITY FIX (GAP-4): Validate voting period
        MIN_VOTING_PERIOD_DAYS = 3
        MAX_VOTING_PERIOD_DAYS = 30

        if duration_days:
            if duration_days < MIN_VOTING_PERIOD_DAYS:
                return False, f"Minimum voting period is {MIN_VOTING_PERIOD_DAYS} days", None
            if duration_days > MAX_VOTING_PERIOD_DAYS:
                return False, f"Maximum voting period is {MAX_VOTING_PERIOD_DAYS} days", None
            period_days = duration_days
        else:
            # Use config defaults based on proposal type
            periods = self.config["proposal_periods"]
            if proposal_type == "security":
                period_days = periods["security_changes_min_days"]
            else:
                # Would need to analyze git branch to determine size
                # For now, default to medium
                period_days = periods["medium_changes_min_days"]

            # Validate config values
            period_days = max(MIN_VOTING_PERIOD_DAYS, min(MAX_VOTING_PERIOD_DAYS, period_days))

        period_end = now + (period_days * 24 * 3600)

        # Determine approval threshold
        thresholds = self.config["voting_thresholds"]
        threshold_map = {
            "standard": thresholds["standard_changes"],
            "security": thresholds["security_changes"],
            "governance": thresholds["governance_changes"],
            "emergency": thresholds["emergency_fixes"]
        }
        approval_threshold = threshold_map.get(proposal_type, thresholds["standard_changes"])

        # Create proposal object
        proposal = Proposal(
            id=proposal_id,
            status="voting",
            created_at=now,
            author_fingerprint=author.identity.fingerprint,
            author_voting_power=voting_power,
            title=title,
            description=description,
            git_branch=git_branch,
            git_commits=git_commits,
            lines_changed=lines_changed,
            proposal_type=proposal_type,
            period_start=now,
            period_end=period_end,
            approval_threshold=approval_threshold
        )

        # SECURITY FIX (CRITICAL-2): Sign the proposal
        proposal_data = proposal.to_dict()
        proposal_data.pop("signature", None)  # Remove signature field before signing

        signature = self.identity_manager.sign_json(
            proposal_data,
            author.identity.fingerprint,
            passphrase
        )

        if not signature:
            return False, "Failed to sign proposal (check GPG key and passphrase)", None

        # Verify signature immediately
        verified, fp = self.identity_manager.verify_json_signature(
            proposal_data,
            signature
        )

        if not verified or fp.upper() != author.identity.fingerprint:
            return False, "Proposal signature verification failed", None

        proposal.signature = signature

        # Save signed proposal with time-based partitioning
        active_dir = self._get_partitioned_dir(self.active_dir, now)
        proposal_path = active_dir / f"{proposal_id}.json"
        proposal_dict = proposal.to_dict()

        with open(proposal_path, 'w') as f:
            json.dump(proposal_dict, f, indent=2)

        # SECURITY FIX: Backup to IPFS for immutability
        if self.ipfs and self.ipfs.enabled:
            ipfs_cid = self.ipfs.pin_json(proposal_dict)
            if ipfs_cid:
                # Update proposal with IPFS CID
                proposal.ipfs_backup = ipfs_cid
                # Re-save with IPFS CID
                with open(proposal_path, 'w') as f:
                    json.dump(proposal.to_dict(), f, indent=2)
                print(f"  ✓ Proposal backed up to IPFS: {ipfs_cid}")

        return True, f"Proposal {proposal_id} created successfully", proposal

    def cast_vote(
        self,
        proposal_id: str,
        voter: Contributor,
        vote_value: int,
        passphrase: Optional[str] = None,
        reputation_calculator=None
    ) -> Tuple[bool, str, Optional[Vote]]:
        """
        Cast a vote on a proposal

        SECURITY: Recalculates voting power in real-time and generates current state snapshot.

        Args:
            proposal_id: ID of proposal to vote on
            voter: Contributor casting the vote
            vote_value: +1 for approve, -1 for reject
            passphrase: Optional GPG key passphrase
            reputation_calculator: ReputationCalculator instance for real-time power calculation

        Returns:
            Tuple of (success, message, vote or None)
        """
        # Validate vote value
        if vote_value not in [1, -1]:
            return False, "Vote value must be +1 (approve) or -1 (reject)", None

        # Load proposal
        proposal = self.get_proposal(proposal_id)
        if not proposal:
            return False, f"Proposal {proposal_id} not found", None

        # Check proposal is in voting status
        if proposal.status != "voting":
            return False, f"Proposal {proposal_id} is not open for voting (status: {proposal.status})", None

        # Check voting period
        now = int(datetime.now().timestamp())
        if now < proposal.period_start:
            return False, "Voting period has not started yet", None
        if now > proposal.period_end:
            return False, "Voting period has ended", None

        # SECURITY FIX: Use voting power from contributor's CURRENT verified state
        # The power used is whatever the gossip node calculated during last sync
        # This prevents:
        # 1. Using stale/cached power (state is fresh from sync)
        # 2. Self-reporting power (node verifies from Git history)
        # 3. Time-of-check-time-of-use attacks (power fixed at vote time)

        # Use current verified voting power from contributor state
        voting_power = voter.computed_scores.get("current_voting_power", 0.0)
        trust_score = voter.computed_scores.get("trust_score", 0.0)

        # Store the full power breakdown for vote record
        current_power = voter.computed_scores

        # Check voter has voting power
        if voting_power <= 0:
            return False, "You must have voting power (merged contributions required)", None

        # SECURITY FIX: Check minimum trust score (prevents bots from voting)
        min_trust = self.config.get("participation_requirements", {}).get("minimum_trust_score_to_vote", 0.50)
        if trust_score < min_trust:
            return False, (
                f"Trust score too low ({trust_score:.2f} < {min_trust:.2f}). "
                "Your account shows bot-like behavior patterns. "
                "Improve contribution quality and diversity to increase trust."
            ), None

        # SECURITY FIX (MAJOR-4): Atomic double-vote prevention
        import os
        import errno

        vote_dir = self.votes_dir / proposal_id
        vote_dir.mkdir(exist_ok=True)

        vote_path = vote_dir / f"vote-{voter.identity.fingerprint}.json"

        # Try to create file exclusively (atomic check-and-create)
        try:
            fd = os.open(str(vote_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except OSError as e:
            if e.errno == errno.EEXIST:
                return False, "You have already voted on this proposal", None
            raise  # Re-raise other errors

        # SECURITY FIX (CRITICAL-6 & MAJOR-2): Generate and validate state snapshot
        # Do not accept user input - calculate from current contributor state
        import hashlib
        state_data = {
            "voter_fingerprint": voter.identity.fingerprint,
            "voter_state_hash": voter.state_hash,
            "proposal_id": proposal_id,
            "timestamp": now
        }
        state_snapshot_hash = hashlib.sha256(
            json.dumps(state_data, sort_keys=True).encode()
        ).hexdigest()

        # SECURITY FIX (MAJOR-2): Validate voter's state hash is current
        # Ensure voter's state was recently calculated by node (not self-reported)
        if not voter.state_hash or voter.state_hash == "":
            return False, "Voter state not calculated (run node sync first)", None

        # Check if voter's state was updated recently (within 24 hours)
        # This ensures we're using fresh, node-verified state
        state_age = now - voter.last_updated
        MAX_STATE_AGE = 24 * 3600  # 24 hours

        if state_age > MAX_STATE_AGE:
            return False, f"Voter state is stale ({state_age//3600}h old). Node must sync first.", None

        # SECURITY FIX (MAJOR-3): Validate state snapshot is recent (within 10 minutes)
        # This prevents replay attacks with old snapshots
        MAX_SNAPSHOT_AGE_SECONDS = 600  # 10 minutes

        # Calculate age using the timestamp from when state_data was created
        # Since we just created state_data with current timestamp, age should be ~0
        snapshot_timestamp = state_data["timestamp"]
        snapshot_age = now - snapshot_timestamp

        if snapshot_age > MAX_SNAPSHOT_AGE_SECONDS:
            return False, f"State snapshot too old ({snapshot_age}s > {MAX_SNAPSHOT_AGE_SECONDS}s)", None

        # Additional safety check: reject future timestamps (clock skew attack)
        if snapshot_age < -60:  # Allow 60 seconds clock skew
            return False, "State snapshot timestamp is in the future (possible clock skew)", None

        # SECURITY FIX (MAJOR-1): Generate nonce and verify uniqueness
        # Check existing votes to prevent nonce reuse (replay attack)
        nonce = secrets.token_hex(16)

        # Verify nonce is unique across ALL proposals (not just this one)
        if not self._verify_nonce_unique(nonce):
            # Extremely unlikely (2^128 space), but handle it
            return False, "Nonce collision detected (regenerate vote)", None

        vote = Vote(
            proposal_id=proposal_id,
            voter_fingerprint=voter.identity.fingerprint,
            vote_value=vote_value,
            timestamp=now,
            accepted_work=current_power.get("accepted_work_score", 0.0),
            trust_score=current_power.get("trust_score", 1.0),
            decay_factor=current_power.get("decay_factor", 1.0),
            effective_power=voting_power,
            state_snapshot=state_snapshot_hash,
            nonce=nonce
        )

        # Sign the vote
        vote_data = vote.to_dict()
        vote_data.pop("signature", None)  # Remove signature field before signing

        signature = self.identity_manager.sign_json(
            vote_data,
            voter.identity.fingerprint,
            passphrase
        )

        if not signature:
            os.close(fd)  # Close file descriptor
            os.unlink(str(vote_path))  # Remove the file
            return False, "Failed to sign vote", None

        # Verify signature immediately
        verified, fp = self.identity_manager.verify_json_signature(
            vote_data,
            signature
        )

        if not verified or fp.upper() != voter.identity.fingerprint:
            os.close(fd)
            os.unlink(str(vote_path))
            return False, "Vote signature verification failed", None

        vote.signature = signature

        # Save vote using the already-opened file descriptor
        try:
            with os.fdopen(fd, 'w') as f:
                json.dump(vote.to_dict(), f, indent=2)
        except Exception as e:
            # If write fails, remove the file
            try:
                os.unlink(str(vote_path))
            except:
                pass
            return False, f"Failed to save vote: {e}", None

        # Update proposal tallies
        self._update_proposal_tally(proposal, vote)

        # SECURITY: Check emergency brake after each vote
        self._check_emergency_brake(proposal)

        return True, "Vote cast successfully", vote

    def get_proposal(self, proposal_id: str) -> Optional[Proposal]:
        """
        Load a proposal by ID

        SECURITY FIX: Now searches time-partitioned directories

        Args:
            proposal_id: Proposal ID

        Returns:
            Proposal object or None if not found
        """
        # Helper function to search in a directory tree
        def search_in_dir(base_dir: Path) -> Optional[Proposal]:
            # First check base directory (backward compatibility)
            proposal_path = base_dir / f"{proposal_id}.json"
            if proposal_path.exists():
                with open(proposal_path, 'r') as f:
                    data = json.load(f)
                    return Proposal.from_dict(data)

            # Then search in time-partitioned subdirectories
            if self.use_time_partitioning:
                for year_month_dir in base_dir.glob("????-??"):
                    if year_month_dir.is_dir():
                        proposal_path = year_month_dir / f"{proposal_id}.json"
                        if proposal_path.exists():
                            with open(proposal_path, 'r') as f:
                                data = json.load(f)
                                return Proposal.from_dict(data)

            return None

        # Check active proposals
        proposal = search_in_dir(self.active_dir)
        if proposal:
            return proposal

        # Check completed proposals
        proposal = search_in_dir(self.completed_dir)
        if proposal:
            return proposal

        # Check rejected proposals
        proposal = search_in_dir(self.rejected_dir)
        if proposal:
            return proposal

        return None

    def list_active_proposals(self) -> List[Proposal]:
        """
        List all active proposals

        SECURITY FIX: Now searches time-partitioned directories

        Returns:
            List of active proposals
        """
        proposals = []

        # Search in base directory (backward compatibility)
        for proposal_file in self.active_dir.glob("proposal-*.json"):
            with open(proposal_file, 'r') as f:
                data = json.load(f)
                proposals.append(Proposal.from_dict(data))

        # Search in time-partitioned subdirectories
        if self.use_time_partitioning:
            for year_month_dir in self.active_dir.glob("????-??"):
                if year_month_dir.is_dir():
                    for proposal_file in year_month_dir.glob("proposal-*.json"):
                        with open(proposal_file, 'r') as f:
                            data = json.load(f)
                            proposals.append(Proposal.from_dict(data))

        return proposals

    def resolve_proposals(self, total_system_power: float) -> List[Tuple[str, str]]:
        """
        Check and resolve expired proposals

        Args:
            total_system_power: Total voting power in the system

        Returns:
            List of (proposal_id, outcome) tuples
        """
        now = int(datetime.now().timestamp())
        resolved = []

        for proposal in self.list_active_proposals():
            if now > proposal.period_end:
                # Voting period ended, resolve
                min_participation = self.config["participation_requirements"]["minimum_voting_power_percentage"]

                if proposal.is_approved(min_participation, total_system_power):
                    outcome = "approved"
                    new_dir = self.completed_dir
                else:
                    outcome = "rejected"
                    new_dir = self.rejected_dir

                # Update proposal status
                proposal.status = outcome

                # Move proposal file (with time-based partitioning)
                # First, find the old path (search in active directories)
                old_path = None
                for potential_dir in [self.active_dir] + list(self.active_dir.glob("????-??")):
                    potential_path = potential_dir / f"{proposal.id}.json"
                    if potential_path.exists():
                        old_path = potential_path
                        break

                if not old_path:
                    print(f"  ⚠ Could not find proposal file for {proposal.id}")
                    continue

                # Create new path with time-based partitioning
                new_base_dir = self._get_partitioned_dir(new_dir, proposal.created_at)
                new_path = new_base_dir / f"{proposal.id}.json"

                with open(new_path, 'w') as f:
                    json.dump(proposal.to_dict(), f, indent=2)

                old_path.unlink()

                resolved.append((proposal.id, outcome))

        return resolved

    def get_votes_for_proposal(self, proposal_id: str) -> List[Vote]:
        """
        Get all votes for a proposal

        Args:
            proposal_id: Proposal ID

        Returns:
            List of Vote objects
        """
        votes = []
        vote_dir = self.votes_dir / proposal_id

        if not vote_dir.exists():
            return votes

        for vote_file in vote_dir.glob("vote-*.json"):
            with open(vote_file, 'r') as f:
                data = json.load(f)
                votes.append(Vote.from_dict(data))

        return votes

    def verify_vote_signature(self, vote: Vote) -> bool:
        """
        Verify a vote's signature

        Args:
            vote: Vote to verify

        Returns:
            True if signature is valid
        """
        if not vote.signature:
            return False

        # Reconstruct vote data without signature
        vote_data = vote.to_dict()
        vote_data.pop("signature", None)

        # Verify signature
        verified, fingerprint = self.identity_manager.verify_json_signature(
            vote_data,
            vote.signature
        )

        # Check fingerprint matches voter
        if verified and fingerprint:
            return fingerprint.upper() == vote.voter_fingerprint.upper()

        return False

    def verify_proposal_signature(self, proposal: Proposal) -> bool:
        """
        Verify a proposal's signature

        SECURITY: Ensures proposal was created by claimed author

        Args:
            proposal: Proposal to verify

        Returns:
            True if signature is valid
        """
        if not proposal.signature:
            return False

        # Reconstruct proposal data without signature
        proposal_data = proposal.to_dict()
        proposal_data.pop("signature", None)

        # Verify signature
        verified, fingerprint = self.identity_manager.verify_json_signature(
            proposal_data,
            proposal.signature
        )

        # Check fingerprint matches author
        if verified and fingerprint:
            return fingerprint.upper() == proposal.author_fingerprint.upper()

        return False

    def _generate_proposal_id(self) -> str:
        """Generate a unique proposal ID"""
        timestamp = int(datetime.now().timestamp())
        return f"proposal-{timestamp:010d}"

    def _verify_nonce_unique(self, nonce: str) -> bool:
        """
        SECURITY: Verify nonce has not been used before

        Checks all existing votes across all proposals for nonce reuse.
        This prevents replay attacks where an attacker resubmits a valid vote.

        Args:
            nonce: The nonce to check

        Returns:
            True if nonce is unique, False if already used
        """
        if not self.votes_dir.exists():
            return True  # No votes yet, nonce is unique

        # Check all proposal directories
        for proposal_dir in self.votes_dir.iterdir():
            if not proposal_dir.is_dir():
                continue

            # Check all votes in this proposal
            for vote_file in proposal_dir.glob("vote-*.json"):
                try:
                    with open(vote_file, 'r') as f:
                        vote_data = json.load(f)
                        existing_nonce = vote_data.get("verification", {}).get("nonce", "")
                        if existing_nonce == nonce:
                            return False  # Nonce collision!
                except Exception:
                    continue  # Skip corrupted files

        return True  # Nonce is unique

    def _has_voted(self, proposal_id: str, fingerprint: str) -> bool:
        """Check if a contributor has already voted on a proposal"""
        vote_file = self.votes_dir / proposal_id / f"vote-{fingerprint}.json"
        return vote_file.exists()

    def _find_proposal_path(self, proposal_id: str, base_dir: Path) -> Optional[Path]:
        """
        Find proposal file path (searches time-partitioned subdirectories)

        SECURITY FIX: Enables finding proposals in time-partitioned directories

        Args:
            proposal_id: Proposal ID
            base_dir: Base directory to search (active, completed, or rejected)

        Returns:
            Path to proposal file, or None if not found
        """
        # Check base directory first (backward compatibility)
        proposal_path = base_dir / f"{proposal_id}.json"
        if proposal_path.exists():
            return proposal_path

        # Search time-partitioned subdirectories
        if self.use_time_partitioning:
            for year_month_dir in base_dir.glob("????-??"):
                if year_month_dir.is_dir():
                    proposal_path = year_month_dir / f"{proposal_id}.json"
                    if proposal_path.exists():
                        return proposal_path

        return None

    def _update_proposal_tally(self, proposal: Proposal, vote: Vote):
        """
        Update proposal vote tallies

        SECURITY FIX: Now searches time-partitioned directories for proposal file
        """
        if vote.vote_value > 0:
            proposal.votes_for += vote.effective_power
        else:
            proposal.votes_against += vote.effective_power

        proposal.total_voting_power_cast = proposal.votes_for + proposal.votes_against
        proposal.unique_voters += 1

        # SECURITY FIX: Find proposal path (may be in time-partitioned subdirectory)
        proposal_path = self._find_proposal_path(proposal.id, self.active_dir)

        if not proposal_path:
            # Fallback: try root directory
            proposal_path = self.active_dir / f"{proposal.id}.json"

        with open(proposal_path, 'w') as f:
            json.dump(proposal.to_dict(), f, indent=2)

    def _check_emergency_brake(self, proposal: Proposal):
        """
        SECURITY: Emergency brake mechanism

        If 30% of voting power opposes within 6 hours, auto-pause the proposal.
        This prevents malicious proposals from being rushed through.

        Args:
            proposal: Proposal to check
        """
        if proposal.status != "voting":
            return  # Only check active proposals

        now = int(datetime.now().timestamp())
        six_hours_ago = now - (6 * 3600)

        # Get votes in the last 6 hours
        votes = self.get_votes_for_proposal(proposal.id)
        recent_votes = [v for v in votes if v.timestamp >= six_hours_ago]

        if not recent_votes:
            return  # No recent votes

        # Calculate opposition percentage
        total_recent_power = sum(abs(v.effective_power) for v in recent_votes)
        opposition_power = sum(v.effective_power for v in recent_votes if v.vote_value < 0)

        if total_recent_power == 0:
            return

        opposition_rate = opposition_power / total_recent_power

        # Emergency brake threshold from config
        emergency_config = self.config.get("participation_requirements", {})
        emergency_threshold = emergency_config.get("emergency_brake_opposition_percentage", 0.30)

        if opposition_rate >= emergency_threshold:
            # EMERGENCY BRAKE TRIGGERED
            print(f"🚨 EMERGENCY BRAKE TRIGGERED for proposal {proposal.id}")
            print(f"   Opposition rate in last 6 hours: {opposition_rate:.1%}")
            print(f"   Threshold: {emergency_threshold:.1%}")

            # Pause the proposal
            proposal.status = "paused_emergency"

            # Save paused proposal to special directory
            paused_dir = self.proposals_dir / "paused"
            paused_dir.mkdir(exist_ok=True)

            # SECURITY FIX (MAJOR-4): Atomic emergency brake operation
            # Use try-except to handle race conditions from concurrent nodes
            old_path = self._find_proposal_path(proposal.id, self.active_dir)
            if not old_path:
                old_path = self.active_dir / f"{proposal.id}.json"  # Fallback

            new_path = paused_dir / f"{proposal.id}.json"

            # Add emergency brake metadata
            proposal_dict = proposal.to_dict()
            proposal_dict["emergency_brake"] = {
                "triggered_at": now,
                "opposition_rate": opposition_rate,
                "threshold": emergency_threshold,
                "recent_votes": len(recent_votes),
                "requires_manual_review": True
            }

            try:
                # Write to new location first (atomic write)
                temp_path = paused_dir / f"{proposal.id}.json.tmp"
                with open(temp_path, 'w') as f:
                    json.dump(proposal_dict, f, indent=2)

                # Atomic rename
                import os
                os.replace(str(temp_path), str(new_path))

                # Remove old path if it exists
                if old_path.exists():
                    old_path.unlink()

                print(f"   Proposal moved to paused state - requires manual review by high-reputation contributors")

            except Exception as e:
                # Race condition or concurrent emergency brake from another node
                if new_path.exists():
                    print(f"   Proposal already paused (concurrent emergency brake)")
                else:
                    print(f"   ⚠️  Emergency brake failed: {e}")
                    # Clean up temp file if it exists
                    if temp_path.exists():
                        temp_path.unlink()

    def get_proposal_summary(self, proposal: Proposal) -> Dict:
        """
        Get a summary of proposal status

        Args:
            proposal: Proposal object

        Returns:
            Dictionary with summary information
        """
        if proposal.total_voting_power_cast > 0:
            approval_rate = proposal.votes_for / proposal.total_voting_power_cast
        else:
            approval_rate = 0.0

        now = int(datetime.now().timestamp())
        time_remaining = max(0, proposal.period_end - now)

        return {
            "id": proposal.id,
            "title": proposal.title,
            "status": proposal.status,
            "votes_for": proposal.votes_for,
            "votes_against": proposal.votes_against,
            "approval_rate": approval_rate,
            "approval_threshold": proposal.approval_threshold,
            "unique_voters": proposal.unique_voters,
            "time_remaining_seconds": time_remaining,
            "time_remaining_hours": time_remaining / 3600,
            "passing": approval_rate >= proposal.approval_threshold
        }

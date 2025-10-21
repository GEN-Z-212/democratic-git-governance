"""
Core Data Models

Defines the main data structures for the governance system:
- Contributors
- Proposals
- Votes
- Contributions
"""

import json
import hashlib
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict, field

from ..crypto.identity import ContributorIdentity
from ..reputation.calculator import ContributionStats, ActivityMetrics, BehaviorMetrics


@dataclass
class Contributor:
    """Represents a contributor with their complete state"""

    identity: ContributorIdentity
    contributions: ContributionStats
    activity: ActivityMetrics
    behavior: BehaviorMetrics
    computed_scores: Dict[str, float] = field(default_factory=dict)
    state_hash: str = ""
    last_updated: int = 0

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization"""
        return {
            "identity": self.identity.to_dict(),
            "contributions": asdict(self.contributions),
            "quality_metrics": {
                "reverted_prs": self.contributions.reverted_prs,
                "breaking_changes": self.contributions.breaking_changes,
                "security_contributions": self.contributions.security_contributions,
                "quality_multiplier": self.computed_scores.get("quality_multiplier", 0.0)
            },
            "activity": asdict(self.activity),
            "behavior": asdict(self.behavior),
            "computed_scores": self.computed_scores,
            "state_hash": self.state_hash,
            "last_updated": self.last_updated
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'Contributor':
        """Create from dictionary"""
        identity = ContributorIdentity.from_dict(data["identity"])

        contributions = ContributionStats(**data["contributions"])
        activity = ActivityMetrics(**data["activity"])
        behavior = BehaviorMetrics(**data["behavior"])

        contributor = cls(
            identity=identity,
            contributions=contributions,
            activity=activity,
            behavior=behavior,
            computed_scores=data.get("computed_scores", {}),
            state_hash=data.get("state_hash", ""),
            last_updated=data.get("last_updated", 0)
        )

        return contributor

    def calculate_hash(self) -> str:
        """Calculate SHA-256 hash of contributor state"""
        data = self.to_dict()
        # Remove hash field before hashing
        data.pop("state_hash", None)

        json_str = json.dumps(data, sort_keys=True, separators=(',', ':'))
        return hashlib.sha256(json_str.encode()).hexdigest()

    def update_hash(self):
        """Update the state hash"""
        self.state_hash = self.calculate_hash()


@dataclass
class Proposal:
    """Represents a governance proposal"""

    id: str
    status: str  # voting, approved, rejected, expired
    created_at: int
    author_fingerprint: str
    author_voting_power: float

    title: str
    description: str
    git_branch: str
    git_commits: List[str] = field(default_factory=list)
    affected_files: List[str] = field(default_factory=list)
    lines_changed: int = 0
    proposal_type: str = "standard"  # standard, security, governance, emergency

    period_start: int = 0
    period_end: int = 0
    approval_threshold: float = 0.60

    votes_for: float = 0.0
    votes_against: float = 0.0
    total_voting_power_cast: float = 0.0
    unique_voters: int = 0

    state_snapshot_hash: str = ""
    merkle_root: str = ""
    ipfs_backup: str = ""
    signature: str = ""

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization"""
        return {
            "id": self.id,
            "status": self.status,
            "created_at": self.created_at,
            "author": {
                "gpg_fingerprint": self.author_fingerprint,
                "voting_power_at_creation": self.author_voting_power
            },
            "proposal": {
                "title": self.title,
                "description": self.description,
                "git_branch": self.git_branch,
                "git_commits": self.git_commits,
                "affected_files": self.affected_files,
                "lines_changed": self.lines_changed,
                "proposal_type": self.proposal_type
            },
            "voting": {
                "period_start": self.period_start,
                "period_end": self.period_end,
                "approval_threshold": self.approval_threshold,
                "votes_for": self.votes_for,
                "votes_against": self.votes_against,
                "total_voting_power_cast": self.total_voting_power_cast,
                "unique_voters": self.unique_voters
            },
            "state_snapshots": {
                "contributor_state_hash": self.state_snapshot_hash,
                "merkle_root": self.merkle_root
            },
            "ipfs_backup": self.ipfs_backup,
            "signature": self.signature
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'Proposal':
        """Create from dictionary"""
        author = data["author"]
        proposal_data = data["proposal"]
        voting = data["voting"]
        snapshots = data.get("state_snapshots", {})

        return cls(
            id=data["id"],
            status=data["status"],
            created_at=data["created_at"],
            author_fingerprint=author["gpg_fingerprint"],
            author_voting_power=author["voting_power_at_creation"],
            title=proposal_data["title"],
            description=proposal_data["description"],
            git_branch=proposal_data["git_branch"],
            git_commits=proposal_data.get("git_commits", []),
            affected_files=proposal_data.get("affected_files", []),
            lines_changed=proposal_data.get("lines_changed", 0),
            proposal_type=proposal_data.get("proposal_type", "standard"),
            period_start=voting["period_start"],
            period_end=voting["period_end"],
            approval_threshold=voting["approval_threshold"],
            votes_for=voting.get("votes_for", 0.0),
            votes_against=voting.get("votes_against", 0.0),
            total_voting_power_cast=voting.get("total_voting_power_cast", 0.0),
            unique_voters=voting.get("unique_voters", 0),
            state_snapshot_hash=snapshots.get("contributor_state_hash", ""),
            merkle_root=snapshots.get("merkle_root", ""),
            ipfs_backup=data.get("ipfs_backup", ""),
            signature=data.get("signature", "")
        )

    def is_approved(self, minimum_participation_pct: float, total_system_power: float) -> bool:
        """
        Check if proposal is approved

        SECURITY FIX (MINOR-3): Safe division with edge case handling

        Args:
            minimum_participation_pct: Minimum percentage of total power that must participate
            total_system_power: Total voting power in the system

        Returns:
            True if proposal passes all requirements
        """
        # Edge case: no votes cast
        if self.total_voting_power_cast == 0:
            return False

        # SECURITY FIX (Finding #6): Verify tally consistency to detect tampering
        # The total_voting_power_cast should ALWAYS equal votes_for + votes_against
        # (see voting/manager.py:741 where this is calculated atomically).
        # Any discrepancy indicates external tampering with the proposal file.
        calculated_total = self.votes_for + self.votes_against
        discrepancy = abs(calculated_total - self.total_voting_power_cast)

        # Use tight tolerance for floating-point precision (1e-9 ≈ 0.000000001)
        EPSILON = 1e-9

        if discrepancy > EPSILON:
            # Inconsistent tallies detected - possible tampering
            import sys
            print(f"🚨 SECURITY ALERT: Tally discrepancy detected in proposal {self.id}!", file=sys.stderr)
            print(f"   votes_for ({self.votes_for}) + votes_against ({self.votes_against}) = {calculated_total}", file=sys.stderr)
            print(f"   total_voting_power_cast = {self.total_voting_power_cast}", file=sys.stderr)
            print(f"   Discrepancy: {discrepancy}", file=sys.stderr)
            print(f"   This indicates possible external tampering - proposal REJECTED", file=sys.stderr)
            return False

        # Check approval threshold (safe division, already checked > 0)
        approval_rate = self.votes_for / self.total_voting_power_cast
        if approval_rate < self.approval_threshold:
            return False

        # Check minimum participation (safe division with max)
        if total_system_power <= 0:
            # Edge case: no power in system (shouldn't happen, but handle it)
            return False

        participation_rate = self.total_voting_power_cast / total_system_power
        if participation_rate < minimum_participation_pct:
            return False

        return True


@dataclass
class Vote:
    """Represents a vote on a proposal"""

    proposal_id: str
    voter_fingerprint: str
    vote_value: int  # +1 for approve, -1 for reject
    timestamp: int

    # Voting power breakdown at time of vote
    accepted_work: float
    trust_score: float
    decay_factor: float
    effective_power: float

    # Anti-replay protection
    state_snapshot: str
    nonce: str

    signature: str = ""

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization"""
        return {
            "proposal_id": self.proposal_id,
            "voter": {
                "gpg_fingerprint": self.voter_fingerprint,
                "public_key_hash": hashlib.sha256(self.voter_fingerprint.encode()).hexdigest()[:16]
            },
            "vote": {
                "value": self.vote_value,
                "timestamp": self.timestamp,
                "voting_power": {
                    "accepted_work": self.accepted_work,
                    "trust_score": self.trust_score,
                    "decay_factor": self.decay_factor,
                    "effective_power": self.effective_power
                }
            },
            "verification": {
                "state_snapshot": self.state_snapshot,
                "nonce": self.nonce
            },
            "signature": self.signature
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'Vote':
        """Create from dictionary"""
        voter = data["voter"]
        vote_data = data["vote"]
        voting_power = vote_data["voting_power"]
        verification = data["verification"]

        return cls(
            proposal_id=data["proposal_id"],
            voter_fingerprint=voter["gpg_fingerprint"],
            vote_value=vote_data["value"],
            timestamp=vote_data["timestamp"],
            accepted_work=voting_power["accepted_work"],
            trust_score=voting_power["trust_score"],
            decay_factor=voting_power["decay_factor"],
            effective_power=voting_power["effective_power"],
            state_snapshot=verification["state_snapshot"],
            nonce=verification["nonce"],
            signature=data.get("signature", "")
        )


@dataclass
class Contribution:
    """Represents a recorded contribution"""

    id: str
    contribution_type: str
    timestamp: int
    contributor_fingerprint: str
    contributor_public_key: str

    # Contribution details
    pr_number: Optional[int] = None
    git_commit: Optional[str] = None
    branch: str = "main"
    lines_added: int = 0
    lines_deleted: int = 0
    files_changed: int = 0
    tests_added: bool = False

    # Reputation calculation
    base_score: float = 0.0
    quality_multiplier: float = 1.0
    total_score: float = 0.0

    # Verification
    verified_by_nodes: List[str] = field(default_factory=list)
    git_verified: bool = False
    signature_verified: bool = False
    signature: str = ""

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization"""
        return {
            "type": "contribution",
            "id": self.id,
            "timestamp": self.timestamp,
            "contributor": {
                "gpg_fingerprint": self.contributor_fingerprint,
                "public_key": self.contributor_public_key
            },
            "contribution": {
                "type": self.contribution_type,
                "pr_number": self.pr_number,
                "git_commit": self.git_commit,
                "branch": self.branch,
                "stats": {
                    "lines_added": self.lines_added,
                    "lines_deleted": self.lines_deleted,
                    "files_changed": self.files_changed,
                    "tests_added": self.tests_added
                }
            },
            "reputation_gain": {
                "base_score": self.base_score,
                "quality_multiplier": self.quality_multiplier,
                "total": self.total_score
            },
            "verification": {
                "verified_by_nodes": self.verified_by_nodes,
                "git_verified": self.git_verified,
                "signature_verified": self.signature_verified
            },
            "signature": self.signature
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'Contribution':
        """Create from dictionary"""
        contributor = data["contributor"]
        contribution = data["contribution"]
        stats = contribution.get("stats", {})
        reputation = data.get("reputation_gain", {})
        verification = data.get("verification", {})

        return cls(
            id=data["id"],
            contribution_type=contribution["type"],
            timestamp=data["timestamp"],
            contributor_fingerprint=contributor["gpg_fingerprint"],
            contributor_public_key=contributor["public_key"],
            pr_number=contribution.get("pr_number"),
            git_commit=contribution.get("git_commit"),
            branch=contribution.get("branch", "main"),
            lines_added=stats.get("lines_added", 0),
            lines_deleted=stats.get("lines_deleted", 0),
            files_changed=stats.get("files_changed", 0),
            tests_added=stats.get("tests_added", False),
            base_score=reputation.get("base_score", 0.0),
            quality_multiplier=reputation.get("quality_multiplier", 1.0),
            total_score=reputation.get("total", 0.0),
            verified_by_nodes=verification.get("verified_by_nodes", []),
            git_verified=verification.get("git_verified", False),
            signature_verified=verification.get("signature_verified", False),
            signature=data.get("signature", "")
        )

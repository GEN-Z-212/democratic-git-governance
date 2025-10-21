"""
Contributor Registration Manager

Securely registers new contributors and validates their GPG keys.
"""

import json
import secrets
from pathlib import Path
from typing import Dict, Optional, Tuple
from datetime import datetime

from ..crypto.identity import IdentityManager, ContributorIdentity
from ..core.models import Contributor
from ..reputation.calculator import ContributionStats, ActivityMetrics, BehaviorMetrics


class RegistrationManager:
    """Manages contributor registration"""

    def __init__(self, governance_dir: str, identity_manager: IdentityManager):
        """
        Initialize registration manager

        Args:
            governance_dir: Path to governance repository
            identity_manager: Identity manager for GPG operations
        """
        self.governance_dir = Path(governance_dir)
        self.identity_manager = identity_manager
        self.contributors_dir = self.governance_dir / "contributors"
        self.contributors_dir.mkdir(parents=True, exist_ok=True)

        # SECURITY FIX (Finding #8): Challenge storage for key ownership verification
        self.challenges_dir = self.governance_dir / ".challenges"
        self.challenges_dir.mkdir(parents=True, exist_ok=True)
        self.challenge_expiry = 600  # 10 minutes

    def generate_challenge(self, fingerprint: str) -> Tuple[bool, str, Optional[str]]:
        """
        Generate a challenge to verify GPG key ownership

        SECURITY FIX (Finding #8): Prevents registering keys you don't own.
        User must sign the challenge with their private key to prove ownership.

        Args:
            fingerprint: GPG key fingerprint

        Returns:
            Tuple of (success, message, challenge_token or None)
        """
        fingerprint = fingerprint.upper().replace(" ", "")

        # Validate fingerprint format
        if len(fingerprint) != 40 or not all(c in '0123456789ABCDEF' for c in fingerprint):
            return False, "Invalid fingerprint format", None

        # Generate unique challenge token
        challenge_token = secrets.token_hex(32)  # 256-bit entropy
        challenge_timestamp = int(datetime.now().timestamp())

        # Create challenge message
        challenge_message = {
            "challenge": "I own the GPG key for Democratic Git Governance",
            "fingerprint": fingerprint,
            "token": challenge_token,
            "timestamp": challenge_timestamp,
            "expires": challenge_timestamp + self.challenge_expiry
        }

        # Save challenge
        challenge_file = self.challenges_dir / f"{fingerprint}.json"
        with open(challenge_file, 'w') as f:
            json.dump(challenge_message, f, indent=2)

        # Return challenge as canonical JSON for signing
        challenge_json = json.dumps(challenge_message, sort_keys=True, separators=(',', ':'))

        return True, "Challenge generated. Sign this message with your GPG key.", challenge_json

    def verify_challenge_response(
        self,
        fingerprint: str,
        signed_challenge: str
    ) -> Tuple[bool, str]:
        """
        Verify that user signed the challenge with their private key

        SECURITY: This proves the user owns the private key corresponding to the fingerprint.

        Args:
            fingerprint: GPG key fingerprint
            signed_challenge: GPG signature on the challenge message

        Returns:
            Tuple of (success, message)
        """
        fingerprint = fingerprint.upper().replace(" ", "")

        # Load challenge
        challenge_file = self.challenges_dir / f"{fingerprint}.json"
        if not challenge_file.exists():
            return False, "No challenge found. Generate a challenge first."

        try:
            with open(challenge_file, 'r') as f:
                challenge_data = json.load(f)
        except Exception as e:
            return False, f"Failed to load challenge: {e}"

        # Check expiration
        now = int(datetime.now().timestamp())
        if now > challenge_data["expires"]:
            challenge_file.unlink()  # Clean up expired challenge
            return False, "Challenge expired. Generate a new challenge."

        # Recreate canonical challenge message
        challenge_json = json.dumps(challenge_data, sort_keys=True, separators=(',', ':'))

        # Verify signature
        verified, signer_fp = self.identity_manager.verify_signature(
            challenge_json,
            signed_challenge
        )

        if not verified:
            return False, "Invalid signature on challenge"

        if not signer_fp or signer_fp.upper() != fingerprint:
            return False, f"Signature from wrong key: expected {fingerprint}, got {signer_fp}"

        # Success - clean up challenge
        challenge_file.unlink()

        return True, "Challenge verified successfully. You own this GPG key."

    def register_contributor(
        self,
        fingerprint: str,
        public_key: Optional[str] = None,
        name: Optional[str] = None,
        skip_challenge: bool = False
    ) -> Tuple[bool, str, Optional[Contributor]]:
        """
        Register a new contributor

        SECURITY FIX (Finding #8): Now requires challenge verification to prove key ownership
        (unless skip_challenge=True for testing or migration)

        Args:
            fingerprint: GPG key fingerprint (40 hex chars)
            public_key: ASCII-armored public key (optional, will be fetched if not provided)
            name: Display name (optional)
            skip_challenge: Skip challenge verification (USE ONLY FOR TESTING/MIGRATION)

        Returns:
            Tuple of (success, message, contributor or None)
        """
        # Normalize fingerprint
        fingerprint = fingerprint.upper().replace(" ", "")

        # Validate fingerprint format
        if len(fingerprint) != 40:
            return False, f"Invalid fingerprint length: {len(fingerprint)} (expected 40)", None

        if not all(c in '0123456789ABCDEF' for c in fingerprint):
            return False, "Fingerprint must be hexadecimal", None

        # SECURITY FIX: Verify challenge was completed (proves key ownership)
        if not skip_challenge:
            # Check if a pending challenge exists
            challenge_file = self.challenges_dir / f"{fingerprint}.json"
            if challenge_file.exists():
                return False, (
                    "Challenge verification required. Complete the challenge first:\n"
                    "1. Get the challenge message\n"
                    "2. Sign it with: gpg --clearsign --default-key <fingerprint>\n"
                    "3. Submit the signed challenge for verification"
                ), None

            # If no challenge file exists, they haven't started the process
            return False, (
                "Key ownership verification required. Generate a challenge first:\n"
                "  gov challenge <fingerprint>\n\n"
                "This proves you own the private key and prevents others from \n"
                "registering your public key without your consent."
            ), None

        # Check if already registered
        contributor_file = self.contributors_dir / f"{fingerprint}.json"
        if contributor_file.exists():
            return False, f"Contributor {fingerprint} already registered", None

        # Get public key if not provided
        if not public_key:
            public_key = self.identity_manager.export_public_key(fingerprint)
            if not public_key:
                return False, f"Public key not found for {fingerprint}. Import it first with: gpg --import <keyfile>", None

        # Import and validate the key
        success, imported_fp = self.identity_manager.import_public_key(public_key)
        if not success:
            return False, "Failed to import public key", None

        if imported_fp.upper() != fingerprint:
            return False, f"Fingerprint mismatch: expected {fingerprint}, got {imported_fp}", None

        # Validate key meets requirements
        validation = self.identity_manager.validate_key(fingerprint)
        if not validation["valid"]:
            return False, f"Key validation failed: {validation['reason']}", None

        # Create contributor identity
        identity = ContributorIdentity(
            fingerprint=fingerprint,
            public_key=public_key
        )
        identity.verified = True

        # Create contributor with zero initial stats
        now = int(datetime.now().timestamp())

        contributor = Contributor(
            identity=identity,
            contributions=ContributionStats(),
            activity=ActivityMetrics(
                last_contribution=now,
                first_contribution=now,
                days_active=0,
                contribution_regularity=0.0,
                activity_types_count=0
            ),
            behavior=BehaviorMetrics(),
            computed_scores={
                "accepted_work_score": 0.0,
                "quality_multiplier": 1.0,
                "trust_score": 1.0,
                "decay_factor": 1.0,
                "newbie_multiplier": 0.3,
                "current_voting_power": 0.0
            },
            last_updated=now
        )

        contributor.update_hash()

        # Save contributor
        with open(contributor_file, 'w') as f:
            json.dump(contributor.to_dict(), f, indent=2)

        # Get UIDs for display
        uids = validation.get("uids", [])
        uid_display = uids[0] if uids else "No UID"

        return True, f"Registered contributor: {uid_display}\nFingerprint: {fingerprint}\nVoting power: 0 (make contributions to gain voting power)", contributor

    def get_contributor(self, fingerprint: str) -> Optional[Contributor]:
        """
        Load contributor by fingerprint

        Args:
            fingerprint: GPG key fingerprint

        Returns:
            Contributor object or None if not found
        """
        fingerprint = fingerprint.upper().replace(" ", "")
        contributor_file = self.contributors_dir / f"{fingerprint}.json"

        if not contributor_file.exists():
            return None

        with open(contributor_file, 'r') as f:
            data = json.load(f)
            return Contributor.from_dict(data)

    def list_contributors(self) -> Dict[str, Contributor]:
        """
        List all registered contributors

        Returns:
            Dictionary of fingerprint -> Contributor
        """
        contributors = {}

        for contributor_file in self.contributors_dir.glob("*.json"):
            try:
                with open(contributor_file, 'r') as f:
                    data = json.load(f)
                    contributor = Contributor.from_dict(data)
                    contributors[contributor.identity.fingerprint] = contributor
            except Exception as e:
                print(f"⚠ Error loading {contributor_file}: {e}")

        return contributors

    def update_contributor(self, contributor: Contributor) -> bool:
        """
        Update contributor record

        Args:
            contributor: Contributor to update

        Returns:
            True if successful
        """
        try:
            contributor.last_updated = int(datetime.now().timestamp())
            contributor.update_hash()

            contributor_file = self.contributors_dir / f"{contributor.identity.fingerprint}.json"
            with open(contributor_file, 'w') as f:
                json.dump(contributor.to_dict(), f, indent=2)

            return True
        except Exception as e:
            print(f"✗ Error updating contributor: {e}")
            return False

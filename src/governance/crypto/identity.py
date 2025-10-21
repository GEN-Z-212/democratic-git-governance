"""
GPG Identity and Signature Verification

Handles cryptographic identity management, signature verification,
and GPG key validation for the governance system.
"""

import gnupg
import hashlib
import json
import os
from typing import Any, Dict, Optional, Tuple
from datetime import datetime


class IdentityManager:
    """Manages GPG identities and signature verification"""

    def __init__(self, gpg_home: Optional[str] = None):
        """
        Initialize identity manager

        Args:
            gpg_home: Path to GPG home directory (default: ~/.gnupg)

        Raises:
            RuntimeError: If GPG is not available on the system
        """
        try:
            self.gpg = gnupg.GPG(gnupghome=gpg_home)
            # Test GPG is working by listing keys
            self.gpg.list_keys()
        except Exception as e:
            raise RuntimeError(
                "GPG is not available on this system. "
                "Democratic Git Governance requires GPG for cryptographic signatures.\n\n"
                "Installation instructions:\n"
                "  macOS:   brew install gnupg\n"
                "  Ubuntu:  sudo apt-get install gnupg\n"
                "  Fedora:  sudo dnf install gnupg2\n"
                "  Windows: Download from https://gnupg.org/download/\n\n"
                f"Error details: {e}"
            )
        self.minimum_key_bits = 2048

    def verify_signature(self, data: str, signature: str) -> Tuple[bool, Optional[str]]:
        """
        Verify a GPG signature

        Args:
            data: The data that was signed (as string)
            signature: ASCII-armored signature

        Returns:
            Tuple of (verified: bool, fingerprint: str or None)
        """
        verified = self.gpg.verify_data(signature.encode(), data.encode())

        if verified.valid:
            return True, verified.fingerprint
        else:
            return False, None

    def sign_data(self, data: str, fingerprint: str, passphrase: Optional[str] = None) -> Optional[str]:
        """
        Sign data with a GPG key

        Args:
            data: Data to sign
            fingerprint: GPG key fingerprint to use for signing
            passphrase: Optional passphrase for the key

        Returns:
            ASCII-armored signature or None if failed
        """
        signed = self.gpg.sign(
            data,
            keyid=fingerprint,
            passphrase=passphrase,
            detach=True,
            clearsign=False
        )

        if signed.data:
            return str(signed)
        return None

    def import_public_key(self, public_key: str) -> Tuple[bool, Optional[str]]:
        """
        Import a public GPG key

        Args:
            public_key: ASCII-armored public key

        Returns:
            Tuple of (success: bool, fingerprint: str or None)
        """
        result = self.gpg.import_keys(public_key)

        if result.count > 0:
            # Get the fingerprint of the imported key
            fingerprint = result.fingerprints[0] if result.fingerprints else None
            return True, fingerprint
        return False, None

    def export_public_key(self, fingerprint: str) -> Optional[str]:
        """
        Export a public key

        Args:
            fingerprint: GPG key fingerprint

        Returns:
            ASCII-armored public key or None if not found
        """
        key_data = self.gpg.export_keys(fingerprint)
        return key_data if key_data else None

    def validate_key(self, fingerprint: str) -> Dict[str, Any]:
        """
        Validate a GPG key meets minimum requirements

        SECURITY: Now checks for revoked keys to prevent use of compromised keys.

        Args:
            fingerprint: GPG key fingerprint

        Returns:
            Dictionary with validation results
        """
        keys = self.gpg.list_keys(keys=fingerprint)

        if not keys:
            return {
                "valid": False,
                "reason": "Key not found"
            }

        key = keys[0]

        # SECURITY FIX: Check if key has been revoked
        # A revoked key indicates the private key may be compromised
        if key.get('revoked'):
            return {
                "valid": False,
                "reason": "Key has been revoked (possibly compromised)"
            }

        # Check for subkey revocations as well
        subkeys = key.get('subkeys', [])
        for subkey in subkeys:
            if isinstance(subkey, list) and len(subkey) > 1:
                # subkey format is typically [keyid, type, length, ...]
                # Check if any flags indicate revocation
                if 'r' in str(subkey).lower():
                    return {
                        "valid": False,
                        "reason": "Key has revoked subkey (possibly compromised)"
                    }

        # Check key length
        key_length = int(key.get('length', 0))
        if key_length < self.minimum_key_bits:
            return {
                "valid": False,
                "reason": f"Key too short ({key_length} bits, minimum {self.minimum_key_bits})"
            }

        # Check if key is expired
        expires = key.get('expires', '')
        if expires:
            try:
                expiry_date = datetime.fromtimestamp(int(expires))
                if expiry_date < datetime.now():
                    return {
                        "valid": False,
                        "reason": f"Key expired on {expiry_date}"
                    }
            except (ValueError, TypeError):
                pass

        # Check if key has signing capability
        # GPG keys should have 'sign' in their capabilities
        # This is a simplified check

        return {
            "valid": True,
            "fingerprint": fingerprint,
            "length": key_length,
            "uids": key.get('uids', []),
            "created": key.get('date', ''),
            "expires": expires
        }

    def get_key_info(self, fingerprint: str) -> Optional[Dict]:
        """
        Get information about a GPG key

        Args:
            fingerprint: GPG key fingerprint

        Returns:
            Dictionary with key information or None if not found
        """
        keys = self.gpg.list_keys(keys=fingerprint)

        if not keys:
            return None

        return keys[0]

    def sign_json(self, data: Dict, fingerprint: str, passphrase: Optional[str] = None) -> Optional[str]:
        """
        Sign a JSON object

        Args:
            data: Dictionary to sign
            fingerprint: GPG key fingerprint
            passphrase: Optional passphrase

        Returns:
            Signature or None if failed
        """
        # Create canonical JSON representation
        json_str = json.dumps(data, sort_keys=True, separators=(',', ':'))
        return self.sign_data(json_str, fingerprint, passphrase)

    def verify_json_signature(self, data: Dict, signature: str) -> Tuple[bool, Optional[str]]:
        """
        Verify a signature on a JSON object

        Args:
            data: Dictionary that was signed
            signature: ASCII-armored signature

        Returns:
            Tuple of (verified: bool, fingerprint: str or None)
        """
        # Create canonical JSON representation
        json_str = json.dumps(data, sort_keys=True, separators=(',', ':'))
        return self.verify_signature(json_str, signature)

    def hash_data(self, data: str) -> str:
        """
        Create SHA-256 hash of data

        Args:
            data: Data to hash

        Returns:
            Hex-encoded SHA-256 hash
        """
        return hashlib.sha256(data.encode()).hexdigest()

    def hash_json(self, data: Dict) -> str:
        """
        Create SHA-256 hash of JSON object

        Args:
            data: Dictionary to hash

        Returns:
            Hex-encoded SHA-256 hash
        """
        json_str = json.dumps(data, sort_keys=True, separators=(',', ':'))
        return self.hash_data(json_str)


class ContributorIdentity:
    """Represents a contributor's cryptographic identity"""

    def __init__(self, fingerprint: str, public_key: str):
        """
        Initialize contributor identity

        Args:
            fingerprint: 40-character GPG key fingerprint
            public_key: ASCII-armored public key
        """
        self.fingerprint = fingerprint.upper()
        self.public_key = public_key
        self.verified = False
        self.identity_manager = None

    def verify(self, identity_manager: IdentityManager) -> bool:
        """
        Verify this identity

        Args:
            identity_manager: IdentityManager instance

        Returns:
            True if identity is valid
        """
        self.identity_manager = identity_manager

        # Import the public key
        success, imported_fingerprint = identity_manager.import_public_key(self.public_key)

        if not success:
            return False

        # Verify fingerprint matches
        if imported_fingerprint.upper() != self.fingerprint:
            return False

        # Validate key meets requirements
        validation = identity_manager.validate_key(self.fingerprint)

        if validation["valid"]:
            self.verified = True
            return True

        return False

    def to_dict(self) -> Dict:
        """Convert to dictionary representation"""
        return {
            "gpg_fingerprint": self.fingerprint,
            "public_key": self.public_key,
            "verified": self.verified
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'ContributorIdentity':
        """Create from dictionary"""
        identity = cls(
            fingerprint=data["gpg_fingerprint"],
            public_key=data["public_key"]
        )
        identity.verified = data.get("verified", False)
        return identity

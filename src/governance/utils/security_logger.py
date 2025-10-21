"""
Security Event Logger

SECURITY FIX (MINOR-8): Comprehensive logging for security events

Logs all security-relevant events for audit trail and forensics.
"""

import json
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional


class SecurityLogger:
    """Logs security events to append-only log file"""

    def __init__(self, governance_dir: str):
        """
        Initialize security logger

        Args:
            governance_dir: Path to governance repository
        """
        self.log_dir = Path(governance_dir) / "security_logs"
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def log_event(
        self,
        event_type: str,
        severity: str,
        message: str,
        details: Optional[Dict] = None,
        fingerprint: Optional[str] = None
    ):
        """
        Log a security event

        Args:
            event_type: Type of event (signature_failure, double_vote, etc.)
            severity: Severity level (critical, warning, info)
            message: Human-readable message
            details: Additional structured data
            fingerprint: GPG fingerprint if applicable
        """
        timestamp = int(datetime.now().timestamp())

        # Create log entry
        log_entry = {
            "timestamp": timestamp,
            "event_type": event_type,
            "severity": severity,
            "message": message,
            "fingerprint": fingerprint[:16] + "..." if fingerprint else None,
            "details": details or {}
        }

        # Append to daily log file
        date_str = datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d")
        log_file = self.log_dir / f"security-{date_str}.jsonl"

        with open(log_file, 'a') as f:
            json.dump(log_entry, f, separators=(',', ':'))
            f.write('\n')

    def log_signature_failure(self, fingerprint: str, data_type: str):
        """Log signature verification failure"""
        self.log_event(
            event_type="signature_failure",
            severity="critical",
            message=f"Invalid signature on {data_type}",
            fingerprint=fingerprint,
            details={"data_type": data_type}
        )

    def log_double_vote_attempt(self, fingerprint: str, proposal_id: str):
        """Log double-voting attempt"""
        self.log_event(
            event_type="double_vote_attempt",
            severity="critical",
            message="Attempted to vote twice on same proposal",
            fingerprint=fingerprint,
            details={"proposal_id": proposal_id}
        )

    def log_nonce_collision(self, nonce: str):
        """Log nonce collision (replay attack)"""
        self.log_event(
            event_type="nonce_collision",
            severity="critical",
            message="Nonce reuse detected (possible replay attack)",
            details={"nonce_prefix": nonce[:16]}
        )

    def log_stale_state(self, fingerprint: str, age_hours: int):
        """Log attempt to vote with stale state"""
        self.log_event(
            event_type="stale_state",
            severity="warning",
            message=f"Attempted vote with {age_hours}h old state",
            fingerprint=fingerprint,
            details={"age_hours": age_hours}
        )

    def log_trust_rejection(self, fingerprint: str, trust_score: float, action: str):
        """Log action rejected due to low trust score"""
        self.log_event(
            event_type="trust_rejection",
            severity="warning",
            message=f"{action} rejected due to low trust score",
            fingerprint=fingerprint,
            details={"trust_score": trust_score, "action": action}
        )

    def log_emergency_brake(self, proposal_id: str, opposition_rate: float):
        """Log emergency brake activation"""
        self.log_event(
            event_type="emergency_brake",
            severity="critical",
            message="Emergency brake triggered",
            details={
                "proposal_id": proposal_id,
                "opposition_rate": opposition_rate
            }
        )

    def log_peer_divergence(self, peer_id: str, our_hash: str, their_hash: str):
        """Log peer state divergence"""
        self.log_event(
            event_type="peer_divergence",
            severity="critical",
            message="Peer state divergence detected",
            details={
                "peer_id": peer_id,
                "our_hash": our_hash[:16],
                "their_hash": their_hash[:16]
            }
        )

    def log_byzantine_peer_banned(self, peer_id: str, reputation: float, divergence_count: int):
        """Log Byzantine peer being banned"""
        self.log_event(
            event_type="byzantine_peer_banned",
            severity="critical",
            message="Peer banned for Byzantine behavior",
            details={
                "peer_id": peer_id,
                "reputation": reputation,
                "divergence_count": divergence_count
            }
        )

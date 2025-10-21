"""
Peer-to-Peer Network for Gossip Nodes

Implements distributed consensus through state hash exchange
and divergence detection.
"""

import requests
import json
import time
from typing import Dict, List, Set, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime


@dataclass
class PeerNode:
    """
    Represents a peer node

    SECURITY FIX: Added reputation tracking and banning for Byzantine peers
    """
    node_id: str
    endpoint: str  # HTTP endpoint
    enabled: bool = True
    last_seen: int = 0
    state_hash: str = ""
    responsive: bool = True
    # SECURITY FIX: Peer reputation and banning
    reputation_score: float = 1.0  # Starts at 1.0, decreases on divergence
    divergence_count: int = 0  # Number of times peer reported wrong state
    banned: bool = False  # True if reputation drops too low


class PeerNetwork:
    """Manages peer-to-peer communication between nodes"""

    def __init__(self, node_id: str, peers: List[Dict]):
        """
        Initialize peer network

        Args:
            node_id: This node's unique ID
            peers: List of peer configurations from config
        """
        self.node_id = node_id
        self.peers: Dict[str, PeerNode] = {}

        # Load peers from config
        for peer_config in peers:
            if peer_config.get('enabled', False):
                peer = PeerNode(
                    node_id=peer_config['node_id'],
                    endpoint=peer_config['endpoint'],
                    enabled=True
                )
                self.peers[peer.node_id] = peer

        self.divergent_peers: Set[str] = set()
        self.last_peer_sync: int = 0

    def exchange_state(self, our_state_hash: str) -> Tuple[int, int, List[str]]:
        """
        Exchange state hash with all peers

        SECURITY FIX: Now updates peer reputation and bans Byzantine peers

        Args:
            our_state_hash: This node's current state hash

        Returns:
            Tuple of (agreeing_count, divergent_count, divergent_peer_ids)
        """
        agreeing = 0
        divergent = 0
        divergent_peers = []

        for peer_id, peer in self.peers.items():
            # SECURITY FIX: Skip banned peers
            if not peer.enabled or peer.banned:
                continue

            try:
                # Send our state hash to peer
                response = requests.post(
                    f"{peer.endpoint}/api/peer/state-hashes",
                    json={
                        "node_id": self.node_id,
                        "state_hash": our_state_hash
                    },
                    timeout=5
                )

                if response.status_code == 200:
                    data = response.json()
                    peer.state_hash = data.get('our_state_hash', '')
                    peer.last_seen = int(datetime.now().timestamp())
                    peer.responsive = True

                    if data.get('divergent', False):
                        divergent += 1
                        divergent_peers.append(peer_id)
                        self.divergent_peers.add(peer_id)

                        # SECURITY FIX: Update peer reputation on divergence
                        self._update_peer_reputation(peer_id, diverged=True)
                    else:
                        agreeing += 1
                        self.divergent_peers.discard(peer_id)

                        # SECURITY FIX: Improve reputation on agreement
                        self._update_peer_reputation(peer_id, diverged=False)

            except requests.exceptions.RequestException as e:
                print(f"⚠️  Peer {peer_id} unreachable: {e}")
                peer.responsive = False

        self.last_peer_sync = int(datetime.now().timestamp())

        return agreeing, divergent, divergent_peers

    def get_peer_state_hash(self, peer_id: str) -> Optional[str]:
        """
        Get a specific peer's state hash

        Args:
            peer_id: Peer node ID

        Returns:
            State hash or None if peer unreachable
        """
        peer = self.peers.get(peer_id)
        if not peer or not peer.enabled:
            return None

        try:
            response = requests.get(
                f"{peer.endpoint}/api/peer/state-hash",
                timeout=5
            )

            if response.status_code == 200:
                data = response.json()
                peer.state_hash = data.get('state_hash', '')
                peer.last_seen = int(datetime.now().timestamp())
                peer.responsive = True
                return peer.state_hash

        except requests.exceptions.RequestException as e:
            print(f"⚠️  Could not get state from {peer_id}: {e}")
            peer.responsive = False

        return None

    def check_consensus(self, our_state_hash: str, quorum_percentage: float = 0.67) -> bool:
        """
        Check if we have consensus with peer network

        SECURITY FIX (Finding #5): Uses total configured nodes (not just responsive) for proper BFT

        Byzantine fault tolerance requires 2/3+ honest nodes (tolerates up to 1/3 Byzantine).
        With 67% consensus requirement:
        - 3 nodes: tolerates 0 Byzantine (needs all 3)
        - 4 nodes: tolerates 1 Byzantine (needs 3/4 = 75%)
        - 7 nodes: tolerates 2 Byzantine (needs 5/7 = 71%)

        IMPORTANT: Quorum is calculated against TOTAL configured nodes, not just responsive ones.
        This prevents false consensus when some nodes are offline or Byzantine.

        Example: 3 nodes total, 1 Byzantine, 1 offline
        - Old calculation: 1 agreeing / 1 responsive = 100% (FALSE PASS)
        - New calculation: 1 agreeing / 3 total = 33% (CORRECT FAIL)

        Args:
            our_state_hash: This node's current state hash
            quorum_percentage: Percentage of peers needed for consensus (default 67% for BFT)

        Returns:
            True if consensus reached, False otherwise
        """
        if not self.peers:
            # No peers configured, we are in consensus with ourselves
            return True

        agreeing, divergent, _ = self.exchange_state(our_state_hash)

        # SECURITY FIX (Finding #5): Use total configured nodes for proper BFT
        total_configured = len(self.peers)
        total_responsive = agreeing + divergent

        # Calculate agreement rate against TOTAL configured nodes (not just responsive)
        agreement_rate = agreeing / total_configured

        has_consensus = agreement_rate >= quorum_percentage

        if not has_consensus:
            print(f"⚠️  CONSENSUS FAILURE: Only {agreement_rate:.1%} of peers agree (need {quorum_percentage:.1%} for BFT)")
            print(f"   Agreeing: {agreeing}/{total_configured}, Divergent: {divergent}, Unresponsive: {total_configured - total_responsive}")
            if total_responsive == 0:
                print(f"   ⚠️  NO PEERS RESPONDED - Cannot verify consensus")
            print(f"   This indicates state divergence or network issues - manual investigation required")

        return has_consensus

    def get_network_status(self) -> Dict:
        """
        Get peer network status

        SECURITY FIX: Now includes reputation and ban status

        Returns:
            Dictionary with network status
        """
        responsive = sum(1 for p in self.peers.values() if p.responsive and not p.banned)
        total = len(self.peers)
        banned = sum(1 for p in self.peers.values() if p.banned)

        return {
            "total_peers": total,
            "responsive_peers": responsive,
            "divergent_peers": len(self.divergent_peers),
            "banned_peers": banned,
            "last_sync": self.last_peer_sync,
            "peers": [
                {
                    "node_id": p.node_id,
                    "endpoint": p.endpoint,
                    "responsive": p.responsive,
                    "state_hash": p.state_hash[:16] + "..." if p.state_hash else None,
                    "last_seen": p.last_seen,
                    "reputation_score": p.reputation_score,
                    "divergence_count": p.divergence_count,
                    "banned": p.banned
                }
                for p in self.peers.values()
            ]
        }

    def add_peer(self, node_id: str, endpoint: str):
        """
        Add a new peer to the network

        Args:
            node_id: Peer node ID
            endpoint: Peer HTTP endpoint
        """
        self.peers[node_id] = PeerNode(
            node_id=node_id,
            endpoint=endpoint,
            enabled=True
        )

    def remove_peer(self, node_id: str):
        """
        Remove a peer from the network

        Args:
            node_id: Peer node ID
        """
        if node_id in self.peers:
            del self.peers[node_id]
            self.divergent_peers.discard(node_id)

    def _update_peer_reputation(self, peer_id: str, diverged: bool):
        """
        Update peer reputation based on state agreement/divergence

        SECURITY FIX: Tracks peer reputation and bans Byzantine actors

        Args:
            peer_id: Peer node ID
            diverged: True if peer's state diverged from ours
        """
        peer = self.peers.get(peer_id)
        if not peer:
            return

        if diverged:
            # Divergence detected - penalize reputation
            peer.divergence_count += 1
            peer.reputation_score *= 0.85  # 15% penalty per divergence

            # Log warnings for suspicious behavior
            if peer.divergence_count >= 3:
                print(f"⚠️  Peer {peer_id} has diverged {peer.divergence_count} times")
                print(f"   Reputation score: {peer.reputation_score:.2f}")

            # Ban peer if reputation drops too low
            if peer.reputation_score < 0.1:
                peer.banned = True
                print(f"🚨 PEER {peer_id} BANNED: Reputation too low ({peer.reputation_score:.2f})")
                print(f"   Total divergences: {peer.divergence_count}")
                print(f"   Peer is exhibiting Byzantine behavior and will be ignored")

        else:
            # Agreement - slowly restore reputation (but not above 1.0)
            peer.reputation_score = min(1.0, peer.reputation_score * 1.02)

            # Reset divergence count if peer maintains good behavior for a while
            if peer.reputation_score > 0.9 and peer.divergence_count > 0:
                peer.divergence_count = max(0, peer.divergence_count - 1)

    def get_peer_reputation(self, peer_id: str) -> Optional[Dict]:
        """
        Get reputation information for a peer

        Args:
            peer_id: Peer node ID

        Returns:
            Dictionary with reputation info or None if peer not found
        """
        peer = self.peers.get(peer_id)
        if not peer:
            return None

        return {
            "node_id": peer_id,
            "reputation_score": peer.reputation_score,
            "divergence_count": peer.divergence_count,
            "banned": peer.banned,
            "responsive": peer.responsive,
            "last_seen": peer.last_seen
        }

    def list_banned_peers(self) -> List[str]:
        """
        Get list of banned peer IDs

        Returns:
            List of banned peer node IDs
        """
        return [peer_id for peer_id, peer in self.peers.items() if peer.banned]

    def unban_peer(self, peer_id: str, require_confirmation: bool = True):
        """
        Unban a peer (use with caution - requires manual verification)

        Args:
            peer_id: Peer node ID
            require_confirmation: If True, require explicit confirmation
        """
        peer = self.peers.get(peer_id)
        if not peer:
            print(f"⚠️  Peer {peer_id} not found")
            return

        if require_confirmation:
            print(f"⚠️  WARNING: Unbanning peer {peer_id}")
            print(f"   Previous reputation: {peer.reputation_score:.2f}")
            print(f"   Divergence count: {peer.divergence_count}")
            print(f"   Ensure you have manually verified this peer is trustworthy!")
            return

        peer.banned = False
        peer.reputation_score = 0.5  # Start with reduced reputation
        print(f"✓ Unbanned peer {peer_id} (reputation reset to 0.5)")

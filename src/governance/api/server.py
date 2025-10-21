"""
REST API Server for Gossip Nodes

Provides HTTP endpoints for:
- Querying contributor voting power
- Browsing proposals
- Casting votes
- System health monitoring
- Peer state exchange
"""

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import json
import os
from pathlib import Path
from typing import Optional
from datetime import datetime

from ..gossip.node import GossipNode
from ..crypto.identity import IdentityManager
from ..core.models import Vote, Proposal


class GovernanceAPIServer:
    """REST API server for governance node"""

    def __init__(self, governance_dir: str, node: Optional[GossipNode] = None):
        """
        Initialize API server

        Args:
            governance_dir: Path to governance repository
            node: Optional GossipNode instance (will create if not provided)
        """
        self.governance_dir = Path(governance_dir)
        self.node = node or GossipNode(governance_dir)
        self.identity_manager = IdentityManager()

        # Create Flask app
        self.app = Flask(__name__)
        CORS(self.app)  # Enable CORS for web UI

        # SECURITY FIX: Add rate limiting to prevent DoS attacks
        security_config = self.node.config.get('security', {})
        rate_limit_enabled = security_config.get('rate_limit_enabled', True)

        if rate_limit_enabled:
            rpm = security_config.get('rate_limit_requests_per_minute', 60)
            burst = security_config.get('rate_limit_burst', 100)

            self.limiter = Limiter(
                app=self.app,
                key_func=get_remote_address,
                default_limits=[f"{rpm} per minute"],
                storage_uri="memory://"
            )
            print(f"  ✓ Rate limiting enabled: {rpm} requests/minute (burst: {burst})")
        else:
            self.limiter = None
            print(f"  ⚠️  Rate limiting disabled")

        # Load DoS protection limits
        self.max_proposal_size = security_config.get('max_proposal_size_bytes', 10485760)  # 10MB
        self.max_vote_size = security_config.get('max_vote_size_bytes', 102400)  # 100KB
        self.max_proposals_per_hour = security_config.get('max_proposals_per_hour', 10)
        self.max_votes_per_hour = security_config.get('max_votes_per_hour', 100)

        # Register routes
        self._register_routes()

    def _register_routes(self):
        """Register all API routes"""

        # Health check
        @self.app.route('/api/health', methods=['GET'])
        def health():
            """Health check endpoint"""
            return jsonify({
                "status": "healthy",
                "timestamp": int(datetime.now().timestamp()),
                "node_id": "node-1"  # TODO: Get from config
            })

        # System state
        @self.app.route('/api/state', methods=['GET'])
        def get_state():
            """Get current system state"""
            state = self.node.get_system_state()
            return jsonify(state)

        # Peer state exchange
        @self.app.route('/api/peer/state-hash', methods=['GET'])
        def get_state_hash():
            """Get current state hash for peer verification"""
            return jsonify({
                "state_hash": self.node.state_hash,
                "timestamp": int(datetime.now().timestamp()),
                "contributor_count": len(self.node.contributors),
                "total_voting_power": self.node._get_total_voting_power()
            })

        @self.app.route('/api/peer/state-hashes', methods=['POST'])
        def receive_peer_state():
            """Receive state hash from peer node"""
            data = request.json
            peer_hash = data.get('state_hash')
            peer_id = data.get('node_id')

            # Compare with our state
            divergent = (peer_hash != self.node.state_hash)

            if divergent:
                # Log divergence for investigation
                print(f"⚠️  STATE DIVERGENCE DETECTED with {peer_id}")
                print(f"   Our hash:   {self.node.state_hash[:16]}...")
                print(f"   Their hash: {peer_hash[:16]}...")

            return jsonify({
                "our_state_hash": self.node.state_hash,
                "divergent": divergent,
                "timestamp": int(datetime.now().timestamp())
            })

        # Contributors
        @self.app.route('/api/contributors', methods=['GET'])
        def list_contributors():
            """List all contributors"""
            contributors = []
            for fingerprint, contributor in self.node.contributors.items():
                contributors.append({
                    "fingerprint": fingerprint,
                    "voting_power": contributor.computed_scores.get("current_voting_power", 0.0),
                    "contributions": contributor.contributions.merged_prs_count,
                    "trust_score": contributor.computed_scores.get("trust_score", 1.0),
                    "last_updated": contributor.last_updated
                })

            # Sort by voting power
            contributors.sort(key=lambda x: x['voting_power'], reverse=True)

            return jsonify({
                "contributors": contributors,
                "total_count": len(contributors)
            })

        @self.app.route('/api/contributors/<fingerprint>', methods=['GET'])
        def get_contributor(fingerprint):
            """Get contributor details"""
            contributor = self.node.get_contributor(fingerprint.upper())

            if not contributor:
                return jsonify({"error": "Contributor not found"}), 404

            return jsonify(contributor.to_dict())

        @self.app.route('/api/contributors/<fingerprint>/voting-power', methods=['GET'])
        def get_voting_power(fingerprint):
            """Get contributor voting power"""
            power = self.node.get_voting_power(fingerprint.upper())

            contributor = self.node.get_contributor(fingerprint.upper())
            if not contributor:
                return jsonify({"error": "Contributor not found"}), 404

            return jsonify({
                "fingerprint": fingerprint.upper(),
                "voting_power": power,
                "breakdown": contributor.computed_scores
            })

        # Proposals
        @self.app.route('/api/proposals', methods=['GET'])
        def list_proposals():
            """List all proposals"""
            status_filter = request.args.get('status', 'active')

            proposals = []

            if status_filter == 'all':
                status_dirs = ['active', 'completed', 'rejected']
            else:
                status_dirs = [status_filter]

            proposals_dir = self.governance_dir / "proposals"

            for status in status_dirs:
                status_path = proposals_dir / status
                if not status_path.exists():
                    continue

                for proposal_file in status_path.glob("proposal-*.json"):
                    try:
                        with open(proposal_file, 'r') as f:
                            data = json.load(f)

                        proposal = Proposal.from_dict(data)
                        summary = self.node.voting_manager.get_proposal_summary(proposal)
                        proposals.append(summary)
                    except Exception as e:
                        print(f"Error loading proposal {proposal_file}: {e}")

            # Sort by creation date
            proposals.sort(key=lambda x: x.get('id', ''), reverse=True)

            return jsonify({
                "proposals": proposals,
                "total_count": len(proposals)
            })

        @self.app.route('/api/proposals/<proposal_id>', methods=['GET'])
        def get_proposal(proposal_id):
            """Get proposal details"""
            proposal = self.node.voting_manager.get_proposal(proposal_id)

            if not proposal:
                return jsonify({"error": "Proposal not found"}), 404

            summary = self.node.voting_manager.get_proposal_summary(proposal)
            summary['full_details'] = proposal.to_dict()

            return jsonify(summary)

        @self.app.route('/api/proposals/<proposal_id>/votes', methods=['GET'])
        def get_proposal_votes(proposal_id):
            """Get all votes for a proposal"""
            votes = self.node.voting_manager.get_votes_for_proposal(proposal_id)

            vote_list = []
            for vote in votes:
                vote_list.append({
                    "voter": vote.voter_fingerprint[:16] + "...",  # Abbreviated for privacy
                    "value": vote.vote_value,
                    "power": vote.effective_power,
                    "timestamp": vote.timestamp
                })

            return jsonify({
                "proposal_id": proposal_id,
                "votes": vote_list,
                "total_count": len(vote_list)
            })

        @self.app.route('/api/proposals', methods=['POST'])
        def create_proposal():
            """Create a new proposal"""
            # SECURITY FIX: Validate request size
            content_length = request.content_length
            if content_length and content_length > self.max_proposal_size:
                return jsonify({
                    "error": f"Proposal too large (max {self.max_proposal_size} bytes)"
                }), 413

            data = request.json

            # SECURITY FIX: Validate required fields
            required_fields = ['author_fingerprint', 'title', 'description', 'git_branch']
            for field in required_fields:
                if not data.get(field):
                    return jsonify({"error": f"{field} required"}), 400

            # SECURITY FIX: Validate field lengths
            if len(data.get('title', '')) > 200:
                return jsonify({"error": "Title too long (max 200 chars)"}), 400

            if len(data.get('description', '')) > 10000:
                return jsonify({"error": "Description too long (max 10000 chars)"}), 400

            # Get author
            fingerprint = data.get('author_fingerprint')
            contributor = self.node.get_contributor(fingerprint.upper())
            if not contributor:
                return jsonify({"error": "Contributor not found"}), 404

            # Create proposal
            success, message, proposal = self.node.voting_manager.create_proposal(
                author=contributor,
                title=data.get('title'),
                description=data.get('description'),
                git_branch=data.get('git_branch'),
                proposal_type=data.get('type', 'standard'),
                duration_days=data.get('duration_days'),
                passphrase=data.get('passphrase')
            )

            if success:
                return jsonify({
                    "success": True,
                    "message": message,
                    "proposal_id": proposal.id
                }), 201
            else:
                return jsonify({
                    "success": False,
                    "error": message
                }), 400

        # Voting
        @self.app.route('/api/votes', methods=['POST'])
        def cast_vote():
            """Cast a vote on a proposal"""
            # SECURITY FIX: Validate request size
            content_length = request.content_length
            if content_length and content_length > self.max_vote_size:
                return jsonify({
                    "error": f"Vote too large (max {self.max_vote_size} bytes)"
                }), 413

            data = request.json

            # SECURITY FIX: Validate required fields
            required_fields = ['voter_fingerprint', 'proposal_id', 'vote_value']
            for field in required_fields:
                if field not in data:
                    return jsonify({"error": f"{field} required"}), 400

            # SECURITY FIX: Validate vote value
            vote_value = data.get('vote_value')
            if vote_value not in [1, -1]:
                return jsonify({"error": "vote_value must be +1 or -1"}), 400

            # Get voter
            fingerprint = data.get('voter_fingerprint')
            contributor = self.node.get_contributor(fingerprint.upper())
            if not contributor:
                return jsonify({"error": "Contributor not found"}), 404

            # Cast vote
            success, message, vote = self.node.voting_manager.cast_vote(
                proposal_id=data.get('proposal_id'),
                voter=contributor,
                vote_value=vote_value,
                passphrase=data.get('passphrase'),
                reputation_calculator=self.node.reputation_calculator
            )

            if success:
                return jsonify({
                    "success": True,
                    "message": message,
                    "vote": vote.to_dict()
                }), 201
            else:
                return jsonify({
                    "success": False,
                    "error": message
                }), 400

        # Dashboard stats
        @self.app.route('/api/dashboard', methods=['GET'])
        def dashboard():
            """Get dashboard statistics"""
            state = self.node.get_system_state()

            # Get active contributors (with voting power > 0)
            active_contributors = sum(
                1 for c in self.node.contributors.values()
                if c.computed_scores.get("current_voting_power", 0) > 0
            )

            # Get proposal statistics
            proposals = self.node.voting_manager.list_active_proposals()

            # Get trust score distribution
            trust_scores = [
                c.computed_scores.get("trust_score", 1.0)
                for c in self.node.contributors.values()
            ]

            low_trust_count = sum(1 for ts in trust_scores if ts < 0.5)

            return jsonify({
                "system_health": {
                    "status": "healthy",
                    "state_hash": state['state_hash'][:16] + "...",
                    "last_sync": state['last_sync']
                },
                "contributors": {
                    "total": state['total_contributors'],
                    "active": active_contributors,
                    "total_voting_power": state['total_voting_power']
                },
                "proposals": {
                    "active": len(proposals),
                    "total_active_power": sum(p.total_voting_power_cast for p in proposals)
                },
                "security": {
                    "low_trust_accounts": low_trust_count,
                    "flagged_accounts": low_trust_count  # Simplified
                }
            })

        # Serve static files for web UI
        @self.app.route('/')
        def index():
            """Serve web UI"""
            ui_dir = Path(__file__).parent.parent.parent.parent / 'ui' / 'dist'
            if ui_dir.exists():
                return send_from_directory(str(ui_dir), 'index.html')
            else:
                return jsonify({
                    "message": "Democratic Git Governance API",
                    "version": "1.0.0",
                    "endpoints": {
                        "health": "/api/health",
                        "state": "/api/state",
                        "contributors": "/api/contributors",
                        "proposals": "/api/proposals",
                        "dashboard": "/api/dashboard"
                    }
                })

    def run(self, host='0.0.0.0', port=5000, debug=False):
        """
        Run the API server

        Args:
            host: Host to bind to
            port: Port to bind to
            debug: Enable debug mode
        """
        print(f"Starting Governance API Server on {host}:{port}")
        print(f"Governance directory: {self.governance_dir}")
        print(f"API endpoints available at http://{host}:{port}/api/")
        print()

        self.app.run(host=host, port=port, debug=debug)


def main():
    """Main entry point"""
    import sys

    if len(sys.argv) < 2:
        print("Usage: python -m governance.api.server <governance-repo-path> [port]")
        sys.exit(1)

    governance_dir = sys.argv[1]
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 5000

    # Create and run server
    server = GovernanceAPIServer(governance_dir)
    server.run(port=port)


if __name__ == "__main__":
    main()

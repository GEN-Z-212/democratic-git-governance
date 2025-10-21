"""
Command Line Interface

Provides commands for:
- Submitting proposals
- Casting votes
- Querying voting power
- Checking proposal status
- Running a gossip node
"""

import click
import json
from pathlib import Path
from datetime import datetime
from typing import Optional

from ..gossip.node import GossipNode
from ..crypto.identity import IdentityManager, ContributorIdentity
from ..reputation.calculator import ContributionStats, ActivityMetrics, BehaviorMetrics
from ..core.models import Contributor


@click.group()
@click.option('--governance-dir', default='.', help='Path to governance repository')
@click.pass_context
def cli(ctx, governance_dir):
    """Democratic Git Governance - CLI Tool"""
    ctx.ensure_object(dict)
    ctx.obj['GOVERNANCE_DIR'] = Path(governance_dir).resolve()


@cli.command()
@click.pass_context
def init(ctx):
    """Initialize a new governance repository"""
    gov_dir = ctx.obj['GOVERNANCE_DIR']

    click.echo(f"Initializing governance repository at: {gov_dir}")

    # Check if already initialized
    if (gov_dir / ".governance").exists():
        click.echo("⚠ Governance repository already initialized")
        return

    click.echo("✗ This command is not yet implemented")
    click.echo("Please manually copy the .governance directory from the template")


@cli.command()
@click.argument('fingerprint')
@click.option('--name', help='Display name (optional)')
@click.pass_context
def register(ctx, fingerprint, name):
    """Register a new contributor with their GPG key"""
    gov_dir = ctx.obj['GOVERNANCE_DIR']

    try:
        node = GossipNode(str(gov_dir))

        success, message, contributor = node.registration_manager.register_contributor(
            fingerprint=fingerprint,
            name=name
        )

        if success:
            click.echo(f"✓ {message}")
        else:
            click.echo(f"✗ {message}")

    except Exception as e:
        click.echo(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()


@cli.command()
@click.option('--title', prompt='Proposal title', help='Title of the proposal')
@click.option('--description', prompt='Description', help='Detailed description')
@click.option('--branch', prompt='Git branch', help='Git branch with changes')
@click.option('--type', default='standard', type=click.Choice(['standard', 'security', 'governance', 'emergency']))
@click.option('--fingerprint', prompt='Your GPG fingerprint', help='Your GPG key fingerprint')
@click.pass_context
def propose(ctx, title, description, branch, type, fingerprint):
    """Submit a new proposal"""
    gov_dir = ctx.obj['GOVERNANCE_DIR']

    click.echo(f"\nCreating proposal...")
    click.echo(f"  Title: {title}")
    click.echo(f"  Branch: {branch}")
    click.echo(f"  Type: {type}")
    click.echo()

    try:
        # Initialize node
        node = GossipNode(str(gov_dir))

        # Get contributor
        contributor = node.get_contributor(fingerprint)
        if not contributor:
            click.echo(f"✗ Contributor {fingerprint} not found")
            click.echo("You must have merged contributions before submitting proposals")
            return

        # Create proposal
        success, message, proposal = node.voting_manager.create_proposal(
            author=contributor,
            title=title,
            description=description,
            git_branch=branch,
            proposal_type=type
        )

        if success:
            click.echo(f"✓ {message}")
            click.echo(f"\nProposal ID: {proposal.id}")
            click.echo(f"Voting period: {proposal.period_end - proposal.period_start} seconds")
            click.echo(f"Approval threshold: {proposal.approval_threshold * 100}%")
        else:
            click.echo(f"✗ {message}")

    except Exception as e:
        click.echo(f"✗ Error: {e}")


@cli.command()
@click.argument('proposal_id')
@click.option('--approve', 'vote_value', flag_value=1, help='Vote to approve')
@click.option('--reject', 'vote_value', flag_value=-1, help='Vote to reject')
@click.option('--fingerprint', prompt='Your GPG fingerprint', help='Your GPG key fingerprint')
@click.option('--passphrase', default=None, help='GPG key passphrase (optional)')
@click.pass_context
def vote(ctx, proposal_id, vote_value, fingerprint, passphrase):
    """Cast a vote on a proposal"""
    gov_dir = ctx.obj['GOVERNANCE_DIR']

    if vote_value is None:
        click.echo("✗ Must specify either --approve or --reject")
        return

    vote_text = "APPROVE" if vote_value > 0 else "REJECT"
    click.echo(f"\nCasting vote: {vote_text}")
    click.echo(f"Proposal: {proposal_id}")
    click.echo()

    try:
        # Initialize node
        node = GossipNode(str(gov_dir))

        # Get contributor
        contributor = node.get_contributor(fingerprint)
        if not contributor:
            click.echo(f"✗ Contributor {fingerprint} not found")
            click.echo(f"   Register first with: gov register {fingerprint}")
            return

        # Cast vote (with real-time reputation calculation)
        success, message, vote_obj = node.voting_manager.cast_vote(
            proposal_id=proposal_id,
            voter=contributor,
            vote_value=vote_value,
            passphrase=passphrase,
            reputation_calculator=node.reputation_calculator
        )

        if success:
            click.echo(f"✓ {message}")
            click.echo(f"\nYour voting power: {vote_obj.effective_power:.2f}")
        else:
            click.echo(f"✗ {message}")

    except Exception as e:
        click.echo(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()


@cli.command()
@click.argument('proposal_id')
@click.pass_context
def status(ctx, proposal_id):
    """Check proposal status"""
    gov_dir = ctx.obj['GOVERNANCE_DIR']

    try:
        node = GossipNode(str(gov_dir))

        proposal = node.voting_manager.get_proposal(proposal_id)
        if not proposal:
            click.echo(f"✗ Proposal {proposal_id} not found")
            return

        summary = node.voting_manager.get_proposal_summary(proposal)

        click.echo(f"\nProposal: {proposal_id}")
        click.echo(f"Title: {proposal.title}")
        click.echo(f"Status: {proposal.status}")
        click.echo(f"\nVoting:")
        click.echo(f"  For: {summary['votes_for']:.2f}")
        click.echo(f"  Against: {summary['votes_against']:.2f}")
        click.echo(f"  Approval rate: {summary['approval_rate']*100:.1f}%")
        click.echo(f"  Threshold: {summary['approval_threshold']*100:.1f}%")
        click.echo(f"  Unique voters: {summary['unique_voters']}")

        if proposal.status == "voting":
            click.echo(f"\nTime remaining: {summary['time_remaining_hours']:.1f} hours")
            if summary['passing']:
                click.echo("Currently: ✓ PASSING")
            else:
                click.echo("Currently: ✗ NOT PASSING")

    except Exception as e:
        click.echo(f"✗ Error: {e}")


@cli.command()
@click.argument('fingerprint')
@click.pass_context
def power(ctx, fingerprint):
    """Check voting power for a contributor"""
    gov_dir = ctx.obj['GOVERNANCE_DIR']

    try:
        node = GossipNode(str(gov_dir))

        contributor = node.get_contributor(fingerprint)
        if not contributor:
            click.echo(f"✗ Contributor {fingerprint} not found")
            return

        scores = contributor.computed_scores

        click.echo(f"\nContributor: {fingerprint}")
        click.echo(f"\nVoting Power: {scores.get('current_voting_power', 0):.2f}")
        click.echo(f"\nBreakdown:")
        click.echo(f"  Accepted Work: {scores.get('accepted_work_score', 0):.2f}")
        click.echo(f"  Trust Score: {scores.get('trust_score', 1.0):.2f}x")
        click.echo(f"  Decay Factor: {scores.get('decay_factor', 1.0):.2f}x")

        if scores.get('newbie_multiplier', 1.0) < 1.0:
            click.echo(f"  Newbie Multiplier: {scores.get('newbie_multiplier', 1.0):.2f}x")

        click.echo(f"\nContributions:")
        click.echo(f"  Merged PRs: {contributor.contributions.merged_prs_count}")
        click.echo(f"  Reviews: {contributor.contributions.reviews_on_merged_prs}")
        click.echo(f"  Bug reports: {contributor.contributions.valid_bug_reports}")

    except Exception as e:
        click.echo(f"✗ Error: {e}")


@cli.command()
@click.pass_context
def list_proposals(ctx):
    """List all active proposals"""
    gov_dir = ctx.obj['GOVERNANCE_DIR']

    try:
        node = GossipNode(str(gov_dir))

        proposals = node.voting_manager.list_active_proposals()

        if not proposals:
            click.echo("No active proposals")
            return

        click.echo(f"\nActive Proposals ({len(proposals)}):\n")

        for proposal in proposals:
            summary = node.voting_manager.get_proposal_summary(proposal)

            click.echo(f"  {proposal.id}")
            click.echo(f"    {proposal.title}")
            click.echo(f"    Approval: {summary['approval_rate']*100:.1f}% ({summary['votes_for']:.0f} for, {summary['votes_against']:.0f} against)")
            click.echo(f"    Time remaining: {summary['time_remaining_hours']:.1f} hours")
            click.echo()

    except Exception as e:
        click.echo(f"✗ Error: {e}")


@cli.command()
@click.option('--interval', default=30, help='Sync interval in seconds')
@click.pass_context
def node(ctx, interval):
    """Run a gossip node"""
    gov_dir = ctx.obj['GOVERNANCE_DIR']

    try:
        node = GossipNode(str(gov_dir))
        node.run(interval_seconds=interval)
    except KeyboardInterrupt:
        click.echo("\n\nShutting down node...")
    except Exception as e:
        click.echo(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()


@cli.command()
@click.pass_context
def state(ctx):
    """Show current system state"""
    gov_dir = ctx.obj['GOVERNANCE_DIR']

    try:
        node = GossipNode(str(gov_dir))

        # Load current state
        node._load_contributors()

        state = node.get_system_state()

        click.echo(f"\nSystem State:")
        click.echo(f"  State Hash: {state['state_hash'][:16]}...")
        click.echo(f"  Total Contributors: {state['total_contributors']}")
        click.echo(f"  Total Voting Power: {state['total_voting_power']:.2f}")
        click.echo(f"  Active Proposals: {state['active_proposals']}")

    except Exception as e:
        click.echo(f"✗ Error: {e}")


def main():
    """Entry point for CLI"""
    cli(obj={})


if __name__ == '__main__':
    main()

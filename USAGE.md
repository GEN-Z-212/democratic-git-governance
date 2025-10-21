# Usage Guide

Practical guide for using Democratic Git Governance in your daily workflow.

## Table of Contents

1. [Getting Started](#getting-started)
2. [Registering Contributors](#registering-contributors)
3. [Making Contributions](#making-contributions)
4. [Creating Proposals](#creating-proposals)
5. [Voting on Proposals](#voting-on-proposals)
6. [Checking Status](#checking-status)
7. [Common Workflows](#common-workflows)
8. [Best Practices](#best-practices)
9. [Troubleshooting](#troubleshooting)

---

## Getting Started

### Prerequisites

Before using the system, ensure you have:

- ✅ Completed [SETUP.md](SETUP.md) installation
- ✅ Generated a GPG key
- ✅ Configured Git to sign commits
- ✅ At least one gossip node running

### Check Your Environment

```bash
# Verify GPG is working
gpg --list-secret-keys --keyid-format=long

# Verify Git is configured for signing
git config user.signingkey

# Verify governance system is installed
python -c "import governance; print('Ready!')"
```

---

## Registering Contributors

### Understanding Registration

Registration proves you own a GPG key and creates your contributor identity. This is a **one-time process** per contributor.

### Step 1: Generate Challenge

```bash
# Generate challenge for your GPG key
python -m governance.cli.commands challenge <YOUR_GPG_FINGERPRINT>

# Example:
python -m governance.cli.commands challenge 1234567890ABCDEF1234567890ABCDEF12345678
```

**Output**:
```json
{
  "challenge": "I own the GPG key for Democratic Git Governance",
  "fingerprint": "1234567890ABCDEF1234567890ABCDEF12345678",
  "token": "a1b2c3d4e5f6...",
  "timestamp": 1234567890,
  "expires": 1234568490
}
```

**This challenge will be saved** to `.challenges/YOUR_FINGERPRINT.json`. You have **10 minutes** to sign it.

### Step 2: Sign the Challenge

```bash
# Copy the challenge JSON to a file
python -m governance.cli.commands challenge YOUR_FINGERPRINT > challenge.json

# Sign it with your GPG key
gpg --clearsign --default-key YOUR_FINGERPRINT challenge.json

# This creates challenge.json.asc with your signature
```

**Output** (`challenge.json.asc`):
```
-----BEGIN PGP SIGNED MESSAGE-----
Hash: SHA512

{"challenge":"I own the GPG key...","fingerprint":"...","token":"..."}
-----BEGIN PGP SIGNATURE-----

iQIzBAEBCgAdFiEE...
...signature data...
-----END PGP SIGNATURE-----
```

### Step 3: Submit Signed Challenge

```bash
# Submit the signed challenge
python -m governance.cli.commands verify-challenge YOUR_FINGERPRINT challenge.json.asc

# Output:
# ✓ Challenge verified successfully
# ✓ You own this GPG key
```

### Step 4: Complete Registration

```bash
# Register as contributor
python -m governance.cli.commands register-contributor \
  --fingerprint YOUR_FINGERPRINT \
  --name "Your Name"

# Output:
# ✓ Registered contributor: Your Name
# Fingerprint: 1234567890ABCDEF1234567890ABCDEF12345678
# Voting power: 0 (make contributions to gain voting power)
```

**Your contributor file** is created at `contributors/YOUR_FINGERPRINT.json`.

### Step 5: Commit Registration

```bash
# Add and commit (GPG-signed)
git add contributors/YOUR_FINGERPRINT.json
git commit -S -m "Register contributor: Your Name"
git push origin main
```

**Done!** You're now a registered contributor.

---

## Making Contributions

### Types of Contributions

All contributions must be **merged to the main branch** to count toward voting power:

1. **Code changes** (new features, bug fixes)
2. **Tests** (unit tests, integration tests)
3. **Documentation** (README, guides, API docs)
4. **Code reviews** (substantive feedback on PRs)
5. **Bug reports** (confirmed and actionable)

### Contribution Workflow

#### 1. Create a Feature Branch

```bash
# Create and checkout feature branch
git checkout -b feature/add-dark-mode

# Make your changes
# ...edit files...

# Add files
git add .

# Commit with GPG signature (automatic if configured)
git commit -m "Add dark mode toggle to settings

- Add toggle component
- Implement theme context
- Update CSS variables
- Add tests for theme switching"

# Verify commit is signed
git log --show-signature -1

# Push to remote
git push origin feature/add-dark-mode
```

#### 2. Create Pull Request

On GitHub/GitLab:

1. Click "New Pull Request"
2. Select `feature/add-dark-mode` → `main`
3. Fill in description:
   ```markdown
   ## Summary
   Adds dark mode toggle to application settings.

   ## Changes
   - New toggle component in Settings page
   - Theme context for state management
   - CSS variables for dark theme
   - Tests for theme switching

   ## Testing
   - [ ] Toggle works in Settings
   - [ ] Theme persists on page reload
   - [ ] All components render correctly in dark mode

   ## Screenshots
   [Add screenshots if applicable]
   ```
4. Submit PR

#### 3. Get Reviews

**For the PR to count toward voting power**, it needs:
- ✅ At least 1 approval from another contributor
- ✅ All CI/CD tests passing
- ✅ No unresolved comments

**Respond to feedback**:
```bash
# Make requested changes
# ...edit files...

git add .
git commit -S -m "Address review feedback: improve contrast in dark mode"
git push origin feature/add-dark-mode
```

#### 4. Merge to Main

Once approved:

```bash
# Via GitHub/GitLab: Click "Merge Pull Request"
# OR locally:
git checkout main
git pull origin main
git merge --no-ff feature/add-dark-mode
git push origin main
```

**IMPORTANT**: The merge commit must be GPG-signed and attributed to your key.

#### 5. Verify Contribution

After the next node sync (runs every 30 seconds by default):

```bash
# Check your updated voting power
python -m governance.cli.commands my-power

# Output:
# Your Voting Power: 125.3
#
# Breakdown:
#   Accepted Work: 135 points
#   Quality Multiplier: 1.0
#   Trust Score: 1.0
#   Decay Factor: 0.93 (68 days since last contribution)
#
# Recent contributions:
#   - Merged PR: Add dark mode toggle (+10 base, +2.5 lines)
```

---

## Creating Proposals

### What Can You Propose?

Proposals are used for:
- **Feature additions** (new functionality)
- **Major refactoring** (architectural changes)
- **Security updates** (critical security fixes)
- **Governance changes** (changing rules in config.json)
- **Budget allocation** (if applicable to your project)

### Proposal Requirements

To create a proposal, you must have:
- ✅ Voting power > 0 (at least one merged contribution)
- ✅ GPG key registered

### Step 1: Create Feature Branch

```bash
# Create branch for the proposed change
git checkout -b proposal/implement-oauth

# Make your changes (optional: can be placeholder)
# ...implement OAuth...

# Commit changes
git add .
git commit -S -m "Implement OAuth 2.0 authentication"
git push origin proposal/implement-oauth
```

### Step 2: Create Proposal

```bash
# Create proposal for the branch
python -m governance.cli.commands create-proposal \
  --title "Implement OAuth 2.0 Authentication" \
  --description "Add OAuth 2.0 support for GitHub, Google, and Microsoft authentication." \
  --branch proposal/implement-oauth \
  --duration-days 7 \
  --threshold 0.66

# Output:
# ✓ Proposal created: proposal-2024-10-18-abc123
# Voting period: 7 days
# Approval threshold: 66%
# Your voting power: 125.3
```

**Options explained**:
- `--title`: Short descriptive title
- `--description`: Detailed explanation (supports Markdown)
- `--branch`: Git branch with proposed changes
- `--duration-days`: Voting period (3-30 days, default: 7)
- `--threshold`: Approval percentage needed (0.5-0.9, default: 0.66)

### Step 3: Proposal is Created

The proposal file is created at:
```
proposals/active/2024-10/proposal-2024-10-18-abc123.json
```

**Commit and push**:
```bash
git add proposals/active/
git commit -S -m "Create proposal: Implement OAuth 2.0 Authentication"
git push origin main
```

### Step 4: Promote Your Proposal

Share the proposal with your community:

```markdown
🗳️ **New Governance Proposal**

**Title**: Implement OAuth 2.0 Authentication
**ID**: proposal-2024-10-18-abc123
**Voting Period**: 7 days (ends 2024-10-25)
**Threshold**: 66% approval

**Summary**: Add OAuth 2.0 support for GitHub, Google, and Microsoft.

**Review Branch**: `proposal/implement-oauth`

**Vote**:
```bash
python -m governance.cli.commands vote proposal-2024-10-18-abc123 --approve
# OR
python -m governance.cli.commands vote proposal-2024-10-18-abc123 --reject
```

**Discussion**: [Link to discussion thread]
```

---

## Voting on Proposals

### Listing Active Proposals

```bash
# List all active proposals
python -m governance.cli.commands list-proposals

# Output:
# Active Proposals (3):
#
# 1. proposal-2024-10-18-abc123
#    Title: Implement OAuth 2.0 Authentication
#    Author: Alice Smith (ABC123...)
#    Status: active
#    Voting ends: 2024-10-25 14:30:00 UTC
#    Current tally: 450 FOR / 120 AGAINST (78% approval)
#    Threshold: 66%
#
# 2. proposal-2024-10-17-def456
#    Title: Refactor API endpoints
#    ...
```

### View Proposal Details

```bash
# Get detailed information
python -m governance.cli.commands show-proposal proposal-2024-10-18-abc123

# Output:
# Proposal: proposal-2024-10-18-abc123
# Title: Implement OAuth 2.0 Authentication
#
# Author: Alice Smith
# Fingerprint: ABC123...
# Branch: proposal/implement-oauth
# Created: 2024-10-18 14:30:00 UTC
#
# Description:
# Add OAuth 2.0 support for GitHub, Google, and Microsoft authentication.
# This will allow users to sign in using their existing accounts...
#
# Voting Period: 7 days
# Ends: 2024-10-25 14:30:00 UTC
# Threshold: 66%
#
# Current Tally:
#   Votes FOR: 450.0 (78%)
#   Votes AGAINST: 120.0 (22%)
#   Total power cast: 570.0
#   Unique voters: 12
#
# Status: Needs 66% to pass. Currently passing ✓
```

### Review Proposed Changes

```bash
# Checkout the proposal branch
git fetch origin
git checkout proposal/implement-oauth

# Review the code
git diff main...proposal/implement-oauth

# Run tests
pytest

# Review files changed
git log main..proposal/implement-oauth --oneline
```

### Cast Your Vote

#### Vote to Approve

```bash
python -m governance.cli.commands vote proposal-2024-10-18-abc123 --approve

# Output:
# Your current voting power: 125.3
#
# Voting on: proposal-2024-10-18-abc123
# Your vote: APPROVE
# Effective power: 125.3
#
# Vote breakdown:
#   Accepted work: 135.0
#   Trust score: 1.0
#   Decay factor: 0.93
#
# ✓ Vote recorded and signed
# ✓ Vote saved to votes/proposal-2024-10-18-abc123/vote-YOUR_FINGERPRINT.json
```

#### Vote to Reject

```bash
python -m governance.cli.commands vote proposal-2024-10-18-abc123 --reject

# Output:
# Your vote: REJECT
# (rest same as above)
```

### Vote is Committed

```bash
# The vote file is created at:
# votes/proposal-2024-10-18-abc123/vote-YOUR_FINGERPRINT.json

# Commit and push
git add votes/
git commit -S -m "Vote on proposal: Implement OAuth 2.0 Authentication"
git push origin main
```

### Check Vote Status

```bash
# Verify your vote was recorded
python -m governance.cli.commands my-votes

# Output:
# Your Votes (3):
#
# 1. proposal-2024-10-18-abc123: APPROVE (125.3 power)
#    Status: Active, currently passing
#
# 2. proposal-2024-10-17-def456: REJECT (125.3 power)
#    Status: Completed, passed
#
# 3. proposal-2024-10-16-ghi789: APPROVE (118.5 power)
#    Status: Completed, rejected
```

---

## Checking Status

### Your Voting Power

```bash
# Check your current voting power
python -m governance.cli.commands my-power

# Output:
# Your Voting Power: 125.3
#
# Breakdown:
#   Accepted Work: 135.0 points
#     - 8 merged PRs (80 points)
#     - 1200 lines of code (12 points)
#     - 6 PRs with tests (30 points)
#     - 10 code reviews (20 points)
#
#   Quality Multiplier: 1.0
#     - 0 reverted PRs
#     - 0 breaking changes
#
#   Trust Score: 1.0
#     - No red flags detected
#     - Vote/contribution ratio: 3.75 (normal)
#
#   Decay Factor: 0.93
#     - Last contribution: 68 days ago
#     - Grace period: 60 days
#     - Decay: 0.07 per day after grace period
#
# To increase voting power:
#   - Merge more PRs (+10 points each)
#   - Add tests to PRs (+5 points)
#   - Write documentation (+7 points per commit)
#   - Review other PRs (+5 points base)
#
# To restore decay factor:
#   - Make any new contribution (resets to 1.0)
```

### System Status

```bash
# Check governance system status
python -m governance.cli.commands status

# Output:
# Governance System Status
#
# Contributors: 42 total, 28 active
# Total Voting Power: 8,450.3
#
# Proposals:
#   Active: 3
#   Completed: 127
#   Rejected: 18
#
# Gossip Nodes:
#   Online: 3/3
#   Consensus: ✓ Achieved
#   Last sync: 5 seconds ago
#
# Git Mirrors:
#   primary (github): ✓ Reachable
#   secondary (gitlab): ✓ Reachable
#   tertiary (self-hosted): ✓ Reachable
#   Divergence: None
#
# State Hash: a1b2c3d4e5f6...
#   All nodes agree ✓
```

### Contributor Leaderboard

```bash
# See top contributors
python -m governance.cli.commands leaderboard

# Output:
# Top Contributors by Voting Power:
#
# Rank | Name              | Voting Power | Contributions
# -----|-------------------|--------------|---------------
#  1   | Alice Smith       | 1,250.3      | 85 PRs
#  2   | Bob Johnson       | 890.5        | 62 PRs
#  3   | Carol Williams    | 720.1        | 51 PRs
#  4   | David Brown       | 650.8        | 48 PRs
#  5   | Eve Davis         | 580.2        | 42 PRs
#  ...
```

---

## Common Workflows

### Workflow 1: Submit and Merge a Feature

```bash
# 1. Create feature branch
git checkout -b feature/add-notifications
# ...make changes...
git add .
git commit -S -m "Add email notification system"
git push origin feature/add-notifications

# 2. Create pull request (on GitHub/GitLab)
# Get reviews and approvals

# 3. Merge to main
# (via GitHub/GitLab UI or locally)

# 4. Check updated voting power (after next node sync)
python -m governance.cli.commands my-power
# Output: Voting power increased from 125.3 to 140.5
```

### Workflow 2: Propose and Vote on Governance Change

```bash
# 1. Create proposal
python -m governance.cli.commands create-proposal \
  --title "Increase approval threshold for security changes to 80%" \
  --description "Current 75% threshold is too low for security-critical changes." \
  --branch main \
  --duration-days 14 \
  --threshold 0.80

# 2. Announce proposal to community
# (post on forum, Slack, etc.)

# 3. Community discusses and votes
# (over 14-day period)

# 4. Check proposal status
python -m governance.cli.commands show-proposal proposal-2024-10-18-xyz123

# 5. If passed, update config
# (manually edit .governance/config.json)
git add .governance/config.json
git commit -S -m "Update security change threshold to 80% per proposal-2024-10-18-xyz123"
git push origin main
```

### Workflow 3: Emergency Bug Fix

```bash
# 1. Create urgent fix
git checkout -b hotfix/security-vulnerability
# ...fix critical bug...
git add .
git commit -S -m "SECURITY: Fix SQL injection vulnerability in login"
git push origin hotfix/security-vulnerability

# 2. Create emergency proposal (50% threshold, 3-day period)
python -m governance.cli.commands create-proposal \
  --title "URGENT: Fix SQL injection vulnerability" \
  --description "Critical security fix for CVE-2024-XXXXX" \
  --branch hotfix/security-vulnerability \
  --duration-days 3 \
  --threshold 0.50

# 3. Fast-track voting (notify all contributors immediately)

# 4. If 30%+ opposition in 6 hours, emergency brake activates
# (proposal paused for manual review)

# 5. Once passed, merge immediately
git checkout main
git merge hotfix/security-vulnerability
git push origin main
```

### Workflow 4: Monthly Contributor Sync

```bash
# Run monthly health check

# 1. Check system status
python -m governance.cli.commands status

# 2. Review active proposals
python -m governance.cli.commands list-proposals

# 3. Vote on pending proposals
python -m governance.cli.commands vote proposal-xyz --approve

# 4. Check your voting power
python -m governance.cli.commands my-power

# 5. Make a small contribution if decaying
# (to reset decay factor to 1.0)
```

---

## Best Practices

### For Contributors

1. **Sign All Commits**
   ```bash
   git config commit.gpgsign true
   ```

2. **Write Quality PRs**
   - Minimum 50 lines for full points
   - Include tests (+5 points)
   - Add documentation if needed (+7 points)
   - Respond to review feedback

3. **Stay Active**
   - Contribute at least once every 60 days (avoid decay)
   - Review others' PRs (+5 points per review)
   - Participate in governance discussions

4. **Build Trust**
   - Avoid spamming tiny PRs
   - Don't vote on everything (keep vote/contribution ratio < 5)
   - Collaborate with diverse contributors
   - Maintain consistent quality (avoid reverts)

### For Proposal Authors

1. **Prepare Thoroughly**
   - Implement changes in a branch first
   - Write comprehensive description
   - Address common concerns proactively

2. **Choose Appropriate Parameters**
   - Small changes: 3-7 days, 60% threshold
   - Medium changes: 7-14 days, 66% threshold
   - Large changes: 14-30 days, 75% threshold
   - Governance changes: 14-30 days, 80% threshold

3. **Engage Community**
   - Announce proposal widely
   - Respond to questions
   - Be open to amendments
   - Build consensus before proposing

4. **Be Patient**
   - Respect voting periods
   - Don't rush proposals
   - If emergency brake triggers, address concerns

### For Voters

1. **Review Carefully**
   - Check out the branch
   - Run tests
   - Read code changes
   - Consider long-term implications

2. **Vote Honestly**
   - Vote based on merit, not relationships
   - Explain your reasoning (optional but helpful)
   - Don't vote on everything (vote spam penalty)

3. **Participate Regularly**
   - Check active proposals weekly
   - Vote on issues you understand
   - Abstain if you lack context

---

## Troubleshooting

### "You have not registered as a contributor"

```bash
# Register first
python -m governance.cli.commands challenge YOUR_FINGERPRINT
gpg --clearsign --default-key YOUR_FINGERPRINT challenge.json
python -m governance.cli.commands verify-challenge YOUR_FINGERPRINT challenge.json.asc
python -m governance.cli.commands register-contributor --fingerprint YOUR_FINGERPRINT
```

### "Voting power is 0"

**Cause**: You haven't made any merged contributions yet.

**Solution**: Make a contribution and get it merged to main.

```bash
# Make a contribution
git checkout -b feature/my-first-contribution
# ...make changes...
git commit -S -m "Add feature"
git push origin feature/my-first-contribution
# Create PR, get approval, merge
```

### "You have already voted on this proposal"

**Cause**: You can only vote once per proposal.

**Solution**: If you want to change your vote, contact governance administrators (votes are immutable by design).

### "Signature verification failed"

```bash
# Check GPG key is configured
git config user.signingkey

# Verify GPG key exists
gpg --list-secret-keys

# Test signing
echo "test" | gpg --clearsign

# Re-configure Git
git config --global user.signingkey YOUR_FINGERPRINT
```

### "Node consensus failure"

**Cause**: Nodes disagree on state (mirror divergence or Byzantine node).

**Check**:
```bash
python -m governance.cli.commands status

# Output:
# Gossip Nodes:
#   Online: 2/3
#   Consensus: ✗ Failed (need 2/3)
#   Divergent nodes: node-3
```

**Solution**: Wait for nodes to sync, or investigate divergent node.

### "Proposal expired without resolution"

**Cause**: Voting period ended without reaching threshold.

**Outcome**: Proposal is automatically rejected (moved to `proposals/rejected/`).

**Next Steps**: If still relevant, create a new proposal with more time or lower threshold.

---

## Advanced Usage

### Custom Voting Scripts

Create scripts for bulk operations:

```bash
#!/bin/bash
# vote-on-all-security.sh - Auto-approve all security proposals

for proposal in $(python -m governance.cli.commands list-proposals --filter security); do
  echo "Voting on $proposal..."
  python -m governance.cli.commands vote $proposal --approve
done
```

### Monitoring Alerts

Set up alerts for important events:

```bash
#!/bin/bash
# check-proposals.sh - Alert on new proposals

NEW_PROPOSALS=$(python -m governance.cli.commands list-proposals --created-since yesterday)

if [ -n "$NEW_PROPOSALS" ]; then
  echo "New proposals detected!" | mail -s "Governance Alert" your-email@example.com
fi
```

### Integration with CI/CD

Add governance checks to your pipeline:

```yaml
# .github/workflows/governance.yml
name: Governance Check

on: [pull_request]

jobs:
  check-signatures:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      - name: Verify all commits are signed
        run: |
          for commit in $(git rev-list ${{ github.event.pull_request.base.sha }}..${{ github.sha }}); do
            git verify-commit $commit || exit 1
          done
```

---

## Getting Help

- **Documentation**:
  - [SETUP.md](SETUP.md) - Installation guide
  - [VOTING_POWER.md](VOTING_POWER.md) - How voting power is calculated
  - [README.md](README.md) - Project overview

- **Support**:
  - GitHub Issues: [Report bugs](https://github.com/your-org/democratic-git-governance/issues)
  - Community Forum: [Ask questions](https://forum.your-domain.org)
  - Email: governance@your-domain.org

---

**Happy governing!** 🗳️

Remember: **Your contributions earn you influence. Use it wisely.**

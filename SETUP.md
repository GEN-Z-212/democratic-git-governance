# Setup Guide

Complete installation and configuration guide for Democratic Git Governance.

## Table of Contents

1. [System Requirements](#system-requirements)
2. [Installation](#installation)
3. [GPG Key Setup](#gpg-key-setup)
4. [Repository Initialization](#repository-initialization)
5. [Configuration](#configuration)
6. [Running Nodes](#running-nodes)
7. [Production Deployment](#production-deployment)
8. [Troubleshooting](#troubleshooting)

---

## System Requirements

### Minimum Requirements

- **Operating System**: Linux, macOS, or Windows (WSL)
- **Python**: 3.9 or higher
- **Git**: 2.0 or higher
- **GPG**: 2.0 or higher
- **Memory**: 512 MB RAM
- **Storage**: 1 GB (for repository and state data)

### Recommended for Production

- **Operating System**: Linux (Ubuntu 20.04+ or Debian 11+)
- **Python**: 3.11+
- **Memory**: 2 GB RAM
- **Storage**: 10 GB SSD
- **Network**: Stable internet connection
- **IPFS**: Optional but recommended for immutable backups

### Optional Components

- **IPFS**: For content-addressed backup storage
- **Prometheus**: For monitoring and metrics
- **Nginx**: For API reverse proxy (production)

---

## Installation

### 1. Install System Dependencies

#### Ubuntu/Debian

```bash
# Update package list
sudo apt update

# Install Python, Git, GPG
sudo apt install -y python3 python3-pip git gnupg

# Optional: Install IPFS
wget https://dist.ipfs.tech/kubo/v0.24.0/kubo_v0.24.0_linux-amd64.tar.gz
tar -xvzf kubo_v0.24.0_linux-amd64.tar.gz
cd kubo
sudo bash install.sh
```

#### macOS

```bash
# Install Homebrew if not already installed
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Install dependencies
brew install python git gnupg

# Optional: Install IPFS
brew install ipfs
```

#### Windows (WSL)

```bash
# Install WSL2 first (PowerShell as Administrator):
wsl --install

# Then in WSL terminal:
sudo apt update
sudo apt install -y python3 python3-pip git gnupg
```

### 2. Clone Repository

```bash
# Clone the governance repository
git clone https://github.com/your-org/democratic-git-governance.git
cd democratic-git-governance
```

### 3. Create Virtual Environment

```bash
# Create virtual environment
python3 -m venv venv

# Activate virtual environment
source venv/bin/activate  # Linux/macOS
# OR
venv\Scripts\activate  # Windows
```

### 4. Install Python Dependencies

```bash
# Install required packages
pip install -r requirements.txt

# Verify installation
python -c "import governance; print('Installation successful!')"
```

---

## GPG Key Setup

### Why GPG?

Every action in Democratic Git Governance requires a GPG signature:
- **Commits** must be GPG-signed
- **Votes** must be GPG-signed
- **Proposals** must be GPG-signed

This ensures cryptographic proof of authorship and prevents forgery.

### Generate a New GPG Key

```bash
# Generate GPG key (interactive)
gpg --full-generate-key

# Choose options:
# - Kind: (1) RSA and RSA
# - Keysize: 4096 bits (recommended for security)
# - Expiration: 0 (does not expire) or set expiry date
# - Name: Your real name
# - Email: your-email@example.com
# - Passphrase: Strong passphrase (REQUIRED)
```

### List Your GPG Keys

```bash
# List all GPG keys
gpg --list-secret-keys --keyid-format=long

# Output example:
# sec   rsa4096/ABCD1234ABCD1234 2024-01-01 [SC]
#       1234567890ABCDEF1234567890ABCDEF12345678  ← This is your fingerprint
# uid   [ultimate] Your Name <your-email@example.com>
```

### Export Your Public Key

```bash
# Export public key (share this with others)
gpg --armor --export YOUR_FINGERPRINT > my-public-key.asc

# Example:
gpg --armor --export 1234567890ABCDEF1234567890ABCDEF12345678 > my-public-key.asc
```

### Configure Git to Sign Commits

```bash
# Set your GPG key for Git
git config --global user.signingkey YOUR_FINGERPRINT

# Enable automatic commit signing
git config --global commit.gpgsign true

# Set your name and email (must match GPG key)
git config --global user.name "Your Name"
git config --global user.email "your-email@example.com"
```

### Test GPG Signing

```bash
# Test signing a message
echo "test" | gpg --clearsign

# You should see:
# -----BEGIN PGP SIGNED MESSAGE-----
# Hash: SHA512
#
# test
# -----BEGIN PGP SIGNATURE-----
# ...
# -----END PGP SIGNATURE-----
```

---

## Repository Initialization

### 1. Initialize Git Repository

```bash
# Navigate to governance directory
cd democratic-git-governance

# Initialize Git repository
git init

# Add all files
git add .

# Create initial commit (GPG-signed)
git commit -S -m "Initialize Democratic Git Governance"

# Verify commit is signed
git log --show-signature -1
```

### 2. Create Directory Structure

The initialization already creates:

```
democratic-git-governance/
├── .governance/           # Configuration
│   └── config.json       # Main configuration file
├── contributors/         # Registered contributors
├── proposals/           # Governance proposals
│   ├── active/         # Currently voting
│   ├── completed/      # Approved proposals
│   └── rejected/       # Rejected proposals
├── votes/              # Cast votes
├── state/              # System state snapshots
└── src/governance/     # Source code
```

### 3. Set Up Git Remotes (Mirrors)

**IMPORTANT**: For production, configure multiple mirrors for resilience.

```bash
# Add primary mirror (GitHub)
git remote add origin https://github.com/your-org/governance.git

# Add secondary mirror (GitLab)
git remote add gitlab https://gitlab.com/your-org/governance.git

# Add tertiary mirror (self-hosted)
git remote add selfhosted https://git.your-domain.org/governance.git

# Push to all mirrors
git push origin main
git push gitlab main
git push selfhosted main
```

---

## Configuration

### Edit Configuration File

Edit `.governance/config.json`:

```bash
nano .governance/config.json
```

### Key Configuration Sections

#### 1. Voting Thresholds

```json
"voting_thresholds": {
  "standard_changes": 0.60,      // 60% approval for regular changes
  "security_changes": 0.75,      // 75% for security-related changes
  "governance_changes": 0.80,    // 80% for governance rule changes
  "emergency_fixes": 0.50        // 50% for urgent bug fixes
}
```

#### 2. Proposal Periods

```json
"proposal_periods": {
  "small_changes_min_days": 3,   // Minimum 3 days for small changes
  "medium_changes_min_days": 7,  // Minimum 7 days for medium changes
  "large_changes_min_days": 14,  // Minimum 14 days for large changes
  "security_changes_min_days": 7 // Minimum 7 days for security
}
```

#### 3. Git Mirrors

**UPDATE WITH YOUR ACTUAL MIRROR URLs**:

```json
"mirrors": [
  {
    "name": "primary",
    "type": "github",
    "url": "https://github.com/your-org/governance.git",  // ← UPDATE
    "enabled": true,
    "priority": 1
  },
  {
    "name": "secondary",
    "type": "gitlab",
    "url": "https://gitlab.com/your-org/governance.git",  // ← UPDATE
    "enabled": true,
    "priority": 2
  },
  {
    "name": "tertiary",
    "type": "self-hosted",
    "url": "https://git.your-domain.org/governance.git",  // ← UPDATE
    "enabled": true,
    "priority": 3
  }
]
```

#### 4. Gossip Nodes

**UPDATE WITH YOUR ACTUAL NODE ENDPOINTS**:

```json
"gossip_nodes": [
  {
    "node_id": "node-1",
    "location": "primary",
    "endpoint": "https://node1.your-domain.org:8080",  // ← UPDATE
    "enabled": true
  },
  {
    "node_id": "node-2",
    "location": "secondary",
    "endpoint": "https://node2.your-domain.org:8080",  // ← UPDATE
    "enabled": true
  },
  {
    "node_id": "node-3",
    "location": "tertiary",
    "endpoint": "https://node3.your-domain.org:8080",  // ← UPDATE
    "enabled": true
  }
]
```

#### 5. IPFS Configuration

```json
"ipfs": {
  "enabled": true,              // Enable IPFS backups
  "gateway": "https://ipfs.io",
  "api_endpoint": "http://127.0.0.1:5001",  // Local IPFS daemon
  "pin_proposals": true,        // Pin proposals to IPFS
  "pin_votes": false           // Don't pin individual votes (too many)
}
```

### Commit Configuration

```bash
# After editing config
git add .governance/config.json
git commit -S -m "Configure governance parameters"
git push --all
```

---

## Running Nodes

### Option 1: Run Single Node (Development)

```bash
# Activate virtual environment
source venv/bin/activate

# Start gossip node
python -m governance.cli.commands start-node

# The node will:
# - Sync with Git mirrors
# - Process contributions
# - Calculate voting power
# - Verify consensus
```

### Option 2: Run Multiple Nodes (Production)

**On each server:**

```bash
# Server 1 (node-1)
export NODE_ID="node-1"
export NODE_SIGNING_KEY="YOUR_GPG_FINGERPRINT"
python -m governance.cli.commands start-node --node-id $NODE_ID --signing-key $NODE_SIGNING_KEY

# Server 2 (node-2)
export NODE_ID="node-2"
export NODE_SIGNING_KEY="YOUR_GPG_FINGERPRINT"
python -m governance.cli.commands start-node --node-id $NODE_ID --signing-key $NODE_SIGNING_KEY

# Server 3 (node-3)
export NODE_ID="node-3"
export NODE_SIGNING_KEY="YOUR_GPG_FINGERPRINT"
python -m governance.cli.commands start-node --node-id $NODE_ID --signing-key $NODE_SIGNING_KEY
```

### Start IPFS Daemon (Optional)

```bash
# Initialize IPFS (first time only)
ipfs init

# Start IPFS daemon
ipfs daemon &

# Verify IPFS is running
ipfs id
```

### Run as Systemd Service (Linux Production)

Create `/etc/systemd/system/governance-node.service`:

```ini
[Unit]
Description=Democratic Git Governance Node
After=network.target

[Service]
Type=simple
User=governance
Group=governance
WorkingDirectory=/opt/governance
ExecStart=/opt/governance/venv/bin/python -m governance.cli.commands start-node
Restart=always
RestartSec=10

Environment="NODE_ID=node-1"
Environment="NODE_SIGNING_KEY=YOUR_GPG_FINGERPRINT"

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable governance-node
sudo systemctl start governance-node
sudo systemctl status governance-node
```

---

## Production Deployment

### Pre-Deployment Checklist

- [ ] GPG keys generated for all contributors
- [ ] Git mirrors configured (minimum 3)
- [ ] Gossip nodes deployed (minimum 3, on different servers)
- [ ] IPFS daemon running (optional but recommended)
- [ ] Configuration file updated with real URLs
- [ ] Firewall rules configured
- [ ] SSL/TLS certificates installed
- [ ] Monitoring configured

### Security Hardening

#### 1. Firewall Configuration

```bash
# Allow only necessary ports
sudo ufw allow 22/tcp    # SSH
sudo ufw allow 8080/tcp  # Gossip node API
sudo ufw allow 4001/tcp  # IPFS (if used)
sudo ufw enable
```

#### 2. Enable mTLS for Peer Communication (Recommended)

Edit `.governance/config.json`:

```json
"peer_network_security": {
  "mtls_enabled": true,
  "mtls_config": {
    "cert_file": "/etc/governance/certs/node.crt",
    "key_file": "/etc/governance/certs/node.key",
    "ca_cert": "/etc/governance/certs/ca.crt",
    "verify_peer_certificates": true,
    "minimum_tls_version": "TLSv1.3"
  }
}
```

#### 3. Restrict API Access

Use nginx reverse proxy:

```nginx
# /etc/nginx/sites-available/governance-node
server {
    listen 443 ssl http2;
    server_name node1.your-domain.org;

    ssl_certificate /etc/letsencrypt/live/node1.your-domain.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/node1.your-domain.org/privkey.pem;

    # Restrict to read-only endpoints
    location /api/state {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
    }

    location /api/proposal {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
    }

    # Block write operations
    location /api/vote {
        deny all;
    }
}
```

#### 4. Regular Backups

```bash
# Backup script
#!/bin/bash
BACKUP_DIR="/backup/governance"
DATE=$(date +%Y%m%d_%H%M%S)

# Backup Git repository
git bundle create "$BACKUP_DIR/governance-$DATE.bundle" --all

# Backup state directory
tar -czf "$BACKUP_DIR/state-$DATE.tar.gz" state/

# Backup configuration
cp .governance/config.json "$BACKUP_DIR/config-$DATE.json"

# Keep only last 30 days
find "$BACKUP_DIR" -mtime +30 -delete
```

Add to crontab:

```bash
# Run daily at 2 AM
0 2 * * * /opt/governance/backup.sh
```

### Monitoring Setup

#### Prometheus Metrics (Optional)

Install Prometheus exporter:

```bash
pip install prometheus-client
```

Add to node startup:

```python
from prometheus_client import start_http_server, Counter, Gauge

# Start metrics server
start_http_server(9090)

# Define metrics
sync_duration = Gauge('governance_sync_duration_seconds', 'Time spent syncing')
total_contributors = Gauge('governance_total_contributors', 'Total contributors')
active_proposals = Gauge('governance_active_proposals', 'Active proposals')
```

### Health Checks

Create health check endpoint:

```bash
# Check node health
curl http://localhost:8080/api/health

# Expected response:
# {
#   "status": "healthy",
#   "consensus": true,
#   "last_sync": 1234567890,
#   "total_contributors": 42,
#   "active_proposals": 3
# }
```

---

## Troubleshooting

### GPG Issues

#### "gpg: signing failed: No secret key"

```bash
# List your keys
gpg --list-secret-keys --keyid-format=long

# Set the signing key
git config --global user.signingkey YOUR_FINGERPRINT
```

#### "gpg: signing failed: Inappropriate ioctl for device"

```bash
# Add to ~/.bashrc or ~/.zshrc
export GPG_TTY=$(tty)

# Reload shell
source ~/.bashrc
```

### Git Issues

#### "fatal: not a git repository"

```bash
# Initialize Git repository
git init
git add .
git commit -S -m "Initial commit"
```

#### "error: failed to push some refs"

```bash
# Pull latest changes first
git pull origin main --rebase

# Then push
git push origin main
```

### Node Sync Issues

#### "Mirror divergence detected"

This means your Git mirrors have different histories (one was force-pushed).

```bash
# Check mirror status
git remote -v

# Fetch from all mirrors
git fetch --all

# Compare branches
git log origin/main..gitlab/main
```

**Solution**: Manually reconcile mirrors or use the consensus mechanism (2/3 majority).

#### "IPFS daemon not available"

```bash
# Check if IPFS is running
ipfs id

# If not running:
ipfs daemon &

# Or disable IPFS in config
# "ipfs": { "enabled": false }
```

### Permission Issues

#### "Permission denied (publickey)"

```bash
# Generate SSH key
ssh-keygen -t ed25519 -C "your-email@example.com"

# Add to ssh-agent
eval "$(ssh-agent -s)"
ssh-add ~/.ssh/id_ed25519

# Add public key to GitHub/GitLab
cat ~/.ssh/id_ed25519.pub
```

### Performance Issues

#### Node sync taking too long

```bash
# Increase timeout in config
"mirrors": [{
  "timeout": 60  // seconds
}]

# Or run sync less frequently
# (default is every 30 seconds, increase to 300 for slower systems)
```

---

## Next Steps

After successful setup:

1. **Register Contributors**: See [USAGE.md](USAGE.md#registering-contributors)
2. **Create Proposals**: See [USAGE.md](USAGE.md#creating-proposals)
3. **Vote on Proposals**: See [USAGE.md](USAGE.md#voting)
4. **Monitor System**: Check logs and metrics regularly

---

## Getting Help

- **Documentation**: Read [USAGE.md](USAGE.md) for practical examples
- **Voting Power**: See [VOTING_POWER.md](VOTING_POWER.md) to understand weight calculation
- **Security**: Review [SECURITY.md](SECURITY.md) for security model
- **Issues**: Report bugs at [GitHub Issues](https://github.com/your-org/democratic-git-governance/issues)

---

**Your system is now ready for democratic governance!** 🎉

# Voting Power Calculation

Complete guide to how voting power (reputation weight) is calculated in Democratic Git Governance.

## Table of Contents

1. [Core Formula](#core-formula)
2. [Component 1: Accepted Work Score](#component-1-accepted-work-score)
3. [Component 2: Trust Score](#component-2-trust-score)
4. [Component 3: Decay Factor](#component-3-decay-factor)
5. [Caps and Floors](#caps-and-floors)
6. [Examples](#examples)
7. [How to Verify](#how-to-verify)
8. [Gaming Prevention](#gaming-prevention)

---

## Core Formula

```
VotingPower = {
    0                                          if merged_prs_count == 0
    AcceptedWork × TrustScore × DecayFactor   otherwise
}
```

**Key Principle**: **No merged contributions = Zero voting power**

All three components are calculated from verifiable Git history and are deterministic (same inputs always produce same outputs).

---

## Component 1: Accepted Work Score

**Purpose**: Measures quantity and quality of contributions

### Formula

```
AcceptedWork = BaseWork × QualityMultiplier

Where:
  BaseWork = Sum of contribution points
  QualityMultiplier = Quality adjustment (0.3 to 1.5)
```

### Base Work Points

| Contribution Type | Points | Conditions |
|------------------|--------|------------|
| **Merged PR (base)** | 10 | If avg lines ≥ 50 |
| **Merged PR (small)** | Proportional | (avg_lines / 50) × 10 if < 50 lines |
| **Lines of code** | 0.01 per line | Max 500 lines per PR (prevents spam) |
| **Tests added** | 5 | Per PR with tests |
| **Critical fixes** | 20 | Requires 3+ approvals |
| **Security fixes** | 30 | Requires 3+ approvals |
| **Code reviews** | 5 (base) | +2 per substantive comment |
| **Substantive comments** | 2 | Comment > 100 chars with code refs |
| **Bugs caught in review** | 15 | Per bug identified |
| **Bug reports** | 8 | Per confirmed+fixed bug |
| **Documentation** | 7 | Per commit with docs |

### Quality Multiplier Formula

```
QualityMultiplier = 1.0
  - (reverted_prs / total_prs) × 0.5          // Revert penalty
  - (breaking_changes / total_prs) × 0.3      // Breaking changes penalty
  + (security_fixes / total_prs) × 0.5        // Security bonus
  - low_quality_penalty                        // Penalty for tiny PRs

Where:
  low_quality_penalty = {
    0.5 × (1 - avg_lines/20)  if avg_lines < 20
    0                         otherwise
  }

Clamped to: [dynamic_min, 1.5]

dynamic_min = {
  0.05   if revert_rate ≥ 0.80  (80%+ PRs reverted)
  0.10   if revert_rate ≥ 0.50  (50%+ PRs reverted)
  0.30   otherwise
}
```

### Example Calculation

**Scenario**: Developer with 10 PRs
- 10 merged PRs (avg 150 lines each)
- 1500 total lines (capped at 500/PR = 5 PRs × 500)
- 5 PRs with tests
- 1 critical fix (with 3+ approvals)
- 2 PRs were reverted

```
Base Work:
  - PR base: 10 PRs × 10 points = 100
  - Lines: 10 PRs × 150 lines × 0.01 = 15 (within 500/PR cap)
  - Tests: 5 × 5 = 25
  - Critical fix: 1 × 20 = 20
  Total Base Work = 160

Quality Multiplier:
  - Base: 1.0
  - Revert penalty: -(2/10) × 0.5 = -0.1
  - No breaking changes: 0
  - No security fixes: 0
  - No low-quality penalty (150 lines avg > 20)
  Quality = 1.0 - 0.1 = 0.9

Accepted Work = 160 × 0.9 = 144 points
```

---

## Component 2: Trust Score

**Purpose**: Detect and penalize bot-like or malicious behavior

### Formula

```
TrustScore = 1.0
  × red_flag_penalties      // Multiplicative penalties
  × green_flag_bonuses      // Multiplicative bonuses

Clamped to: [0.1, 1.5]
```

### Red Flags (Penalties)

| Behavior | Threshold | Penalty | Reason |
|----------|-----------|---------|--------|
| **Vote spam (severe)** | vote/contribution ratio > 10 | ×0.5 | Voting without contributing |
| **Vote spam (moderate)** | vote/contribution ratio > 5 | ×0.7 | Excessive voting |
| **High agreement** | agreement rate > 0.95 | ×0.6 | Always agrees (bot/shill) |
| **Low agreement** | agreement rate < 0.20 | ×0.7 | Always disagrees (troll) |
| **Low activity diversity** | activity types < 2 | ×0.8 | Only does one thing |
| **High correlation (severe)** | correlation > 0.90 | ×0.2 | Coordinated with others |
| **High correlation (moderate)** | correlation > 0.85 | ×0.5 | Suspicious coordination |
| **Low timing entropy** | entropy < 2.5 | ×0.7 | Regular posting (bot) |
| **Rapid reputation gain** | velocity > 4× avg | ×0.7 | Bot farm rapid growth |
| **Review spam** | review/contribution ratio > 50 | ×0.6 | Spamming reviews |
| **Low review quality** | substantive ratio < 0.20 | ×0.7 | Low-quality reviews |
| **Tiny PRs** | avg PR size < 30 lines | ×0.7 | Spam tiny changes |
| **Vote pattern anomaly** | anomaly score > 0.70 | ×0.6 | Vote buying detected |

### Green Flags (Bonuses)

| Behavior | Requirement | Bonus | Reason |
|----------|-------------|-------|--------|
| **Long-term participation** | >180 days active AND regularity > 0.6 | ×1.2 | Sustained contribution |
| **Peer recognition** | helpful votes > 0.5 × contributions | ×1.15 | Community values work |
| **Diverse collaboration** | >10 unique collaborators | ×1.1 | Works well with others |
| **Proof of personhood** | Verified via PoH/BrightID | ×1.3 | Verified human |

### Advanced Detection Mechanisms

#### 1. Timing Entropy Analysis

Measures randomness in contribution timestamps to detect bots.

```python
# Convert timestamps to hours (0-23)
hours = [timestamp.hour for timestamp in contribution_dates]

# Calculate Shannon entropy
entropy = -sum((count/total) × log2(count/total) for each hour)

# Interpretation:
# High entropy (>3.0): Random human activity ✓
# Low entropy (<2.5): Bot with regular schedule ✗
```

**Example**:
- Human: Posts at various times (9am, 2pm, 7pm, 11pm) → entropy ~3.2 ✓
- Bot: Posts every 6 hours (6am, 12pm, 6pm, 12am) → entropy ~2.0 ✗

#### 2. Reputation Velocity Analysis

Detects bot farms with rapid, coordinated reputation growth.

```python
velocity = total_reputation / days_active
velocity_ratio = velocity / community_average_velocity

# Interpretation:
# velocity_ratio < 2: Normal growth ✓
# velocity_ratio > 4: Rapid farm growth ✗ (×0.7 penalty)
```

**Example**:
- Legitimate: 500 points in 200 days = 2.5/day. Community avg = 2.0. Ratio = 1.25 ✓
- Bot farm: 800 points in 30 days = 26.7/day. Community avg = 2.0. Ratio = 13.35 ✗

#### 3. Vote Pattern Anomaly Detection

Detects vote buying where bought accounts suddenly change behavior.

```python
anomaly_score = 0.0

# Sudden shift to extreme agreement
if agreement_rate > 0.95:
    anomaly_score += 0.4

# High correlation after independence
if vote_correlation > 0.85:
    anomaly_score += 0.3

# Isolated account (few collaborators)
if total_votes > 20 and unique_collaborators < 3:
    anomaly_score += 0.3

# Anomaly > 0.70 triggers ×0.6 penalty
```

**Example**:
- Before buying: 50% agreement, 0.3 correlation, 15 collaborators
- After buying: 98% agreement, 0.92 correlation, 2 collaborators
- Anomaly score: 0.4 + 0.3 + 0.3 = 1.0 → ×0.6 penalty ✗

### Trust Score Example

**Legitimate Contributor**:
```
Base: 1.0
× 1.0 (no vote spam)
× 1.0 (normal agreement rate: 0.65)
× 1.0 (normal correlation: 0.40)
× 1.0 (normal timing entropy: 3.2)
× 1.2 (long-term participation: 250 days, 0.7 regularity)
× 1.1 (diverse collaboration: 15 people)
= 1.32 (clamped to 1.32)
```

**Bot Account**:
```
Base: 1.0
× 0.5 (vote spam: 150 votes / 5 contributions = 30 ratio)
× 0.6 (high agreement: 0.97)
× 0.2 (high correlation: 0.92 with other bots)
× 0.7 (low timing entropy: 2.2, regular posting)
× 0.7 (rapid reputation gain: 8× community average)
= 1.0 × 0.5 × 0.6 × 0.2 × 0.7 × 0.7 = 0.029
(clamped to 0.1 minimum)
```

---

## Component 3: Decay Factor

**Purpose**: Encourage continued participation, penalize inactive accounts

### Formula

```
DecayFactor = {
    1.0                                      if days_since_last ≤ 60
    1.0 - ((days_since_last - 60) × 0.005)  if days_since_last > 60
}

Clamped to: [0.2, 1.0]
```

### Decay Schedule

| Days Since Last Contribution | Decay Factor | Voting Power Retained |
|------------------------------|--------------|----------------------|
| 0-60 | 1.0 | 100% (grace period) |
| 90 | 0.85 | 85% |
| 120 | 0.70 | 70% |
| 180 | 0.40 | 40% |
| 220+ | 0.20 | 20% (floor) |

### Example

Contributor with 1000 voting power, last contribution:

```
30 days ago:  1000 × 1.0  = 1000 (grace period)
90 days ago:  1000 × 0.85 = 850
180 days ago: 1000 × 0.40 = 400
365 days ago: 1000 × 0.20 = 200 (clamped to floor)
```

**Key**: Making ANY new contribution resets decay to 1.0.

---

## Caps and Floors

### Maximum Voting Power

```
VotingPower = min(calculated_power, 10000)
```

**Rationale**: Prevents any single contributor from dominating governance, no matter how much they contribute.

### Minimum Voting Power (Established Contributors)

```
if (days_active ≥ 30 AND merged_prs ≥ 5 AND trust_score ≥ 0.8):
    VotingPower = max(calculated_power, 0.1)
else:
    VotingPower = calculated_power  # Can be 0
```

**Rationale**: Protects trusted long-term contributors from edge cases, but does NOT apply to:
- New accounts (< 30 days)
- Accounts with few contributions (< 5 PRs)
- Untrusted accounts (trust < 0.8)

This ensures bots cannot benefit from the floor.

### Newbie Progression

```
if days_active < 30:
    newbie_multiplier = 0.3 + (0.7 × days_active / 30)
    VotingPower × = newbie_multiplier
```

| Days Active | Multiplier | Voting Power |
|-------------|------------|--------------|
| 0 | 30% | Reduced to prevent Sybil attacks |
| 7 | 46% | Gradual increase |
| 15 | 65% | Halfway |
| 30 | 100% | Full power |

**Rationale**: Prevents creating fresh accounts for instant voting power.

---

## Examples

### Example 1: Legitimate Developer

**Profile**:
- 25 merged PRs over 6 months (180 days)
- Average 200 lines per PR (5000 total lines)
- 20 PRs with tests
- 2 security fixes (with 3+ approvals)
- 15 code reviews
- 1 PR reverted (bug)
- 30 votes cast (mostly aligned with majority)
- 12 unique collaborators
- Last contribution: 15 days ago

**Calculation**:

```
1. Accepted Work Score:
   Base Work:
   - PRs: 25 × 10 = 250
   - Lines: 25 × 200 × 0.01 = 50 (within 500/PR cap)
   - Tests: 20 × 5 = 100
   - Security: 2 × 30 = 60
   - Reviews: 15 × 5 = 75
   Total = 535

   Quality Multiplier:
   - Base: 1.0
   - Revert: -(1/25) × 0.5 = -0.02
   - Security bonus: +(2/25) × 0.5 = +0.04
   - Quality = 1.0 - 0.02 + 0.04 = 1.02

   Accepted Work = 535 × 1.02 = 545.7

2. Trust Score:
   - Base: 1.0
   - Vote/contribution ratio: 30/25 = 1.2 (OK, no penalty)
   - Agreement rate: 0.70 (normal, no penalty)
   - Correlation: 0.45 (normal, no penalty)
   - Long-term participation: ×1.2 (180 days active)
   - Diverse collaboration: ×1.1 (12 collaborators)
   Trust Score = 1.0 × 1.2 × 1.1 = 1.32

3. Decay Factor:
   - Last contribution: 15 days ago (within 60-day grace)
   Decay = 1.0

4. Final Voting Power:
   545.7 × 1.32 × 1.0 = 720.3 voting power
```

### Example 2: Bot Account

**Profile**:
- 50 tiny PRs (avg 8 lines each)
- 400 total lines
- No tests
- 40 PRs reverted (spam)
- 200 votes cast
- Always votes with same pattern as 5 other accounts
- Posts every 6 hours like clockwork
- Reputation gained in 20 days (very fast)
- 0 collaborators
- Last contribution: 5 days ago

**Calculation**:

```
1. Accepted Work Score:
   Base Work:
   - PRs: 50 × (8/50) × 10 = 80 (small PR penalty)
   - Lines: 50 × 8 × 0.01 = 4
   Total = 84

   Quality Multiplier:
   - Base: 1.0
   - Revert: -(40/50) × 0.5 = -0.4
   - Low quality: -(1 - 8/20) × 0.5 = -0.3
   - Dynamic min: 0.05 (80% reverted)
   Quality = 0.05 (clamped to dynamic minimum)

   Accepted Work = 84 × 0.05 = 4.2

2. Trust Score:
   - Base: 1.0
   - Vote spam: ×0.5 (200/50 = 4 ratio, moderate penalty)
   - High correlation: ×0.2 (0.95 correlation, coordinated)
   - Low timing entropy: ×0.7 (2.1 entropy, bot schedule)
   - Rapid reputation: ×0.7 (84 points / 20 days = 4.2/day vs avg 2.0)
   - Tiny PRs: ×0.7 (8 lines avg << 30)
   Trust = 1.0 × 0.5 × 0.2 × 0.7 × 0.7 × 0.7 = 0.034
   (clamped to 0.1 minimum)

3. Decay Factor:
   - Last contribution: 5 days ago
   Decay = 1.0

4. Final Voting Power:
   4.2 × 0.1 × 1.0 = 0.42 voting power

   (Does NOT qualify for 0.1 floor because trust_score < 0.8)
```

**Efficiency**: Bot gained 0.42 power from 50 PRs. Legitimate developer gained 720.3 from 25 PRs.
**Bot is 1718× less efficient** per PR.

### Example 3: Inactive Veteran

**Profile**:
- 100 merged PRs (from 2 years ago)
- High-quality work (no reverts)
- Gained 2000 voting power when active
- Last contribution: 365 days ago

**Calculation**:

```
1. Accepted Work: 2000 (from historical contributions)

2. Trust Score: 1.2 (long-term participation bonus)

3. Decay Factor:
   days_since = 365
   decay = 1.0 - ((365 - 60) × 0.005) = 1.0 - 1.525 = -0.525
   decay = max(0.2, -0.525) = 0.2 (clamped to floor)

4. Final Voting Power:
   2000 × 1.2 × 0.2 = 480 voting power

   (Retains 24% of original power despite inactivity)
```

**Note**: Making one new contribution resets decay to 1.0, restoring full power.

---

## How to Verify

### Manual Verification

You can independently verify anyone's voting power:

```bash
# 1. Clone governance repository
git clone https://github.com/your-org/governance.git
cd governance

# 2. Check contributor file
cat contributors/1234567890ABCDEF1234567890ABCDEF12345678.json

# 3. Count merged commits by fingerprint
git log --show-signature --all | grep "gpg: Signature made" -A 3

# 4. Use verification tool
python tools/calculate_reputation.py 1234567890ABCDEF1234567890ABCDEF12345678
```

### Automated Verification Tool

```bash
# Verify specific contributor
python -m governance.cli.commands verify-power <fingerprint>

# Output:
# Contributor: Alice Smith (ABC123...)
#
# Accepted Work Score: 545.7
#   - Base work: 535 points
#   - Quality multiplier: 1.02
#
# Trust Score: 1.32
#   - Long-term participation: ×1.2
#   - Diverse collaboration: ×1.1
#
# Decay Factor: 1.0
#   - Last contribution: 15 days ago (grace period)
#
# Final Voting Power: 720.3
#
# ✓ Calculation verified from Git history
```

### Run Security Tests

```bash
# Test formula accuracy
python -m pytest tests/test_security_audit.py::TestVotingFormulaAccuracy -v

# Test bot detection
python -m pytest tests/test_attack_resistance.py::TestBotFarmDetection -v

# Test Sybil resistance
python -m pytest tests/test_attack_resistance.py::TestSybilAttackResistance -v
```

---

## Gaming Prevention

### Why the Formula is Hard to Game

#### 1. Sybil Attack Resistance

**Attack**: Create 1000 fake accounts to gain voting power.

**Defense**:
- Each account needs merged PRs (real work)
- Merging requires human review (can't automate)
- Cost to merge 1000 PRs > cost to convince reviewers legitimately
- **Conclusion**: More economical to contribute honestly

#### 2. Contribution Spam Resistance

**Attack**: Submit 100 tiny (1-line) PRs to gain points quickly.

**Defense**:
- Small PR penalty: 1-line PR gets (1/50) × 10 = 0.2 points (vs 10 for normal)
- Reverted PRs: Quality multiplier drops to 0.05 if 80%+ reverted
- Tiny PR penalty: ×0.7 if avg < 30 lines
- **Conclusion**: Spam is ~97% less efficient than legitimate work

#### 3. Bot Farm Resistance

**Attack**: Run 50 coordinated bot accounts voting together.

**Defense**:
- Correlation analysis detects coordination (×0.2 penalty)
- Timing entropy detects regular posting (×0.7 penalty)
- Reputation velocity detects rapid growth (×0.7 penalty)
- Combined: Trust score ≈ 0.1 (90% reduction)
- **Conclusion**: Bot farms lose ~90% of power

#### 4. Vote Buying Resistance

**Attack**: Buy 10 contributor accounts to vote for your proposal.

**Defense**:
- Vote pattern anomaly detects sudden behavior change
- Anomaly score > 0.7 triggers ×0.6 penalty
- Accounts with suspicious patterns flagged for investigation
- **Conclusion**: Bought accounts lose 40% power + get flagged

#### 5. Inactive Account Takeover

**Attack**: Compromise an inactive high-reputation account.

**Defense**:
- Decay factor reduces power by 80% after 365 days
- Sudden activity change after long inactivity triggers anomaly detection
- **Conclusion**: Old accounts have diminished power

### Fundamental Design Principle

The formula makes it **economically irrational** to game the system:

```
Cost to game system > Cost to contribute honestly
```

Every attack vector has been stress-tested and has robust defenses.

---

## Summary

**Voting Power** is a function of:
1. **How much you contribute** (AcceptedWork)
2. **How well you behave** (TrustScore)
3. **How recently you contributed** (DecayFactor)

All calculated from **verifiable Git history**, ensuring:
- ✅ Deterministic (same inputs → same outputs)
- ✅ Transparent (anyone can verify)
- ✅ Fair (rewards legitimate contributors)
- ✅ Secure (resistant to gaming)

**No contributions = No power. It's that simple.**

---

For more information:
- **[SETUP.md](SETUP.md)** - Installation guide
- **[USAGE.md](USAGE.md)** - Practical usage examples
- **[README.md](README.md)** - Project overview

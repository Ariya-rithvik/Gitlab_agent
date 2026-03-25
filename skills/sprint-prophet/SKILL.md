---
name: agentcore-sprint-prophet
description: Pre-sprint risk predictor. Before the first line of code is written, Prophet analyses the issue, scans Oracle for risky code areas, reviews past Ledger failures, and gives a risk score with specific warnings. Prevents failed sprints before they start.
metadata:
  slash-command: enabled
---

# AgentCore Sprint Prophet

Prophet runs BEFORE the Conductor starts a sprint.
It answers: "How risky is this sprint? What will probably go wrong?"

## When Prophet runs

Automatically triggered when label `agentcore::run` is added — before Planner.
Can also run manually: `/agentcore-sprint-prophet` in GitLab Duo Chat.

## What Prophet analyses

### 1. Issue complexity scoring
Reads the issue title and description and scores:
- Scope: how many files/systems are touched
- Ambiguity: how clearly is the expected behaviour defined
- Dependencies: how many other features does this touch
- Test coverage: does the relevant code already have tests

### 2. Oracle hotspot analysis
Uses Repo Oracle to find dangerous files:
- Files modified most frequently (high churn = high risk)
- Files with most callers (changing them breaks many things)
- Files with no test coverage
- Files that caused reverts in past Ledger sessions

### 3. Ledger historical analysis
Reads past Conference Room verdicts for similar issues:
- How often did similar sprints get blocked?
- What were the most common bug categories?
- Which agents struggled most on similar tasks?
- Average number of reverts for this type of change

### 4. Dependency graph risk
Uses Oracle `oracle_find_callers` to map:
- Which existing functions will the sprint likely touch
- How many other files depend on those functions
- Risk score: (callers × churn rate) / test coverage

## Risk report format

Prophet posts a risk assessment MR comment before the sprint begins:

```markdown
## AgentCore Sprint Prophet — Pre-Sprint Risk Assessment

**Risk score: 7.2/10 — HIGH**

### Issue analysis
Scope: Large (estimated 8+ files)
Ambiguity: Medium (expected behaviour partially defined)
Auth changes: YES — extra caution required

### Oracle hotspots detected
- `auth/session.ts` — modified 23× in last 30 days, 14 callers, 0% test coverage ⚠️
- `utils/token.ts` — no tests, 8 callers depend on it
- `routes/auth.ts` — last modified caused a revert (session-119)

### Historical patterns (from Ledger)
- Auth-related sprints: 68% blocked at first Conference Room
- Most common bug: async session handling (seen 4× in last 5 auth sprints)
- Average reverts for auth changes: 1.8 per sprint

### Recommendations
1. Write tests for `auth/session.ts` FIRST before any implementation
2. Coder should query Oracle for session patterns before touching auth/
3. Consider splitting into 2 issues: token logic + session logic
4. Bug Scout should run extra deep on session.ts callers

### Predicted Conference Room verdicts
- 20%: GREEN (planning phase low risk)
- 40%: AMBER (first auth code — review carefully)
- 60%: HIGH RISK of BLOCKED — async session bugs typical here
```

## Adaptive sprint planning

If risk score ≥ 8.0, Prophet suggests:
- Splitting the issue into smaller, safer pieces
- Adding specific test tasks to the beginning of the sprint plan
- Assigning Bug Scout to run after EVERY task (not just milestones)

## Output schema

```json
{
  "risk_score": 7.2,
  "risk_level": "high",
  "hotspot_files": ["auth/session.ts", "utils/token.ts"],
  "historical_block_rate": 0.68,
  "common_bugs": ["async session handling", "missing await"],
  "recommendations": ["..."],
  "predicted_verdicts": {"20": "green", "40": "amber", "60": "blocked"},
  "split_recommended": false
}
```

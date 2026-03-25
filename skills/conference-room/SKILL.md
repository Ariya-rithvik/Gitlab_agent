---
name: agentcore-conference-room
description: Run a structured multi-agent milestone review. All agents report findings, Manager synthesises verdict (green/amber/blocked), posts to GitLab MR. Triggers automatically at 20/40/60/80/100% sprint milestones.
metadata:
  slash-command: enabled
---

# AgentCore Conference Room

The Conference Room is a structured deliberation between all sprint agents at each milestone.
Unlike sequential reporting, agents can disagree and the Manager synthesises the real verdict.

## When it runs

Automatically triggered by Conductor at: 20%, 40%, 60%, 80%, 100% of sprint completion.
Can also be triggered manually via: `/agentcore-conference-room` in GitLab Duo Chat.

## Conference protocol

### Step 1 — Bug Scout pre-scan (runs before conference starts)
Bug Scout scans ALL files changed in this session via Oracle.
It does NOT wait to be asked. It arrives at the conference with findings, not opinions.
Output: list of bugs with file path, line number, severity, category.

### Step 2 — Agent reports (parallel)
- **Coder** reports: what was completed, what is in progress, what is blocked
- **Reviewer** reports: code quality findings, security concerns, test coverage
- **Bug Scout** presents: confirmed bugs from full codebase scan

### Step 3 — Manager synthesises
Manager reads all reports and applies these verdict rules:
- `blocked` → any **critical** bug OR any **security** finding OR Reviewer says "block"
- `amber` → any **high** bug OR Reviewer says "request_changes"
- `green` → only medium/low findings, Reviewer approves

### Step 4 — Opportunity detection
Manager identifies improvements that are cheap now but expensive later.
These are surfaced as suggestions to the user, not automatic tasks.

### Step 5 — GitLab MR comment
Manager posts a structured verdict comment to the MR:
- Verdict badge (🔴 BLOCKED / 🟡 AMBER / 🟢 GREEN)
- Bug Scout findings with file:line references
- Reviewer findings
- Opportunities list
- Next steps instruction

## Output schema

```json
{
  "verdict": "blocked|amber|green",
  "confidence": 95,
  "blocking_issues": ["BUG-1: auth/middleware.ts:42 — missing import"],
  "opportunities": ["Rate limiting on POST /login is 3 lines now"],
  "next_steps": "Fix BUG-1 and BUG-2 before continuing",
  "reviewer_summary": "Token expiry hardcoded — use env var"
}
```

## After a blocked verdict

Sprint is paused. User must reply to the MR comment with:
- `/agentcore continue` — resume after manually fixing issues
- `/agentcore revert <session_id>` — undo everything and start fresh

## Ledger integration

Every conference verdict is recorded in the Ledger as a `conference_record`.
This creates a complete audit trail of every milestone decision.

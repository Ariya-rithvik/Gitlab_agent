---
name: agentcore-conductor
description: Orchestrate a full sprint from GitLab issue to merged MR. Sequences Planner → Coder → Reviewer → Bug Scout with Conference Room at every 20% milestone. Triggered by adding label agentcore::run to any issue.
metadata:
  slash-command: enabled
---

# AgentCore Conductor

The Conductor orchestrates a complete sprint, coordinating all agents with shared state via the Ledger and Oracle.

## Trigger

Add the label `agentcore::run` to any GitLab issue.
The Conductor Flow starts automatically via GitLab webhook.

## Sprint sequence

```
Issue #N (label: agentcore::run)
  ↓
1. Planner Agent (Claude Sonnet 4.5)
   - Queries Oracle for existing codebase context
   - Breaks issue into ordered task list
   - Returns structured sprint plan JSON
  ↓
2. Ledger: session_start
   - Creates Firestore session document
   - Creates feature branch in GitLab
   - Opens draft MR for Conference Room comments
  ↓
3. For each task (Coder + Reviewer in sequence):
   a. Oracle: query for existing patterns
   b. Ledger: checkpoint_before
   c. Coder Agent (Claude Haiku 4.5): implement task
   d. GitLab API: commit changes to feature branch
   e. Ledger: checkpoint_after
   f. Reviewer Agent (Claude Sonnet 4.5): review changed files
   g. At milestone (20/40/60/80%): Conference Room
  ↓
4. Conference Room at each milestone:
   - Bug Scout full scan (Claude Opus 4.5)
   - All agents report
   - Manager verdict: green/amber/blocked
   - If blocked: sprint pauses, user notified via MR comment
  ↓
5. Final Conference Room at 100%
   - Manager posts final summary to MR
   - MR ready for human review
```

## Model routing per agent

| Agent | Model | Reason |
|---|---|---|
| Planner | Claude Sonnet 4.5 | Needs reasoning for task decomposition |
| Coder | Claude Haiku 4.5 | Fast + cheap — runs dozens of times |
| Reviewer | Claude Sonnet 4.5 | Quality analysis needs reasoning |
| Bug Scout | Claude Opus 4.5 | Safety-critical — must catch everything |
| Manager | Claude Sonnet 4.5 | Synthesises multiple reports |

## Shared state

All agents access the same sprint state via:
- **Ledger**: checkpoint history (what was done, in what order)
- **Oracle**: codebase index (what exists, what patterns are used)
- **Sprint plan**: Planner's task list (what was agreed to build)

No agent starts from zero. Every agent inherits full context from previous agents.

## Stopping the sprint

At any point, comment on the MR:
- `/agentcore revert <session_id>` — undo everything the conductor did
- `/agentcore status <session_id>` — see all checkpoints and current state

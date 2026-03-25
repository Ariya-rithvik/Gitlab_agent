---
name: agentcore-memory
description: Cross-sprint memory and learning. Extracts patterns from past Ledger sessions and Conference Room verdicts to improve future sprints. Agents learn from what went wrong before — same bugs don't happen twice.
metadata:
  slash-command: enabled
---

# AgentCore Cross-Sprint Memory

Memory extracts lessons from every completed sprint and stores them as searchable patterns.
Future agents automatically receive relevant memories before starting similar tasks.

## What Memory stores

### Bug patterns (from Bug Scout findings)
When a bug is confirmed in a Conference Room, Memory records:
```json
{
  "pattern_id": "bug-async-session-001",
  "type": "bug_pattern",
  "title": "Missing await on async session operations",
  "trigger_files": ["auth/session.ts", "**/*session*.ts"],
  "trigger_keywords": ["session.destroy", "session.save", "session.reload"],
  "description": "Async session methods called without await. Response sent before operation completes.",
  "seen_count": 4,
  "last_seen": "2026-03-25",
  "auto_fix_available": true,
  "fix_template": "Add await before {method}({args})"
}
```

### Revert patterns (from Ledger reverts)
When a session is reverted, Memory records what caused it:
```json
{
  "pattern_id": "revert-import-path-001",
  "type": "revert_cause",
  "title": "Import from non-existent path crashes auth routes",
  "affected_files": ["auth/middleware.ts"],
  "root_cause": "Coder wrote import path before creating the target file",
  "prevention": "Always create the target file BEFORE writing the import",
  "seen_count": 2
}
```

### Oracle insights (from successful sprints)
When Oracle returns high-similarity results that were actually used:
```json
{
  "pattern_id": "reuse-session-util-001",
  "type": "reuse_success",
  "title": "utils/session.ts::destroySession reused instead of duplicated",
  "saved_lines": 28,
  "saved_tokens": 1400,
  "context": "auth-related issue, session cleanup needed"
}
```

## How Memory feeds future agents

### Before Planner creates a sprint plan
Memory searches for relevant past patterns and adds them to context:

```
MEMORY CONTEXT for sprint on "Add token refresh endpoint":

Past bug patterns (3 relevant):
1. [seen 4×] Missing await on session.destroy() — CHECK every session method call
2. [seen 2×] Import written before target file created — create files in dependency order
3. [seen 1×] Token expiry hardcoded — always use process.env.TOKEN_EXPIRY

Past reuse opportunities (2 relevant):
1. utils/token.ts::verifyToken — used in 3 past auth sprints, similarity 0.91
2. utils/session.ts::destroySession — used in 2 past auth sprints, similarity 0.87

Past revert causes (1 relevant):
1. auth/middleware.ts import paths — caused 1 revert, always verify import targets exist
```

### Before Bug Scout scans
Memory provides a targeted checklist based on what has gone wrong before in similar files:
- "Check these specific patterns in auth/ files"
- "This type of issue caused a revert last sprint"
- "Bug Scout confidence boost: these patterns are high probability here"

## Memory extraction flow

At sprint completion (100% Conference Room), Memory runs:
1. Extract all bug patterns from Conference Room verdicts
2. Extract all revert causes from Ledger
3. Extract all Oracle reuse successes
4. Store patterns in `agentcore_memory` Firestore collection
5. Update pattern frequency counts for existing patterns
6. Generate a "Sprint Retrospective" comment on the closed MR

## Sprint Retrospective (posted to MR at close)

```markdown
## AgentCore Sprint Retrospective

**Sprint:** feature/auth-redesign | **Session:** session-123-42

### What we learned
- BUG-1 (async session.destroy) → stored as pattern bug-async-session-004
  Future sprints on auth/ will be warned automatically

### What worked
- Oracle found utils/session.ts — saved ~28 lines of duplicate code
- Auto-Healer fixed 2/3 bugs without human intervention

### Memory updated
- 3 new patterns stored
- 2 existing patterns reinforced (count: 4→5, 2→3)

_These patterns will automatically inform the next sprint on auth-related issues._
```

## Cross-project memory sharing (optional)

With user permission, patterns can be shared across projects in the same GitLab group.
This lets teams collectively learn from each other's mistakes.

Toggle in AGENTS.md:
```
## Memory sharing
cross_project_memory: enabled  # share patterns within group
```

## Querying memory

Run `/agentcore-memory search "auth session"` to see all stored patterns for a topic.
Run `/agentcore-memory stats` to see pattern counts and most-prevented bugs.

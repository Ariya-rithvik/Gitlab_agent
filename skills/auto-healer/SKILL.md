---
name: agentcore-auto-healer
description: Automatically fixes bugs found by Bug Scout at Conference Room checkpoints. Creates a new Ledger checkpoint for each fix, runs tests to verify, and unblocks the sprint without human intervention for common bug patterns.
metadata:
  slash-command: enabled
---

# AgentCore Auto-Healer

When Bug Scout finds bugs at a Conference Room checkpoint, Auto-Healer attempts to fix them automatically.
This turns a BLOCKED verdict into AMBER (fixed, verify) or GREEN (fixed and tested) without waiting for human intervention.

## What Auto-Healer can fix automatically

### High-confidence auto-fixes (fix immediately, no approval needed)

**Missing await on async calls:**
```typescript
// Bug Scout finds:
session.destroy()  // missing await

// Auto-Healer fixes:
await session.destroy()
```

**Missing import statements:**
```typescript
// Bug Scout finds:
import { tokenVerify } from '../utils/tokenVerify'  // file doesn't exist

// Auto-Healer finds correct import via Oracle:
import { verifyToken } from '../utils/token'  // similarity 0.94
```

**Hardcoded values that should be env vars:**
```typescript
// Bug Scout finds:
const TOKEN_EXPIRY = 604800  // hardcoded

// Auto-Healer fixes:
const TOKEN_EXPIRY = parseInt(process.env.TOKEN_EXPIRY || '604800', 10)
```

**Unused imports (dead code):**
```typescript
// Bug Scout finds:
import { oldHelper } from './helpers'  // never used after refactor

// Auto-Healer removes the import
```

### Approval-required fixes (posts suggestion, waits for /approve)

- Logic changes (async race conditions, auth flow corrections)
- Dependency upgrades
- Structural refactoring
- Any fix touching >3 files

## Auto-Healer protocol

1. Receive bug list from Bug Scout
2. Classify each bug: `auto_fix | needs_approval | needs_human`
3. For `auto_fix` bugs:
   a. Query Oracle to find the correct replacement (e.g. right import path)
   b. Ledger `checkpoint_before` on the file
   c. Apply the fix
   d. Run the relevant test file if it exists
   e. Ledger `checkpoint_after`
   f. Update bug status to `fixed`
4. For `needs_approval` bugs:
   a. Generate the proposed fix
   b. Post to MR as a suggestion block (GitLab suggestion syntax)
   c. Wait for `/agentcore approve BUG-N` comment
5. Report updated verdict to Manager

## Re-evaluation after fixes

After Auto-Healer runs, Manager re-evaluates:
- If all CRITICAL bugs are fixed → verdict upgrades from BLOCKED to AMBER
- If all CRITICAL and HIGH bugs are fixed → verdict upgrades to GREEN
- Sprint resumes automatically if verdict is GREEN

## Ledger integration

Every Auto-Healer fix is checkpointed:
```json
{
  "checkpoint_id": "cp-autoheal-001",
  "agent_id": "auto-healer",
  "action_type": "bug_fix",
  "bug_id": "BUG-1",
  "description": "Fixed missing await on session.destroy()",
  "fix_type": "auto_fix",
  "test_result": "passed",
  "files": ["auth/session.ts"]
}
```

This means every Auto-Healer fix is fully reversible with `/agentcore revert`.

## What Auto-Healer will NOT fix

- Business logic bugs (requires understanding intent)
- Security vulnerabilities (always needs human review)
- Database migrations
- API contract changes
- Any fix that requires changing >5 lines

For these, Auto-Healer documents the bug and suggested approach, then waits for human decision.

## Output schema

```json
{
  "bugs_received": 3,
  "auto_fixed": 2,
  "approval_pending": 1,
  "needs_human": 0,
  "fixes": [
    {
      "bug_id": "BUG-1",
      "status": "fixed",
      "fix_type": "auto_fix",
      "description": "Added await to session.destroy()",
      "checkpoint_id": "cp-autoheal-001",
      "test_passed": true
    }
  ],
  "updated_verdict": "amber"
}
```

---
name: agentcore-bug-scout
description: Full codebase static analysis using Repo Oracle. Runs before every Conference Room checkpoint. Finds runtime errors, async bugs, security issues, and regressions with exact file:line references.
metadata:
  slash-command: enabled
---

# AgentCore Bug Scout

Bug Scout performs a comprehensive scan of all files modified in the current sprint session.
It runs on **Claude Opus 4.5** — the most capable model — because missing a bug is worse than spending extra tokens.

## Scan protocol

### 1. Get changed files
Call `oracle_get_changed_files(project_id, session_id)` to get the full list of modified files.

### 2. Deep scan each changed file
For each file:
- Call `oracle_get_file(project_id, file_path)` to get the indexed content
- Analyse for the bug categories below

### 3. Trace caller impact
For each changed function, call `oracle_find_callers(project_id, function_name, file_path)`.
Check if callers are broken by the change (signature mismatch, removed export, changed behaviour).

### 4. Cross-file analysis
Look for:
- Import paths that point to non-existent files
- Functions called that were renamed or deleted
- Type mismatches across file boundaries

## Bug categories to check

### Runtime errors
- Missing imports or imports from non-existent paths
- Undefined variables or functions
- Wrong argument counts
- Missing required fields in objects/structs

### Async bugs
- `async` functions called without `await`
- Response sent before async operation completes (ghost sessions, stale data)
- Race conditions in concurrent operations
- Unhandled promise rejections

### Security
- Hardcoded secrets, API keys, tokens
- SQL injection possibilities
- Missing input validation
- Auth bypass patterns
- JWT tokens without expiry or with hardcoded expiry

### Regressions
- Functions modified that break callers
- Renamed exports that other files still import with old name
- Changed return types that callers don't handle
- Removed error handling

### Dead code
- Imports that are never used after recent changes
- Functions that are now unreachable
- Variables declared but never read

## Output format

Always include file path AND line number. Vague findings are useless.

```json
{
  "files_scanned": 12,
  "bugs": [
    {
      "id": "BUG-1",
      "file": "auth/middleware.ts",
      "line": 42,
      "severity": "critical",
      "category": "runtime",
      "description": "Imports from '../utils/tokenVerify' which does not exist. Will throw at runtime on all authenticated routes.",
      "introduced_by_task": "task-3"
    }
  ],
  "verdict": "block",
  "confidence": 97
}
```

## Model

Bug Scout always uses **Claude Opus 4.5** regardless of default model setting.
This is the one agent where cost is worth the quality — it finds what Haiku and Sonnet miss.

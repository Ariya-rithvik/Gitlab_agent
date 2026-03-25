---
name: agentcore-oracle
description: Query the full semantic codebase index before writing any code. Returns ranked results with similarity scores, function signatures, and file paths. Always call this before implementing anything new.
metadata:
  slash-command: enabled
---

# AgentCore Repo Oracle

The Repo Oracle is a full semantic index of the entire GitLab repository.
It uses tree-sitter AST parsing + Vertex AI text-embedding-004 + Firestore vector search.

## Why this matters

Without Oracle, agents only see README and files you explicitly provide.
With Oracle, agents can find: existing functions, patterns, auth helpers, utilities — anything.
This prevents duplicated code and ensures consistency with existing project style.

## When to call Oracle

**Always call Oracle before:**
- Writing a new function or class
- Implementing any feature that might already exist
- Adding a new dependency (check if there is an existing utility first)
- Making architectural decisions

**Rule:** If Oracle returns a result with similarity ≥ 0.8, USE that code instead of writing new.

## Available queries

### `oracle_search(project_id, query, top_k=5)`
Semantic search across all indexed functions and files.
Returns: `[{ file_path, name, signature, docstring, similarity, language }]`

Example queries:
- `"session invalidation logic"` → finds existing session management code
- `"JWT token validation"` → finds auth utilities
- `"database connection pooling"` → finds existing DB helpers

### `oracle_get_file(project_id, file_path)`
Get full indexed content of a specific file including all functions and imports.

### `oracle_find_callers(project_id, function_name, file_path)`
Find all files that import or call a specific function.
Use this when modifying a function to understand what will be affected.

### `oracle_find_pattern(project_id, pattern_description)`
Find existing code patterns by description.
Example: `"error handling middleware pattern"`

### `oracle_get_changed_files(project_id, session_id)`
Get list of all files modified in the current agent session.
Used by Bug Scout before Conference Room scans.

## Index coverage

- Languages: Python, TypeScript, JavaScript, Go, Ruby, Java
- Extracts: functions, classes, imports, exports, docstrings
- Updated: on every `git push` via Cloud Run webhook
- Embeddings: Vertex AI text-embedding-004 (768 dimensions)
- Search: Firestore vector index with cosine similarity

## Example usage

```
I need to add session logout. Let me check Oracle first.

oracle_search(project_id=123, query="session destroy invalidate logout")

Oracle returns: utils/session.ts::destroySession (similarity: 0.94)
→ I will use destroySession() instead of writing new code.
```

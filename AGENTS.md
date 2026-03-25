# AgentCore

AgentCore is the reliability infrastructure layer for GitLab Duo agents. It provides:

1. **Action Ledger** — every agent action is checkpointed in Google Cloud Firestore. Any session can be fully reverted with one command.
2. **Repo Oracle** — full semantic codebase index using tree-sitter + Vertex AI embeddings. Agents query before writing so they reuse existing code.
3. **Conductor Flow** — orchestrates Planner → Coder → Reviewer → Bug Scout with shared state.
4. **Conference Room** — at 20/40/60/80% milestones, all agents deliberate and produce a verdict before continuing.

## Repository layout

```
skills/           GitLab Agent Skills (SKILL.md files — auto-loaded by agents)
  ledger/         Action Ledger skill
  oracle/         Repo Oracle skill
  conference-room/ Conference Room skill
  conductor/      Conductor skill
  bug-scout/      Bug Scout skill
.gitlab/duo/      Custom flow YAML definitions
  conductor.yaml  Main Conductor flow
  conference.yaml Conference Room flow
agents/           Agent system prompt documents (referenced by GitLab AI Catalog)
tools/            Python backend implementations
  ledger/         Firestore checkpoint + revert logic
  oracle/         tree-sitter indexer + Vertex AI embeddings
  conductor/      Sprint orchestration runner
cloud/            Google Cloud Terraform (Firestore, Vertex AI, Cloud Run, WIF)
tests/            Test suite
ui/               Demo dashboard (GitLab-style UI)
```

## Agent rules — all agents must follow these

- **Query Oracle before writing any code.** Call the oracle skill. If similarity > 0.8, use existing code instead of writing new.
- **Checkpoint with Ledger before AND after every file modification.** Never skip this.
- **Conference Room verdicts are final.** If verdict is `blocked`, stop immediately.
- **Use environment variables, never hardcoded secrets.**
- **Google Cloud auth is keyless** via Workload Identity Federation. Never use JSON keys.

## Environment variables

```
GITLAB_TOKEN         GitLab API token (api + write_repository scope)
GCP_PROJECT_ID       Google Cloud project ID
FIRESTORE_DATABASE   Firestore database name (default: agentcore)
VERTEX_LOCATION      Vertex AI region (default: us-central1)
```

## Sprint checkpoint protocol

Conductor pauses at 20%, 40%, 60%, 80%, 100%.
Conference Room runs: Bug Scout scans → all agents report → Manager synthesises → posts verdict to MR.
Verdict `blocked` → sprint pauses, user approves before continuing.
Verdict `amber` → continue with required fixes listed.
Verdict `green` → continue to next milestone.

# AgentCore

> **The operating system for GitLab Duo Agents.**
> You build the agents. AgentCore makes sure they don't break everything.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![GitLab CI](https://img.shields.io/badge/GitLab_CI-included-orange)](https://gitlab.com)
[![Anthropic Claude](https://img.shields.io/badge/Anthropic-Claude_Haiku_·_Sonnet_·_Opus-purple)](https://anthropic.com)
[![Google Cloud](https://img.shields.io/badge/Google_Cloud-Firestore_·_Vertex_AI_·_Cloud_Run-4285F4)](https://cloud.google.com)

---

## The Problem

| Problem | Without AgentCore | With AgentCore |
|---|---|---|
| Agent makes wrong change | Manual git archaeology to undo | `/agentcore revert <session>` — 3 seconds |
| Agent only reads README | Misses 95% of codebase, duplicates code | Repo Oracle indexes every function, class, import |
| Agents don't coordinate | Each starts from zero, bugs compound | Conductor + shared Ledger state |
| No milestone review | Bugs found after merge, expensive | Conference Room at every 20% — agents deliberate |

---

## Architecture

```
GitLab Issue (label: agentcore::run)
        │
        ▼
  Conductor Flow (.gitlab/duo/conductor.yaml)
  │  Uses: Anthropic Claude via GitLab Duo Agent Platform
  │
  ├── Planner Agent     Claude Sonnet 4.5  → reads issue, queries Oracle, creates sprint plan
  ├── Coder Agent       Claude Haiku 4.5   → implements tasks, checkpoints every change
  ├── Reviewer Agent    Claude Sonnet 4.5  → reviews quality and security
  ├── Bug Scout Agent   Claude Opus 4.5    → full codebase scan (deepest analysis)
  └── Manager Agent     Claude Sonnet 4.5  → Conference Room verdicts → posts to MR
        │
  Google Cloud Backend
  ├── Firestore         → Ledger checkpoints + Oracle index + Conference records
  ├── Cloud Run         → Oracle indexer (tree-sitter AST + Vertex AI embeddings)
  ├── Vertex AI         → text-embedding-004 for semantic search
  └── Workload Identity → Keyless GitLab → GCP auth (no stored keys ever)
```

---

## Repository Structure

```
agentcore/
├── AGENTS.md                      # Root context for all GitLab Duo agents and flows
├── LICENSE                        # MIT — required for hackathon submission
├── README.md                      # This file
├── requirements.txt               # Python dependencies
├── Dockerfile                     # Cloud Run container for Oracle indexer
├── .gitlab-ci.yml                 # CI: tests + Oracle indexing + Conductor trigger
│
├── skills/                        # GitLab Agent Skills (auto-loaded by agents)
│   ├── ledger/SKILL.md            # Action Ledger skill
│   ├── oracle/SKILL.md            # Repo Oracle skill
│   ├── conference-room/SKILL.md   # Conference Room skill
│   ├── bug-scout/SKILL.md         # Bug Scout skill
│   └── conductor/SKILL.md         # Conductor skill
│
├── .gitlab/duo/                   # GitLab Duo custom flow definitions
│   ├── conductor.yaml             # Main Conductor orchestration flow
│   └── conference-room.yaml       # Conference Room milestone review flow
│
├── agents/
│   └── AGENT_DEFINITIONS.py       # System prompts for all 5 agents (copy to GitLab AI Catalog)
│
├── tools/
│   ├── ledger/
│   │   ├── ledger.py              # Firestore checkpoints + revert logic
│   │   └── server.py              # FastAPI webhook server for /revert MR commands
│   ├── oracle/
│   │   ├── oracle.py              # tree-sitter parser + Vertex AI embeddings + search
│   │   └── server.py              # Cloud Run HTTP server for push webhooks
│   └── conductor/
│       └── run.py                 # Sprint orchestration runner (calls Anthropic API directly)
│
├── cloud/
│   ├── main.tf                    # Terraform: Firestore, Cloud Run, Vertex AI, WIF
│   ├── terraform.tfvars.example   # Copy to terraform.tfvars and fill in values
│   └── firestore/
│       └── firestore.indexes.json # Firestore vector index config
│
├── tests/
│   └── test_agentcore.py          # 12 unit tests (all mocked — run without GCP credentials)
│
└── ui/
    ├── agentcore-dashboard.html   # GitLab-style full UI dashboard
    └── agentcore-demo.html        # 6-scene interactive demo for video recording
```

---

## How Claude Is Integrated

### 1. Automatically through GitLab Duo (primary)
All agents are registered in the GitLab AI Catalog and use Anthropic Claude automatically.
No API key needed — GitLab routes calls through Claude on its own.

```yaml
# skills/bug-scout/SKILL.md specifies Claude Opus 4.5
# GitLab Duo uses this when the Bug Scout agent runs
```

### 2. Direct Anthropic API in `tools/conductor/run.py`
For CI-triggered sprints, the Conductor calls Claude directly:

```python
import anthropic
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
response = client.messages.create(
    model="claude-opus-4-5",   # Bug Scout gets Opus
    max_tokens=4096,
    system=BUG_SCOUT_SYSTEM_PROMPT,
    messages=[{"role": "user", "content": files_content}]
)
```

### 3. Strategic model routing
| Agent | Model | Why |
|---|---|---|
| Planner | claude-sonnet-4-5 | Task decomposition needs reasoning |
| Coder | claude-haiku-4-5 | Runs on every file edit — cheap + fast |
| Reviewer | claude-sonnet-4-5 | Quality analysis |
| Bug Scout | claude-opus-4-5 | Safety-critical — must catch everything |
| Manager | claude-sonnet-4-5 | Synthesises multiple reports |

---

## Setup Guide

### Step 1 — Get hackathon group access (do this FIRST)
Fill in: `forms.gle/EeCH2WWUewK3eGmVA`
Takes 24-48h. Do it before anything else.

### Step 2 — Push to GitLab

```bash
# After access granted:
git init
git remote add origin https://gitlab.com/gitlab-ai-hackathon/participants/YOUR_USERNAME/agentcore.git
git add .
git commit -m "Initial commit — AgentCore"
git push origin main
```

### Step 3 — Create agents in GitLab AI Catalog

For each agent in `agents/AGENT_DEFINITIONS.py`:
1. GitLab → your project → **Automate** → **Agents** → **New agent**
2. Set Display name, Description
3. Set Visibility: **Public** (required for hackathon)
4. Paste the system prompt
5. Select the tools listed
6. **Save and Enable**

Repeat for: Planner, Coder, Reviewer, Bug Scout, Manager (5 agents total)

### Step 4 — Provision Google Cloud

```bash
cd cloud/
cp terraform.tfvars.example terraform.tfvars
# Fill in: project_id, gitlab_project_id, gitlab_namespace
terraform init
terraform apply
```

### Step 5 — Set GitLab CI/CD variables

Go to: Settings → CI/CD → Variables → Add variable

| Variable | Value |
|---|---|
| `GITLAB_TOKEN` | Personal access token (api + write_repository) |
| `GCP_PROJECT_ID` | Your GCP project ID |
| `GCP_PROJECT_NUMBER` | Your GCP project number |

### Step 6 — Set up Oracle webhook

GitLab → Settings → Webhooks:
- URL: `<cloud_run_url>/webhook/push`
- Secret token: any random string (set as `GITLAB_WEBHOOK_SECRET`)
- Trigger: Push events

### Step 7 — Run your first sprint

Add label `agentcore::run` to any GitLab issue. Watch it go.

---

## Running Tests

```bash
pip install -r requirements.txt pytest pytest-cov
pytest tests/ -v --cov=tools
```

All 12 tests use mocked GCP/GitLab clients — no real credentials needed.

---

## Prize Tracks

| Prize | Amount | Qualification |
|---|---|---|
| Grand Prize | $15,000 | Platform-level infrastructure, not a single task agent |
| Most Technically Impressive | $5,000 | Multi-model, multi-cloud, multi-agent shared state |
| Most Impactful | $5,000 | Works on top of any GitLab Duo agent |
| Anthropic bonus | $13,500 | All agents use Anthropic Claude via GitLab Duo |
| Google Cloud bonus | $13,500 | Firestore + Vertex AI + Cloud Run + Workload Identity |
| **Potential total** | **$60,000** | |

---

## Inspiration

Inspired by [everything-claude-code](https://github.com/affaan-m/everything-claude-code) (88K stars).
AgentCore applies the same philosophy — agents need infrastructure — to GitLab Duo.

## License

MIT — use freely, build on it, contribute back.

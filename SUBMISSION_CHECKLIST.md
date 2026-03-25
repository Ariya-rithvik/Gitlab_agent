# AgentCore — Hackathon Submission Checklist

## Deadline: March 25, 2026 at 2:00 PM EDT

---

## ✅ FULLY SATISFIED (code is complete)

### Hackathon core requirements

| Requirement | Status | Evidence |
|---|---|---|
| MIT open-source license | ✅ Done | `LICENSE` file in repo root. Visible in GitLab Project information. |
| Text description of features | ✅ Done | `README.md` comprehensive. Paste into Devpost submission. |
| Public repo code with source | ✅ Done | All code in this repo. Push to gitlab-ai-hackathon group. |
| AGENTS.md context file | ✅ Done | `AGENTS.md` in root — GitLab Duo reads this for all flows. |
| GitLab Agent Skills | ✅ Done | 5 SKILL.md files in `skills/` — auto-loaded by GitLab Duo agents. |
| Custom Flow YAML | ✅ Done | `conductor.yaml` + `conference-room.yaml` in `.gitlab/duo/`. |
| Agent system prompts | ✅ Done | All 5 agents defined in `agents/AGENT_DEFINITIONS.py`. |
| GitLab CI/CD pipeline | ✅ Done | `.gitlab-ci.yml` — tests, Oracle indexing, Conductor trigger. |
| 12 unit tests | ✅ Done | `tests/test_agentcore.py` — all mocked, run without GCP creds. |

### Technical implementation

| Component | Status | Evidence |
|---|---|---|
| Action Ledger (Firestore) | ✅ Done | `tools/ledger/ledger.py` — checkpoint, revert, diff, conferences |
| Repo Oracle (Vertex AI) | ✅ Done | `tools/oracle/oracle.py` — tree-sitter + embeddings + vector search |
| Conductor runner | ✅ Done | `tools/conductor/run.py` — full sprint orchestration |
| Ledger webhook server | ✅ Done | `tools/ledger/server.py` — handles /revert MR comments |
| Oracle Cloud Run server | ✅ Done | `tools/oracle/server.py` — receives GitLab push webhooks |
| Google Cloud Terraform | ✅ Done | `cloud/main.tf` — Firestore, Cloud Run, Vertex AI, WIF |
| Firestore vector index | ✅ Done | `cloud/firestore/firestore.indexes.json` |
| Workload Identity (keyless) | ✅ Done | In `cloud/main.tf` and `.gitlab-ci.yml` |
| Multi-model Claude routing | ✅ Done | Haiku/Sonnet/Opus assigned per agent role |
| GitLab UI dashboard | ✅ Done | `ui/agentcore-dashboard.html` — pixel-perfect GitLab style |
| Interactive demo | ✅ Done | `ui/agentcore-demo.html` — 6-scene auto-play demo |

### Bonus prize track requirements

| Track | Status | Evidence |
|---|---|---|
| Anthropic Claude used | ✅ Done | All agents use Claude via GitLab Duo. Direct API in conductor/run.py |
| Google Cloud Firestore | ✅ Done | Ledger storage + Oracle index |
| Google Cloud Vertex AI | ✅ Done | text-embedding-004 for Oracle semantic search |
| Google Cloud Run | ✅ Done | Oracle indexer container (Dockerfile included) |
| Google Cloud WIF | ✅ Done | Keyless auth in Terraform + CI/CD |
| Multiple GCP services | ✅ Done | 4 services = strong Google bonus track eligibility |

---

## ⚠️ REQUIRES YOUR ACTION (Claude cannot do these)

### Critical — submission will be invalid without these

| Action | Where | Time needed |
|---|---|---|
| **1. Request hackathon group access** | `forms.gle/EeCH2WWUewK3eGmVA` | 5 min now, 24-48h approval |
| **2. Push this repo to gitlab-ai-hackathon group** | `git push origin main` | 10 min after access granted |
| **3. Create 5 agents in GitLab AI Catalog** | Project → Automate → Agents → New agent | 20 min |
| **4. Enable agents as public** | Visibility must be Public | During agent creation |
| **5. Record 3-minute demo video** | Open `ui/agentcore-demo.html`, use OBS/Loom | 30 min |
| **6. Upload video to YouTube/Vimeo** | Must be public/unlisted | 10 min |
| **7. Submit on Devpost** | gitlab.devpost.com → My Projects → Submit | 10 min |

### Optional but worth $27,000 extra

| Action | Where | Time needed |
|---|---|---|
| **Provision GCP infrastructure** | `cd cloud && terraform apply` | 30 min |
| **Set GitLab CI/CD variables** | Settings → CI/CD → Variables | 5 min |
| **Set up Oracle webhook** | Settings → Webhooks | 5 min |
| **Show GCP working in demo video** | Terraform output + Firestore console | During recording |

---

## Agent creation guide (Step 3 above)

Go to: **Your project → Automate → Agents → New agent**

Create these 5 agents in order:

### Agent 1 — AgentCore Planner
- Display name: `AgentCore Planner`
- Description: `Breaks GitLab issues into ordered sprint plans using codebase context from Repo Oracle.`
- Visibility: **Public**
- System prompt: Copy `PLANNER_SYSTEM_PROMPT` from `agents/AGENT_DEFINITIONS.py`
- Tools: read_file, search_code, list_directory, get_issue

### Agent 2 — AgentCore Coder
- Display name: `AgentCore Coder`
- Description: `Implements sprint tasks. Queries Oracle before writing. Checkpoints every change in Action Ledger.`
- Visibility: **Public**
- System prompt: Copy `CODER_SYSTEM_PROMPT` from `agents/AGENT_DEFINITIONS.py`
- Tools: read_file, create_file, update_file, delete_file, search_code, create_commit, list_directory

### Agent 3 — AgentCore Reviewer
- Display name: `AgentCore Reviewer`
- Description: `Reviews code quality and security. Checks against codebase patterns via Oracle.`
- Visibility: **Public**
- System prompt: Copy `REVIEWER_SYSTEM_PROMPT` from `agents/AGENT_DEFINITIONS.py`
- Tools: read_file, search_code, list_directory, get_file_diff

### Agent 4 — AgentCore Bug Scout
- Display name: `AgentCore Bug Scout`
- Description: `Full codebase static analysis. Finds runtime errors, async bugs, security issues with exact file:line references.`
- Visibility: **Public**
- System prompt: Copy `BUG_SCOUT_SYSTEM_PROMPT` from `agents/AGENT_DEFINITIONS.py`
- Tools: read_file, search_code, list_directory, get_file_diff

### Agent 5 — AgentCore Manager
- Display name: `AgentCore Manager`
- Description: `Runs the Conference Room. Synthesises all agent reports into verdict. Posts structured comment to GitLab MR.`
- Visibility: **Public**
- System prompt: Copy `MANAGER_SYSTEM_PROMPT` from `agents/AGENT_DEFINITIONS.py`
- Tools: create_note, create_merge_request_note, read_file, get_issue, update_issue

---

## Devpost submission fields

**Project name:** AgentCore

**Tagline:** The operating system for GitLab Duo Agents

**GitLab repo URL:** `https://gitlab.com/gitlab-ai-hackathon/participants/YOUR_USERNAME/agentcore`

**Text description:** Copy from README.md sections: "The Problem", "Architecture", "How Claude Is Integrated", "Prize Tracks"

**Demo video URL:** Your YouTube/Vimeo link

**Which prize tracks:**
- [x] Main competition
- [x] Most Impactful on GitLab & Anthropic
- [x] Most Impactful on GitLab & Google Cloud

---

## What makes this win

1. **Not a single-task agent** — it's the layer that makes ALL agents reliable
2. **3 judging criteria in one** — technically impressive + most impactful + quality idea
3. **Memorable demo moment** — AI breaks code, `/agentcore revert`, 3 seconds, everything undone
4. **Agents that disagree** — Reviewer blocks Coder, Bug Scout brings receipts — never seen before
5. **Real Google Cloud + Real Anthropic** — 4 GCP services + 3 Claude models = both bonus tracks

# AgentCore — How to Run & Submit

## Architecture overview

```
GitLab Issue (label: agentcore::run)
    ↓
Sprint Prophet     → risk score before sprint starts
    ↓
Conductor Flow     → Planner → Coder → Reviewer → Bug Scout → Manager
    ↓  (at every 20%)
Conference Room    → all agents deliberate → verdict → MR comment
    ↓  (if bugs found)
Auto-Healer        → auto-fixes common bugs without human intervention
    ↓
Memory             → stores patterns for future sprints
    ↓
EcoGuard           → carbon footprint report at every checkpoint
```

---

## STEP 1 — Prerequisites (do before anything else)

### A. Request GitLab Hackathon group access
This takes 24-48h to approve. Do it RIGHT NOW.

URL: https://forms.gle/EeCH2WWUewK3eGmVA

Fill in:
- Your GitLab username
- Project idea: "AgentCore — reliability infrastructure for GitLab Duo agents. Action Ledger with full revert, Repo Oracle with Vertex AI semantic search, Conference Room multi-agent deliberation, EcoGuard carbon tracking, Sprint Prophet risk prediction, Auto-Healer automatic bug fixes."

### B. Create a Google Cloud project
Go to: https://console.cloud.google.com
Create a new project, note your PROJECT_ID and PROJECT_NUMBER.

### C. Install tools locally
```bash
# Python
pip install -r requirements.txt

# Terraform
brew install terraform  # macOS
# or: https://developer.hashicorp.com/terraform/install

# GitLab runner (for local testing)
pip install python-gitlab anthropic
```

---

## STEP 2 — Set up Google Cloud infrastructure

```bash
cd cloud/

# Copy and fill in your values
cp terraform.tfvars.example terraform.tfvars
nano terraform.tfvars
# Fill in:
# project_id = "your-gcp-project-id"
# gitlab_project_id = "your-gitlab-project-numeric-id"
# gitlab_namespace = "gitlab-ai-hackathon/participants/YOUR_USERNAME/agentcore"

# Provision everything
terraform init
terraform apply

# Note the outputs — you'll need them:
# workload_identity_provider = "projects/.../providers/gitlab-provider"
# service_account_email = "agentcore-sa@....iam.gserviceaccount.com"
# oracle_indexer_url = "https://agentcore-oracle-indexer-xxx.run.app"
```

This creates:
- Firestore database `agentcore` with vector indexes
- Cloud Run service for Oracle indexer
- Workload Identity pool (keyless GitLab → GCP auth)
- Vertex AI access for text-embedding-004

---

## STEP 3 — Push code to GitLab

Wait for group access from Step 1, then:

```bash
# Unzip the project
unzip agentcore-complete.zip
cd agentcore-final

# Initialize git
git init
git add .
git commit -m "AgentCore v1.0 — reliability infrastructure for GitLab Duo agents"

# Add remote (replace YOUR_USERNAME)
git remote add origin https://gitlab.com/gitlab-ai-hackathon/participants/YOUR_USERNAME/agentcore.git

# Push
git push -u origin main
```

**Important:** The repo must be **public**. Go to:
Settings → General → Visibility → Project visibility → **Public**

The MIT license must show in the Project information sidebar (top right on repo page).

---

## STEP 4 — Set GitLab CI/CD variables

Go to: **Settings → CI/CD → Variables → Add variable**

| Variable | Value | Protected | Masked |
|---|---|---|---|
| `GITLAB_TOKEN` | Your personal access token (api + write_repository) | ✅ | ✅ |
| `GCP_PROJECT_ID` | e.g. `my-project-123456` | ✅ | No |
| `GCP_PROJECT_NUMBER` | e.g. `123456789` | ✅ | No |

The Workload Identity auth is handled by `.gitlab-ci.yml` automatically.

---

## STEP 5 — Set up Oracle webhook

Go to: **Settings → Webhooks → Add new webhook**

| Field | Value |
|---|---|
| URL | `<oracle_indexer_url from terraform>/webhook/push` |
| Secret token | Any random string |
| Trigger | Push events |

Also add the secret as a CI variable:
- Variable: `GITLAB_WEBHOOK_SECRET`
- Value: your random string

---

## STEP 6 — Create 9 agents in GitLab AI Catalog

Go to: **Automate → Agents → New agent**

For EACH agent in `agents/AGENT_DEFINITIONS.py`:

1. Click **New agent**
2. Set **Display name** (from `*_DISPLAY_NAME`)
3. Set **Description** (from `*_DESCRIPTION`)
4. Set **Visibility: Public** ← required for hackathon
5. Paste the **System prompt** (from `*_SYSTEM_PROMPT`)
6. Select the **Tools** (from `*_TOOLS`)
7. Click **Save**
8. Click **Enable in this project**

### Agent creation order:
1. AgentCore Planner
2. AgentCore Coder
3. AgentCore Reviewer
4. AgentCore Bug Scout
5. AgentCore Manager
6. AgentCore EcoGuard
7. AgentCore Sprint Prophet
8. AgentCore Auto-Healer
9. AgentCore Memory

---

## STEP 7 — Verify flows are registered

Go to: **Automate → Flows**

You should see:
- `agentcore-conductor` (from `.gitlab/duo/conductor.yaml`)
- `agentcore-conference-room` (from `.gitlab/duo/conference-room.yaml`)

If they don't appear, GitLab reads flows from `.gitlab/duo/` automatically on push.
Make sure your push completed successfully.

---

## STEP 8 — Run your first sprint

1. Go to **Issues → New issue**
2. Create an issue with a clear title e.g. "Add rate limiting to login endpoint"
3. Add label: **agentcore::run**
4. Watch the flow start in **Automate → Sessions**

The sprint will:
- Sprint Prophet assesses risk → comment on issue
- Planner creates sprint plan → comment on issue
- Conductor creates feature branch + draft MR
- Coder implements tasks (checking Oracle, checkpointing Ledger)
- Conference Room runs at 20%, 40%, 60%, 80%
- Bug Scout scans codebase, Auto-Healer fixes what it can
- EcoGuard reports carbon footprint at each checkpoint
- Memory stores patterns for future sprints

---

## STEP 9 — Test the revert

In the MR comment, type:
```
/agentcore revert <session-id>
```

The Ledger webhook will:
1. Read all 47 checkpoints from Firestore
2. Restore every file to its pre-sprint state via GitLab API
3. Close the draft MR
4. Post a "Session reverted" confirmation comment

---

## STEP 10 — Record the demo video (≤3 minutes)

1. Open `ui/agentcore-demo.html` in Chrome
2. Open OBS Studio or Loom
3. Click **Auto-play** button in the demo
4. The demo runs through 6 scenes automatically:
   - Overview (what AgentCore solves)
   - Conductor sprint flow
   - Repo Oracle search
   - Conference Room deliberation
   - Action Ledger with diffs
   - Revert demo (the money shot)
5. Stop recording at 2:45
6. Upload to YouTube as **Unlisted** or Vimeo

---

## STEP 11 — Submit on Devpost

Go to: https://gitlab.devpost.com → My Projects → Submit

Fill in:

**Project name:** AgentCore

**Tagline:** The operating system for GitLab Duo agents

**GitLab repo URL:**
`https://gitlab.com/gitlab-ai-hackathon/participants/YOUR_USERNAME/agentcore`

**Text description:** Copy from README.md (the Problem + Architecture + How Claude Is Integrated sections)

**Demo video URL:** Your YouTube/Vimeo link

**Prize tracks to enter:**
- [x] Main competition (Grand Prize $15,000)
- [x] Most Impactful on GitLab & Anthropic ($13,500)
- [x] Most Impactful on GitLab & Google Cloud ($13,500)
- [x] Green Agent ($3,000) — EcoGuard agent

---

## Running tests locally

```bash
# Install dependencies (no GCP credentials needed — all mocked)
pip install pytest pytest-cov

# Run all tests
pytest tests/ -v

# With coverage report
pytest tests/ -v --cov=tools --cov-report=term-missing
```

Expected output:
```
tests/test_agentcore.py::TestLedger::test_session_start_creates_document PASSED
tests/test_agentcore.py::TestLedger::test_checkpoint_before_saves_file_state PASSED
tests/test_agentcore.py::TestLedger::test_revert_restores_file_content PASSED
tests/test_agentcore.py::TestLedger::test_revert_deletes_new_files PASSED
...
17 passed in 2.3s
```

---

## Running Oracle indexer locally (optional)

```bash
# Set environment variables
export GCP_PROJECT_ID=your-project-id
export GITLAB_TOKEN=your-token
export ANTHROPIC_API_KEY=your-key  # set by GitLab Duo automatically in production

# Start Oracle indexer server
uvicorn tools.oracle.server:app --reload --port 8080

# Trigger a manual index
curl -X POST http://localhost:8080/webhook/push \
  -H "Content-Type: application/json" \
  -d '{"project": {"id": 123}, "after": "HEAD"}'

# Search Oracle
curl -X POST http://localhost:8080/tool \
  -H "Content-Type: application/json" \
  -d '{"tool_name": "oracle_search", "tool_input": {"project_id": 123, "query": "session invalidation"}}'
```

---

## Troubleshooting

**Flow not triggering on label:**
Check Automate → Flows → the conductor flow is enabled.
Check the label name is exactly: `agentcore::run`

**Oracle not finding results:**
Check the Cloud Run service is running: GCP Console → Cloud Run → agentcore-oracle-indexer
Check the webhook fired: Settings → Webhooks → Recent deliveries

**Tests failing:**
All tests use mocked GCP/GitLab — they should pass without credentials.
If failing: `pip install -r requirements.txt` first.

**Revert webhook not responding:**
Check Automate → Sessions for the session ID.
The Ledger webhook server must be running (deploy via CI or run locally).

---

## What makes this submission stand out

1. **9 custom public agents** — not 1, not 2 — 9 fully defined agents
2. **2 custom flows** — Conductor + Conference Room
3. **4 innovative features nobody else has:**
   - EcoGuard Green Agent (qualifies for $3,000 prize)
   - Sprint Prophet pre-sprint risk prediction
   - Auto-Healer automatic bug fixing
   - Cross-Sprint Memory learning
4. **Real Google Cloud:** Firestore + Vertex AI + Cloud Run + Workload Identity
5. **Real Anthropic:** Haiku + Sonnet + Opus with strategic routing
6. **Fully reversible:** every agent action checkpointed, any session can be rolled back
7. **Demo moment:** `/agentcore revert` → 47 checkpoints undone in 3 seconds

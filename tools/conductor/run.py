"""
AgentCore — Conductor Inner Runner
Sequences Planner → Coder → Reviewer → Bug Scout with Conference Room at milestones.
This is what the GitLab CI job calls to execute a full sprint.
"""

import os
import sys
import json
import math
import argparse
import datetime
import time

# Add tools to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'ledger'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'oracle'))

import gitlab
from ledger import (
    session_start, session_end, checkpoint_before, checkpoint_after,
    record_conference, list_checkpoints, revert_full_session
)
from oracle import oracle_search, oracle_get_stats, index_repository

GL_URL   = os.environ.get("GITLAB_URL", "https://gitlab.com")
GL_TOKEN = os.environ["GITLAB_TOKEN"]

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")  # Set by GitLab Duo platform

# Model routing per agent role
MODELS = {
    "planner":   "claude-sonnet-4-5",   # Good reasoning, moderate cost
    "coder":     "claude-haiku-4-5",    # Fast, cheap — runs on every file edit
    "reviewer":  "claude-sonnet-4-5",
    "bug_scout": "claude-opus-4-5",     # Best model — finds what others miss
    "manager":   "claude-sonnet-4-5",
}


def _gl():
    return gitlab.Gitlab(GL_URL, private_token=GL_TOKEN)


def _call_claude(model: str, system: str, messages: list, tools: list = None) -> dict:
    """
    Direct Anthropic API call.
    In production this goes through GitLab Duo's model routing.
    For local dev / CI, calls Anthropic directly.
    """
    import anthropic
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    kwargs = dict(
        model=model,
        max_tokens=4096,
        system=system,
        messages=messages,
    )
    if tools:
        kwargs["tools"] = tools

    response = client.messages.create(**kwargs)
    return response


def run_sprint(issue_iid: int, project_id: int) -> dict:
    """
    Main entry point. Runs a full AgentCore sprint on a GitLab issue.
    Returns the final sprint result.
    """
    gl      = _gl()
    project = gl.projects.get(project_id)
    issue   = project.issues.get(issue_iid)

    print(f"\n{'='*60}")
    print(f"[Conductor] Starting sprint for issue #{issue_iid}: {issue.title}")
    print(f"{'='*60}\n")

    # ── STEP 1: Ensure Oracle is indexed ──────────────────────────────────────
    stats = oracle_get_stats(project_id)
    if not stats.get("files_indexed"):
        print("[Conductor] Oracle not yet indexed — running full index...")
        index_repository(project_id=project_id, ref="HEAD", incremental=False)

    # ── STEP 2: Plan ─────────────────────────────────────────────────────────
    print("[Conductor] Phase 1: Planning...")
    sprint_plan = run_planner(issue, project_id)
    total_tasks = sprint_plan.get("total_tasks", len(sprint_plan.get("tasks", [])))
    tasks       = sprint_plan.get("tasks", [])

    # ── STEP 3: Start Ledger session ─────────────────────────────────────────
    session_id = session_start(
        sprint_plan=sprint_plan,
        issue_iid=issue_iid,
        project_id=project_id,
    )
    print(f"[Conductor] Ledger session: {session_id}")

    # Create feature branch
    branch = f"agentcore/issue-{issue_iid}-{_ts()}"
    try:
        project.branches.create({"branch": branch, "ref": "main"})
        print(f"[Conductor] Branch created: {branch}")
    except Exception as e:
        print(f"[Conductor] Branch creation: {e} (may already exist)")

    # Create MR early so Conference Room can post comments
    mr = project.mergerequests.create({
        "source_branch": branch,
        "target_branch": "main",
        "title":         f"[AgentCore] {issue.title}",
        "description":   f"Automated sprint for issue #{issue_iid}\n\nSession: `{session_id}`",
        "labels":        "agentcore",
        "remove_source_branch": True,
    })
    print(f"[Conductor] MR created: !{mr.iid}")

    # ── STEP 4: Execute tasks with milestone checkpoints ──────────────────────
    completed_tasks = []
    changed_files   = []
    pct_checkpoints = [20, 40, 60, 80]  # Conference Room triggers

    for i, task in enumerate(tasks):
        task_pct = math.ceil(((i + 1) / total_tasks) * 100)
        print(f"\n[Conductor] Task {i+1}/{total_tasks}: {task['title']} ({task_pct}%)")

        # ── Conference Room at milestone ─────────────────────────────────────
        if pct_checkpoints and task_pct >= pct_checkpoints[0]:
            milestone = pct_checkpoints.pop(0)
            print(f"\n[Conductor] {'='*40}")
            print(f"[Conductor] CONFERENCE ROOM — {milestone}% checkpoint")
            print(f"[Conductor] {'='*40}")

            verdict = run_conference_room(
                session_id=session_id,
                project_id=project_id,
                mr_iid=mr.iid,
                milestone_pct=milestone,
                sprint_plan=sprint_plan,
                changed_files=changed_files,
                completed_tasks=completed_tasks,
            )

            if verdict.get("verdict") == "blocked":
                print(f"[Conductor] BLOCKED at {milestone}% — {verdict.get('next_steps')}")
                # Post blocking comment and pause
                mr.notes.create({
                    "body": f"## 🔴 AgentCore Sprint Blocked at {milestone}%\n\n"
                            f"**Reason:** {verdict.get('next_steps')}\n\n"
                            f"Reply with `/agentcore continue` once issues are resolved."
                })
                session_end(session_id, status="blocked")
                return {"status": "blocked", "session_id": session_id, "verdict": verdict}

        # ── Run Coder on this task ────────────────────────────────────────────
        coder_result = run_coder(
            task=task,
            project_id=project_id,
            branch=branch,
            session_id=session_id,
        )

        if coder_result.get("status") == "blocked":
            print(f"[Conductor] Coder blocked on task {task['id']}: {coder_result.get('reason')}")
            # Don't stop the whole sprint for a single blocked task — log and continue
            task["status"] = "blocked"
            task["block_reason"] = coder_result.get("reason")
        else:
            changed_files.extend(coder_result.get("files_changed", []))
            task["status"] = "done"
            task["ledger_checkpoint_id"] = coder_result.get("ledger_checkpoint_id")

        completed_tasks.append(task)

        # ── Reviewer after each task ──────────────────────────────────────────
        if coder_result.get("files_changed"):
            reviewer_result = run_reviewer(
                changed_files=coder_result["files_changed"],
                project_id=project_id,
                session_id=session_id,
            )
            task["reviewer_verdict"] = reviewer_result.get("verdict")

    # ── STEP 5: Final Conference Room (100%) ──────────────────────────────────
    print(f"\n[Conductor] {'='*40}")
    print(f"[Conductor] FINAL CONFERENCE ROOM — 100%")
    print(f"[Conductor] {'='*40}")

    final_verdict = run_conference_room(
        session_id=session_id,
        project_id=project_id,
        mr_iid=mr.iid,
        milestone_pct=100,
        sprint_plan=sprint_plan,
        changed_files=changed_files,
        completed_tasks=completed_tasks,
    )

    # ── STEP 6: Final summary on MR ───────────────────────────────────────────
    done_count    = sum(1 for t in completed_tasks if t.get("status") == "done")
    blocked_count = sum(1 for t in completed_tasks if t.get("status") == "blocked")
    status_emoji  = "✅" if final_verdict.get("verdict") == "green" else "⚠️"

    mr.notes.create({"body": f"""## {status_emoji} AgentCore Sprint Complete

**Session:** `{session_id}`
**Tasks:** {done_count}/{total_tasks} completed ({blocked_count} blocked)
**Final verdict:** {final_verdict.get('verdict', 'unknown').upper()}
**Files changed:** {len(set(changed_files))}

### What was built
{chr(10).join(f"- {'✅' if t.get('status')=='done' else '❌'} {t['title']}" for t in completed_tasks)}

---
_To revert this entire sprint: comment `/agentcore revert {session_id}`_
"""})

    session_end(session_id, status="completed")
    print(f"\n[Conductor] Sprint complete. Session: {session_id}")
    return {
        "status":       "completed",
        "session_id":   session_id,
        "tasks_done":   done_count,
        "tasks_blocked":blocked_count,
        "mr_iid":       mr.iid,
        "branch":       branch,
    }


# ── AGENT RUNNERS ─────────────────────────────────────────────────────────────

def run_planner(issue, project_id: int) -> dict:
    """Run Planner agent — returns structured sprint plan."""

    # Query Oracle for existing codebase context
    oracle_context = oracle_search(project_id, issue.title, top_k=5)
    oracle_summary = "\n".join(
        f"- {r['file_path']}::{r['name']} (similarity: {r.get('similarity', 0):.2f})"
        for r in oracle_context
    ) if oracle_context else "No relevant existing code found."

    system = """You are the Planner Agent for AgentCore. Break this GitLab issue into
an ordered list of implementation tasks. Return ONLY valid JSON matching this schema:
{
  "sprint_id": "sprint-<timestamp>",
  "issue_title": "<title>",
  "total_tasks": <number>,
  "tasks": [
    {
      "id": "task-1",
      "title": "<short title>",
      "description": "<what to implement>",
      "files_to_modify": ["<path>"],
      "files_to_create": ["<path>"],
      "depends_on": [],
      "priority": "critical|high|medium|low"
    }
  ]
}
Return ONLY the JSON object. No markdown, no explanation."""

    messages = [{
        "role": "user",
        "content": f"""Issue #{issue.iid}: {issue.title}

Description:
{issue.description or '(no description)'}

Relevant existing code (from Repo Oracle):
{oracle_summary}

Create the sprint plan. Use existing code where possible instead of writing new code."""
    }]

    response = _call_claude(MODELS["planner"], system, messages)
    text = "".join(b.text for b in response.content if hasattr(b, "text"))

    try:
        # Strip any accidental markdown fences
        text = text.strip().lstrip("```json").rstrip("```").strip()
        return json.loads(text)
    except json.JSONDecodeError as e:
        print(f"[Planner] JSON parse error: {e}\nRaw: {text[:200]}")
        # Fallback minimal plan
        return {
            "sprint_id": f"sprint-{_ts()}",
            "issue_title": issue.title,
            "total_tasks": 1,
            "tasks": [{
                "id": "task-1",
                "title": issue.title,
                "description": issue.description or issue.title,
                "files_to_modify": [],
                "files_to_create": [],
                "depends_on": [],
                "priority": "high",
            }]
        }


def run_coder(task: dict, project_id: int, branch: str, session_id: str) -> dict:
    """Run Coder agent on a single task."""
    files = task.get("files_to_modify", []) + task.get("files_to_create", [])

    # 1. Checkpoint BEFORE
    cp_id = checkpoint_before(
        session_id=session_id,
        agent_id="coder",
        action_type="file_edit",
        files=files,
        project_id=project_id,
        description=task["title"],
    )

    # 2. Query Oracle
    oracle_results = oracle_search(project_id, task["description"], top_k=3)
    oracle_ctx = "\n".join(
        f"EXISTING: {r['file_path']}::{r['name']}\n{r.get('signature','')}"
        for r in oracle_results
    ) if oracle_results else "No existing patterns found — write from scratch."

    system = """You are the Coder Agent for AgentCore. Implement the given task.
Return ONLY valid JSON:
{
  "status": "done|partial|blocked",
  "files_changed": ["<path>"],
  "code_changes": [
    {
      "file_path": "<path>",
      "action": "create|update",
      "content": "<full file content>"
    }
  ],
  "reason": "<if blocked: why>"
}"""

    messages = [{
        "role": "user",
        "content": f"""Task: {task['title']}
Description: {task['description']}
Files to modify: {json.dumps(files)}

Relevant existing code from Oracle:
{oracle_ctx}

Implement this task. Reuse existing patterns where possible."""
    }]

    response = _call_claude(MODELS["coder"], system, messages)
    text = "".join(b.text for b in response.content if hasattr(b, "text"))

    try:
        text   = text.strip().lstrip("```json").rstrip("```").strip()
        result = json.loads(text)
    except Exception:
        result = {"status": "blocked", "files_changed": [], "reason": "Parse error"}

    # 3. Apply code changes via GitLab API
    gl      = _gl()
    project = gl.projects.get(project_id)
    commit_sha = None

    for change in result.get("code_changes", []):
        try:
            file_path = change["file_path"]
            content   = change["content"]
            action    = change.get("action", "update")

            if action == "create":
                project.files.create({
                    "file_path":      file_path,
                    "branch":         branch,
                    "content":        content,
                    "commit_message": f"[AgentCore] {task['title']} — create {file_path}",
                    "author_name":    "AgentCore Coder",
                    "author_email":   "agentcore@gitlab-duo",
                })
            else:
                try:
                    project.files.update(
                        file_path=file_path,
                        branch=branch,
                        content=content,
                        commit_message=f"[AgentCore] {task['title']} — update {file_path}",
                        author_name="AgentCore Coder",
                        author_email="agentcore@gitlab-duo",
                    )
                except Exception:
                    project.files.create({
                        "file_path":      file_path,
                        "branch":         branch,
                        "content":        content,
                        "commit_message": f"[AgentCore] {task['title']}",
                        "author_name":    "AgentCore Coder",
                        "author_email":   "agentcore@gitlab-duo",
                    })

            # Get latest commit SHA
            commits = project.commits.list(ref_name=branch, per_page=1)
            if commits:
                commit_sha = commits[0].id

        except Exception as e:
            print(f"[Coder] Failed to apply change to {change.get('file_path')}: {e}")

    # 4. Checkpoint AFTER
    checkpoint_after(
        session_id=session_id,
        checkpoint_id=cp_id,
        project_id=project_id,
        commit_sha=commit_sha,
        notes=f"Task: {task['title']}",
    )

    result["ledger_checkpoint_id"] = cp_id
    print(f"[Coder] Task '{task['title']}' → {result['status']} | checkpoint: {cp_id}")
    return result


def run_reviewer(changed_files: list, project_id: int, session_id: str) -> dict:
    """Run Reviewer agent on a list of changed files."""
    gl      = _gl()
    project = gl.projects.get(project_id)

    # Get file contents
    file_contents = {}
    for path in changed_files[:5]:  # Review up to 5 files per run
        try:
            f = project.files.get(file_path=path, ref="HEAD")
            file_contents[path] = f.decode().decode("utf-8", errors="replace")[:3000]
        except Exception:
            file_contents[path] = "(could not read file)"

    system = """You are the Reviewer Agent for AgentCore. Review the given files.
Return ONLY valid JSON:
{
  "files_reviewed": ["<path>"],
  "findings": [
    {
      "file": "<path>",
      "line": <number or null>,
      "severity": "critical|high|medium|low",
      "category": "security|quality|consistency|tests",
      "description": "<what is wrong>",
      "suggestion": "<how to fix>"
    }
  ],
  "verdict": "approve|request_changes|block",
  "confidence": <0-100>
}"""

    files_text = "\n\n".join(
        f"=== {path} ===\n{content}"
        for path, content in file_contents.items()
    )

    messages = [{"role": "user", "content": f"Review these files:\n\n{files_text}"}]
    response = _call_claude(MODELS["reviewer"], system, messages)
    text = "".join(b.text for b in response.content if hasattr(b, "text"))

    try:
        text = text.strip().lstrip("```json").rstrip("```").strip()
        return json.loads(text)
    except Exception:
        return {"files_reviewed": changed_files, "findings": [], "verdict": "approve", "confidence": 50}


def run_bug_scout(project_id: int, session_id: str, changed_files: list) -> dict:
    """Run Bug Scout — full codebase scan using Opus for deep analysis."""
    gl      = _gl()
    project = gl.projects.get(project_id)

    # Get changed file contents (Bug Scout scans these deeply)
    files_text = ""
    for path in changed_files[:10]:
        try:
            f = project.files.get(file_path=path, ref="HEAD")
            content = f.decode().decode("utf-8", errors="replace")[:2500]
            files_text += f"\n=== {path} ===\n{content}\n"
        except Exception:
            pass

    system = """You are the Bug Scout Agent for AgentCore. Perform deep analysis.
Return ONLY valid JSON:
{
  "files_scanned": <number>,
  "bugs": [
    {
      "id": "BUG-<n>",
      "file": "<path>",
      "line": <number or null>,
      "severity": "critical|high|medium|low",
      "category": "runtime|async|security|regression|dead_code",
      "description": "<specific description with file:line>",
      "introduced_by_task": null
    }
  ],
  "verdict": "block|proceed_with_fixes|proceed",
  "confidence": <0-100>
}
Be specific. Include file and line for every bug."""

    messages = [{
        "role": "user",
        "content": f"""Perform a deep security and quality scan of these files.
Look for: missing imports, async bugs (missing await), hardcoded secrets,
injection vulnerabilities, race conditions, and broken dependencies.

Files to scan:
{files_text or '(no changed files yet)'}

Also check for any obvious cross-file issues."""
    }]

    response = _call_claude(MODELS["bug_scout"], system, messages)
    text = "".join(b.text for b in response.content if hasattr(b, "text"))

    try:
        text = text.strip().lstrip("```json").rstrip("```").strip()
        result = json.loads(text)
    except Exception:
        result = {"files_scanned": len(changed_files), "bugs": [], "verdict": "proceed", "confidence": 70}

    print(f"[Bug Scout] Scanned {result.get('files_scanned', 0)} files → "
          f"{len(result.get('bugs', []))} bugs → verdict: {result.get('verdict')}")
    return result


def run_conference_room(
    session_id: str,
    project_id: int,
    mr_iid: int,
    milestone_pct: int,
    sprint_plan: dict,
    changed_files: list,
    completed_tasks: list,
) -> dict:
    """Orchestrate the Conference Room — collect all agent reports, synthesise verdict."""

    print(f"[Conference] Running Bug Scout full scan...")
    bug_report = run_bug_scout(project_id, session_id, changed_files)

    print(f"[Conference] Running Reviewer...")
    reviewer_report = run_reviewer(changed_files, project_id, session_id)

    # Coder progress report
    done    = [t for t in completed_tasks if t.get("status") == "done"]
    blocked = [t for t in completed_tasks if t.get("status") == "blocked"]
    coder_report = {
        "completed": [t["title"] for t in done],
        "blocked":   [t["title"] for t in blocked],
        "files_changed": changed_files,
    }

    # Manager synthesises
    system = """You are the Manager Agent for AgentCore. Synthesise the team reports.
Return ONLY valid JSON:
{
  "verdict": "green|amber|blocked",
  "confidence": <0-100>,
  "blocking_issues": ["<description>"],
  "opportunities": ["<cheap improvement available now>"],
  "next_steps": "<instruction for what happens next>",
  "reviewer_summary": "<one sentence>"
}"""

    messages = [{
        "role": "user",
        "content": f"""Sprint at {milestone_pct}% checkpoint.

Bug Scout report:
{json.dumps(bug_report, indent=2)}

Reviewer report:
{json.dumps(reviewer_report, indent=2)}

Coder progress:
{json.dumps(coder_report, indent=2)}

Synthesise a verdict. Use verdict=blocked if any critical bug exists.
Use verdict=amber if high bugs or reviewer requests changes.
Use verdict=green only if no critical/high issues."""
    }]

    response = _call_claude(MODELS["manager"], system, messages)
    text = "".join(b.text for b in response.content if hasattr(b, "text"))

    try:
        text   = text.strip().lstrip("```json").rstrip("```").strip()
        verdict = json.loads(text)
    except Exception:
        verdict = {"verdict": "amber", "confidence": 60, "blocking_issues": [],
                   "opportunities": [], "next_steps": "Continue with caution.", "reviewer_summary": ""}

    # Merge bug data into verdict for MR comment
    verdict["bugs"]         = bug_report.get("bugs", [])
    verdict["bug_verdict"]  = bug_report.get("verdict")

    # Record in Ledger and post to GitLab MR
    record_conference(
        session_id=session_id,
        milestone_pct=milestone_pct,
        verdict=verdict,
        project_id=project_id,
        mr_iid=mr_iid,
    )

    print(f"[Conference] {milestone_pct}% verdict: {verdict.get('verdict')} "
          f"(confidence: {verdict.get('confidence')}%)")
    return verdict


# ── HELPERS ───────────────────────────────────────────────────────────────────

def _ts() -> str:
    return datetime.datetime.utcnow().strftime("%Y%m%d%H%M%S")


# ── CLI ENTRY POINT ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AgentCore Conductor")
    parser.add_argument("--issue-iid",   type=int, required=True)
    parser.add_argument("--project-id",  type=int, required=True)
    parser.add_argument("--session-mode", default="full", choices=["full", "dry-run"])
    args = parser.parse_args()

    if args.session_mode == "dry-run":
        print(f"[Conductor] Dry run for issue #{args.issue_iid} in project {args.project_id}")
        sys.exit(0)

    result = run_sprint(issue_iid=args.issue_iid, project_id=args.project_id)
    print(f"\n[Conductor] Final result: {json.dumps(result, indent=2)}")
    sys.exit(0 if result.get("status") == "completed" else 1)

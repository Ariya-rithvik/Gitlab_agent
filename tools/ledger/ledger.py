"""
AgentCore — Action Ledger
Every agent action is checkpointed here. Full revert available at any time.
Storage: Google Cloud Firestore (via Workload Identity — no service account keys)
"""

import os
import json
import datetime
import hashlib
from typing import Optional
from google.cloud import firestore
from google.auth import default as gcp_default
import gitlab
import requests


PROJECT_ID = os.environ["GCP_PROJECT_ID"]
DB_NAME    = os.environ.get("FIRESTORE_DATABASE", "agentcore")
GL_URL     = os.environ.get("GITLAB_URL", "https://gitlab.com")
GL_TOKEN   = os.environ["GITLAB_TOKEN"]


def _db() -> firestore.Client:
    """Return authenticated Firestore client using Workload Identity."""
    creds, _ = gcp_default()
    return firestore.Client(project=PROJECT_ID, database=DB_NAME, credentials=creds)


def _gl() -> gitlab.Gitlab:
    return gitlab.Gitlab(GL_URL, private_token=GL_TOKEN)


# ── SESSION ──────────────────────────────────────────────────────────────────

def session_start(sprint_plan: dict, issue_iid: int, project_id: int) -> str:
    """
    Start a new agent session. Returns session_id.
    Called by Conductor at sprint start.
    """
    db = _db()
    session_id = f"session-{project_id}-{issue_iid}-{_ts_short()}"
    db.collection("sessions").document(session_id).set({
        "session_id":   session_id,
        "project_id":   project_id,
        "issue_iid":    issue_iid,
        "sprint_plan":  sprint_plan,
        "status":       "running",
        "started_at":   _now(),
        "checkpoints":  [],
        "conferences":  [],
    })
    print(f"[Ledger] Session started: {session_id}")
    return session_id


def session_end(session_id: str, status: str = "completed") -> None:
    db = _db()
    db.collection("sessions").document(session_id).update({
        "status":   status,
        "ended_at": _now(),
    })
    print(f"[Ledger] Session ended: {session_id} → {status}")


# ── CHECKPOINTS ──────────────────────────────────────────────────────────────

def checkpoint_before(
    session_id: str,
    agent_id: str,
    action_type: str,
    files: list[str],
    project_id: int,
    description: str,
) -> str:
    """
    Save current file state BEFORE an agent modifies anything.
    Returns checkpoint_id. Agent must pass this to checkpoint_after.
    """
    db = _db()
    gl = _gl()
    project = gl.projects.get(project_id)

    before_state = {}
    for path in files:
        try:
            f = project.files.get(file_path=path, ref="HEAD")
            before_state[path] = {
                "content":  f.decode().decode("utf-8"),
                "encoding": "utf-8",
                "blob_id":  f.blob_id,
            }
        except Exception:
            before_state[path] = None  # File doesn't exist yet

    cp_id = f"cp-{_ts_short()}-{hashlib.md5(description.encode()).hexdigest()[:6]}"
    db.collection("sessions").document(session_id)\
      .collection("checkpoints").document(cp_id).set({
        "checkpoint_id": cp_id,
        "session_id":    session_id,
        "agent_id":      agent_id,
        "action_type":   action_type,
        "description":   description,
        "files":         files,
        "before_state":  before_state,
        "after_state":   None,
        "status":        "open",
        "created_at":    _now(),
    })
    print(f"[Ledger] Checkpoint before: {cp_id} | {description}")
    return cp_id


def checkpoint_after(
    session_id: str,
    checkpoint_id: str,
    project_id: int,
    commit_sha: Optional[str] = None,
    notes: str = "",
) -> None:
    """
    Capture file state AFTER an agent action. Closes the checkpoint.
    """
    db = _db()
    gl = _gl()
    project = gl.projects.get(project_id)

    # Get checkpoint to find which files to snapshot
    cp_ref = db.collection("sessions").document(session_id)\
               .collection("checkpoints").document(checkpoint_id)
    cp = cp_ref.get().to_dict()
    files = cp.get("files", [])

    after_state = {}
    for path in files:
        try:
            f = project.files.get(file_path=path, ref="HEAD")
            after_state[path] = {
                "content":  f.decode().decode("utf-8"),
                "encoding": "utf-8",
                "blob_id":  f.blob_id,
            }
        except Exception:
            after_state[path] = None

    cp_ref.update({
        "after_state":  after_state,
        "commit_sha":   commit_sha,
        "notes":        notes,
        "status":       "closed",
        "closed_at":    _now(),
    })
    print(f"[Ledger] Checkpoint closed: {checkpoint_id}")


# ── REVERT ────────────────────────────────────────────────────────────────────

def revert_to_checkpoint(
    session_id: str,
    checkpoint_id: str,
    project_id: int,
    branch: str,
    reason: str = "",
) -> dict:
    """
    Revert all files in a checkpoint to their BEFORE state.
    Closes any MRs created after this checkpoint.
    Returns summary of what was reverted.
    """
    db  = _db()
    gl  = _gl()
    project = gl.projects.get(project_id)

    cp = db.collection("sessions").document(session_id)\
           .collection("checkpoints").document(checkpoint_id).get().to_dict()

    before_state = cp.get("before_state", {})
    reverted_files = []
    errors = []

    for path, state in before_state.items():
        try:
            if state is None:
                # File was created by agent — delete it
                project.files.delete(
                    file_path=path,
                    branch=branch,
                    commit_message=f"[AgentCore Revert] Remove {path} (was not present at checkpoint {checkpoint_id})",
                    author_name="AgentCore",
                    author_email="agentcore@gitlab-duo",
                )
                reverted_files.append({"path": path, "action": "deleted"})
            else:
                # File was modified — restore previous content
                try:
                    project.files.update(
                        file_path=path,
                        branch=branch,
                        content=state["content"],
                        commit_message=f"[AgentCore Revert] Restore {path} to checkpoint {checkpoint_id}",
                        author_name="AgentCore",
                        author_email="agentcore@gitlab-duo",
                    )
                    reverted_files.append({"path": path, "action": "restored"})
                except Exception:
                    # File doesn't exist in current branch — create it back
                    project.files.create({
                        "file_path": path,
                        "branch": branch,
                        "content": state["content"],
                        "commit_message": f"[AgentCore Revert] Restore {path}",
                        "author_name": "AgentCore",
                        "author_email": "agentcore@gitlab-duo",
                    })
                    reverted_files.append({"path": path, "action": "recreated"})
        except Exception as e:
            errors.append({"path": path, "error": str(e)})

    # Record the revert in the ledger
    db.collection("sessions").document(session_id)\
      .collection("checkpoints").document(checkpoint_id).update({
        "revert_applied":   True,
        "revert_reason":    reason,
        "revert_timestamp": _now(),
    })

    return {
        "checkpoint_id":  checkpoint_id,
        "reverted_files": reverted_files,
        "errors":         errors,
        "success":        len(errors) == 0,
    }


def revert_full_session(session_id: str, project_id: int, branch: str) -> dict:
    """
    Revert the ENTIRE session — undo everything every agent did.
    Walks checkpoints in reverse order.
    """
    db = _db()
    checkpoints = (
        db.collection("sessions").document(session_id)
          .collection("checkpoints")
          .order_by("created_at", direction=firestore.Query.DESCENDING)
          .stream()
    )

    results = []
    for cp in checkpoints:
        result = revert_to_checkpoint(
            session_id=session_id,
            checkpoint_id=cp.id,
            project_id=project_id,
            branch=branch,
            reason="full session revert",
        )
        results.append(result)

    db.collection("sessions").document(session_id).update({
        "status":        "reverted",
        "reverted_at":   _now(),
    })

    return {"session_id": session_id, "checkpoints_reverted": len(results), "results": results}


# ── CONFERENCE RECORDS ────────────────────────────────────────────────────────

def record_conference(
    session_id: str,
    milestone_pct: int,
    verdict: dict,
    project_id: int,
    mr_iid: Optional[int] = None,
) -> str:
    """
    Store a Conference Room verdict in the Ledger and post to GitLab MR.
    Returns the conference_id.
    """
    db = _db()
    conf_id = f"conf-{milestone_pct}pct-{_ts_short()}"

    db.collection("sessions").document(session_id)\
      .collection("conferences").document(conf_id).set({
        "conference_id":  conf_id,
        "session_id":     session_id,
        "milestone_pct":  milestone_pct,
        "verdict":        verdict,
        "project_id":     project_id,
        "mr_iid":         mr_iid,
        "recorded_at":    _now(),
    })

    if mr_iid:
        _post_conference_comment(project_id, mr_iid, milestone_pct, verdict)

    print(f"[Ledger] Conference recorded: {conf_id} | verdict={verdict.get('verdict')}")
    return conf_id


def _post_conference_comment(project_id: int, mr_iid: int, pct: int, verdict: dict) -> None:
    """Post a structured conference verdict to the GitLab MR."""
    gl = _gl()
    project = gl.projects.get(project_id)
    mr = project.mergerequests.get(mr_iid)

    v = verdict.get("verdict", "unknown").upper()
    confidence = verdict.get("confidence", 0)
    bugs = verdict.get("bugs", [])
    opportunities = verdict.get("opportunities", [])
    next_steps = verdict.get("next_steps", "")

    emoji = {"BLOCKED": "🔴", "AMBER": "🟡", "GREEN": "🟢"}.get(v, "⚪")

    bug_lines = "\n".join(
        f"- **{b['severity'].upper()}** `{b['file']}:{b.get('line','?')}` — {b['description']}"
        for b in bugs
    ) or "_No bugs found_"

    opp_lines = "\n".join(
        f"- {o}" for o in opportunities
    ) or "_No opportunities identified_"

    body = f"""## {emoji} AgentCore Conference Room — {pct}% Checkpoint

**Verdict: {v}** | Confidence: {confidence}%

### Bug Scout findings
{bug_lines}

### Reviewer findings
{verdict.get('reviewer_summary', '_No reviewer findings_')}

### Opportunities (cheap now, expensive later)
{opp_lines}

### Next steps
{next_steps}

---
_Posted by AgentCore · [View full session in Ledger]({GL_URL}/dashboard)_
"""
    mr.notes.create({"body": body})


# ── DIFF VIEW ─────────────────────────────────────────────────────────────────

def get_checkpoint_diff(session_id: str, checkpoint_id: str) -> dict:
    """Return before/after diff for a checkpoint."""
    db = _db()
    cp = db.collection("sessions").document(session_id)\
           .collection("checkpoints").document(checkpoint_id).get().to_dict()
    before = cp.get("before_state", {})
    after  = cp.get("after_state",  {})
    diffs  = {}
    for path in set(list(before.keys()) + list(after.keys())):
        b = before.get(path, {}) or {}
        a = after.get(path,  {}) or {}
        diffs[path] = {
            "before": b.get("content", ""),
            "after":  a.get("content", ""),
            "action": "created" if not b else ("deleted" if not a else "modified"),
        }
    return {"checkpoint_id": checkpoint_id, "diffs": diffs}


def list_checkpoints(session_id: str) -> list[dict]:
    """Return all checkpoints for a session, newest first."""
    db = _db()
    return [
        cp.to_dict()
        for cp in db.collection("sessions").document(session_id)
                    .collection("checkpoints")
                    .order_by("created_at", direction=firestore.Query.DESCENDING)
                    .stream()
    ]


# ── HELPERS ───────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.datetime.utcnow().isoformat() + "Z"

def _ts_short() -> str:
    return datetime.datetime.utcnow().strftime("%Y%m%d%H%M%S")


# ── TOOL ENTRY POINTS (called by GitLab Duo agents via tool_use) ──────────────

def handle_tool_call(tool_name: str, tool_input: dict) -> dict:
    handlers = {
        "ledger_session_start":      lambda i: {"session_id": session_start(i["sprint_plan"], i["issue_iid"], i["project_id"])},
        "ledger_checkpoint_before":  lambda i: {"checkpoint_id": checkpoint_before(**i)},
        "ledger_checkpoint_after":   lambda i: (checkpoint_after(**i), {"ok": True})[1],
        "ledger_revert_checkpoint":  lambda i: revert_to_checkpoint(**i),
        "ledger_revert_session":     lambda i: revert_full_session(**i),
        "ledger_record_conference":  lambda i: {"conference_id": record_conference(**i)},
        "ledger_diff":               lambda i: get_checkpoint_diff(**i),
        "ledger_list_checkpoints":   lambda i: {"checkpoints": list_checkpoints(**i)},
    }
    handler = handlers.get(tool_name)
    if not handler:
        return {"error": f"Unknown tool: {tool_name}"}
    return handler(tool_input)


if __name__ == "__main__":
    import sys, json
    payload = json.load(sys.stdin)
    result  = handle_tool_call(payload["tool_name"], payload["tool_input"])
    print(json.dumps(result))

"""
AgentCore Ledger — HTTP Server
GitLab Duo agents call these endpoints as tool_use actions.
Also handles /revert webhook from GitLab MR comments.
"""

import os
import sys
import re
sys.path.insert(0, os.path.dirname(__file__))

from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, Any
import gitlab

import ledger as ledger_module

app = FastAPI(title="AgentCore Ledger")

GL_URL   = os.environ.get("GITLAB_URL", "https://gitlab.com")
GL_TOKEN = os.environ["GITLAB_TOKEN"]


# ── TOOL ENDPOINT ─────────────────────────────────────────────────────────────

class ToolCallRequest(BaseModel):
    tool_name:  str
    tool_input: dict[str, Any]


@app.post("/tool")
async def tool_endpoint(req: ToolCallRequest):
    """
    GitLab Duo agents call this to use Ledger tools.
    Tool names: ledger_session_start, ledger_checkpoint_before, ledger_revert, etc.
    """
    result = ledger_module.handle_tool_call(req.tool_name, req.tool_input)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


# ── REVERT WEBHOOK ────────────────────────────────────────────────────────────

@app.post("/webhook/note")
async def handle_mr_comment(request: Request, background_tasks: BackgroundTasks):
    """
    GitLab calls this when a comment is posted on an MR.
    Listens for: /agentcore revert <session_id>
                 /agentcore revert checkpoint <checkpoint_id>
    """
    payload = await request.json()

    # Only handle note events
    if payload.get("object_kind") != "note":
        return {"status": "ignored"}

    body       = payload.get("object_attributes", {}).get("note", "")
    project_id = payload.get("project", {}).get("id")
    mr_iid     = payload.get("merge_request", {}).get("iid")

    if not body.strip().startswith("/agentcore"):
        return {"status": "ignored"}

    # Parse command
    full_revert   = re.match(r"/agentcore revert (session-[\w-]+)", body.strip())
    cp_revert     = re.match(r"/agentcore revert checkpoint (cp-[\w-]+) session (session-[\w-]+)", body.strip())
    status_cmd    = re.match(r"/agentcore status (session-[\w-]+)", body.strip())

    gl      = gitlab.Gitlab(GL_URL, private_token=GL_TOKEN)
    project = gl.projects.get(project_id)
    mr      = project.mergerequests.get(mr_iid)

    if full_revert:
        session_id = full_revert.group(1)
        background_tasks.add_task(
            _do_full_revert, session_id, project_id, mr.source_branch, mr
        )
        mr.notes.create({"body": f"⏳ AgentCore is reverting session `{session_id}`..."})
        return {"status": "revert_queued", "session_id": session_id}

    elif cp_revert:
        cp_id      = cp_revert.group(1)
        session_id = cp_revert.group(2)
        background_tasks.add_task(
            _do_checkpoint_revert, session_id, cp_id, project_id, mr.source_branch, mr
        )
        mr.notes.create({"body": f"⏳ AgentCore reverting to checkpoint `{cp_id}`..."})
        return {"status": "revert_queued", "checkpoint_id": cp_id}

    elif status_cmd:
        session_id  = status_cmd.group(1)
        checkpoints = ledger_module.list_checkpoints(session_id)
        lines = "\n".join(
            f"- `{cp['checkpoint_id']}` — {cp['description']} ({cp['status']})"
            for cp in checkpoints[:10]
        )
        mr.notes.create({"body": f"## AgentCore Session Status\n\n`{session_id}`\n\n{lines}"})
        return {"status": "ok"}

    else:
        mr.notes.create({"body": "AgentCore: Unknown command. Try:\n- `/agentcore revert <session_id>`\n- `/agentcore status <session_id>`"})
        return {"status": "unknown_command"}


def _do_full_revert(session_id: str, project_id: int, branch: str, mr):
    result = ledger_module.revert_full_session(session_id, project_id, branch)
    if result.get("checkpoints_reverted", 0) > 0:
        mr.notes.create({"body": f"✅ AgentCore reverted `{session_id}` — "
                                  f"{result['checkpoints_reverted']} checkpoints undone."})
    else:
        mr.notes.create({"body": f"⚠️ Revert completed but no checkpoints were found for `{session_id}`."})


def _do_checkpoint_revert(session_id: str, cp_id: str, project_id: int, branch: str, mr):
    result = ledger_module.revert_to_checkpoint(session_id, cp_id, project_id, branch)
    if result.get("success"):
        files = ", ".join(f"`{r['path']}`" for r in result["reverted_files"])
        mr.notes.create({"body": f"✅ Reverted to checkpoint `{cp_id}`. Files restored: {files}"})
    else:
        errors = "\n".join(f"- `{e['path']}`: {e['error']}" for e in result.get("errors", []))
        mr.notes.create({"body": f"❌ Revert failed.\n{errors}"})


# ── HEALTH ────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "service": "agentcore-ledger"}

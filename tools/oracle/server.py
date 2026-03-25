"""
AgentCore Oracle — Cloud Run HTTP server
Receives GitLab push webhooks and triggers incremental re-indexing.
"""

import os
import hmac
import hashlib
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from oracle import index_repository, handle_tool_call

app = FastAPI(title="AgentCore Oracle Indexer")

WEBHOOK_SECRET = os.environ.get("GITLAB_WEBHOOK_SECRET", "")


def _verify_webhook(request_body: bytes, signature: str) -> bool:
    if not WEBHOOK_SECRET:
        return True  # Skip verification in dev
    expected = hmac.new(WEBHOOK_SECRET.encode(), request_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={expected}", signature)


@app.post("/webhook/push")
async def handle_push_webhook(request: Request, background_tasks: BackgroundTasks):
    """
    GitLab calls this on every push.
    Triggers incremental Oracle re-indexing in the background.
    """
    body = await request.body()
    sig  = request.headers.get("X-Gitlab-Token", "")
    if WEBHOOK_SECRET and sig != WEBHOOK_SECRET:
        raise HTTPException(status_code=401, detail="Invalid webhook token")

    payload = await request.json()
    project_id = payload.get("project", {}).get("id")
    ref        = payload.get("after", "HEAD")

    if not project_id:
        raise HTTPException(status_code=400, detail="Missing project ID")

    background_tasks.add_task(index_repository, project_id=project_id, ref=ref, incremental=True)
    return {"status": "indexing_queued", "project_id": project_id, "ref": ref}


@app.post("/tool")
async def tool_endpoint(request: Request):
    """
    GitLab Duo agents call this endpoint to invoke Oracle tools.
    Input: { "tool_name": "oracle_search", "tool_input": { ... } }
    """
    payload = await request.json()
    result = handle_tool_call(
        tool_name=payload.get("tool_name", ""),
        tool_input=payload.get("tool_input", {}),
    )
    return result


@app.get("/health")
async def health():
    return {"status": "ok", "service": "agentcore-oracle"}

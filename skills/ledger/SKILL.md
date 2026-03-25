---
name: agentcore-ledger
description: Checkpoint every agent action in Google Cloud Firestore. Enables full session revert. Call before and after every file modification.
metadata:
  slash-command: enabled
---

# AgentCore Action Ledger

The Action Ledger checkpoints every agent action so that any session can be fully reverted.
It stores before/after file states, MR creations, and conference verdicts in Google Cloud Firestore.

## When to use this skill

Use this skill automatically whenever you:
- Are about to modify, create, or delete a file
- Have just completed a file modification
- Need to start a new sprint session
- Need to record a Conference Room verdict

## Checkpoint protocol

### Before modifying files

Call `ledger_checkpoint_before` with:
- `session_id`: current sprint session ID
- `agent_id`: your agent name (e.g. "coder", "reviewer")
- `action_type`: "file_edit", "file_create", "mr_create", "issue_comment"
- `files`: list of file paths you are about to touch
- `project_id`: numeric GitLab project ID
- `description`: short description of what you are about to do

Store the returned `checkpoint_id` — you need it after the action.

### After modifying files

Call `ledger_checkpoint_after` with:
- `session_id`, `checkpoint_id` from above
- `project_id`
- `commit_sha`: the commit SHA if you made a commit (optional)
- `notes`: what was actually done

## Revert commands

Users can revert via MR comment:
- `/agentcore revert <session_id>` — undo entire session
- `/agentcore revert checkpoint <cp_id> session <session_id>` — revert to specific point
- `/agentcore status <session_id>` — view all checkpoints

## Session start

At the beginning of every sprint, call `ledger_session_start` with:
- `sprint_plan`: the structured plan from Planner
- `issue_iid`: the GitLab issue IID
- `project_id`: numeric project ID

This returns a `session_id` that all agents share throughout the sprint.

## Storage

All data stored in **Google Cloud Firestore** database `agentcore`.
Collections: `sessions`, `sessions/{id}/checkpoints`, `sessions/{id}/conferences`.
Auth: Workload Identity Federation (keyless — no JSON keys needed).

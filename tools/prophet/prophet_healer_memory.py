"""
AgentCore Sprint Prophet
Pre-sprint risk prediction using Oracle hotspot analysis + Ledger history.
"""

import os, json, datetime
from google.cloud import firestore
from google.auth import default as gcp_default
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'oracle'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'ledger'))

PROJECT_ID = os.environ["GCP_PROJECT_ID"]
DB_NAME    = os.environ.get("FIRESTORE_DATABASE", "agentcore")


def _db():
    creds, _ = gcp_default()
    return firestore.Client(project=PROJECT_ID, database=DB_NAME, credentials=creds)


def analyse_sprint_risk(project_id: int, issue_title: str, issue_description: str) -> dict:
    """
    Analyse risk of a sprint before it starts.
    Returns risk score, hotspot files, historical patterns, and recommendations.
    """
    db = _db()
    risks = []
    recommendations = []
    hotspot_files = []

    # 1. Keyword-based risk factors from issue text
    combined_text = f"{issue_title} {issue_description}".lower()
    HIGH_RISK_KEYWORDS = {
        "auth": "Auth changes affect all protected routes",
        "session": "Session handling has history of async bugs",
        "token": "Token management is security-critical",
        "password": "Password handling requires security review",
        "migration": "Database migrations are irreversible",
        "permission": "Permission changes can break access control",
        "payment": "Payment code requires extra testing",
        "webhook": "Webhook handling has async complexity",
        "cache": "Cache invalidation is error-prone",
        "race": "Race condition risk flagged",
    }
    for keyword, reason in HIGH_RISK_KEYWORDS.items():
        if keyword in combined_text:
            risks.append({"factor": keyword, "reason": reason, "weight": 1.5})
            recommendations.append(f"Issue mentions '{keyword}' — {reason}")

    # 2. Historical block rate from past Conference Room verdicts
    past_verdicts = list(
        db.collection("conferences")
          .where("project_id", "==", project_id)
          .order_by("recorded_at", direction=firestore.Query.DESCENDING)
          .limit(20)
          .stream()
    )

    blocked_count = sum(1 for v in past_verdicts if v.to_dict().get("verdict", {}).get("verdict") == "blocked")
    block_rate = blocked_count / max(len(past_verdicts), 1)

    if block_rate > 0.5:
        risks.append({"factor": "high_historical_block_rate", "reason": f"{block_rate:.0%} of past sprints blocked", "weight": 2.0})

    # 3. Query Oracle for file hotspots (files mentioned in past reverts)
    past_sessions = list(
        db.collection("sessions")
          .where("project_id", "==", project_id)
          .where("status", "==", "reverted")
          .limit(10)
          .stream()
    )

    revert_files = {}
    for session in past_sessions:
        for cp in db.collection("sessions").document(session.id).collection("checkpoints").stream():
            for f in cp.to_dict().get("files", []):
                revert_files[f] = revert_files.get(f, 0) + 1

    hotspot_files = [f for f, count in sorted(revert_files.items(), key=lambda x: -x[1])[:5] if count > 0]
    if hotspot_files:
        recommendations.append(f"These files caused past reverts — review carefully: {', '.join(hotspot_files[:3])}")

    # 4. Common bug patterns from Memory
    common_bugs = list(
        db.collection("agentcore_memory")
          .where("project_id", "==", project_id)
          .where("type", "==", "bug_pattern")
          .order_by("seen_count", direction=firestore.Query.DESCENDING)
          .limit(5)
          .stream()
    )
    common_bug_names = [b.to_dict().get("title", "") for b in common_bugs]

    # 5. Compute risk score (0-10)
    base_score = 3.0
    keyword_score = min(len(risks) * 0.8, 4.0)
    historical_score = block_rate * 3.0
    risk_score = min(base_score + keyword_score + historical_score, 10.0)

    risk_level = "low" if risk_score < 4 else "medium" if risk_score < 7 else "high"

    return {
        "risk_score":        round(risk_score, 1),
        "risk_level":        risk_level,
        "risk_factors":      risks,
        "hotspot_files":     hotspot_files,
        "historical_block_rate": round(block_rate, 2),
        "common_bug_patterns": common_bug_names,
        "recommendations":   recommendations,
        "split_recommended": risk_score >= 8.0,
        "analysed_at":       _now(),
    }


def handle_tool_call(tool_name: str, tool_input: dict) -> dict:
    if tool_name == "prophet_analyse_risk":
        return analyse_sprint_risk(**tool_input)
    return {"error": f"Unknown tool: {tool_name}"}


# =============================================================================
# AUTO-HEALER
# =============================================================================

import re


def heal_bugs(
    session_id: str,
    project_id: int,
    branch: str,
    bugs: list[dict],
) -> dict:
    """
    Attempt to automatically fix bugs found by Bug Scout.
    Returns list of fixes applied and updated verdict.
    """
    import gitlab as gl_lib
    gl = gl_lib.Gitlab(os.environ.get("GITLAB_URL", "https://gitlab.com"), private_token=os.environ["GITLAB_TOKEN"])
    project = gl.projects.get(project_id)

    fixes = []
    for bug in bugs:
        severity = bug.get("severity", "low")
        category = bug.get("category", "unknown")

        # Only auto-fix low-risk patterns
        if severity in ("critical", "high") and category not in ("async", "dead_code"):
            fixes.append({"bug_id": bug["id"], "status": "needs_human", "reason": "severity requires human review"})
            continue

        fix_result = _attempt_fix(bug, project, branch, session_id, project_id)
        fixes.append(fix_result)

    auto_fixed = sum(1 for f in fixes if f["status"] == "fixed")
    needs_human = sum(1 for f in fixes if f["status"] == "needs_human")

    # Determine updated verdict
    remaining_critical = sum(
        1 for b, f in zip(bugs, fixes)
        if b.get("severity") == "critical" and f["status"] != "fixed"
    )
    remaining_high = sum(
        1 for b, f in zip(bugs, fixes)
        if b.get("severity") == "high" and f["status"] != "fixed"
    )

    if remaining_critical > 0:
        updated_verdict = "blocked"
    elif remaining_high > 0:
        updated_verdict = "amber"
    else:
        updated_verdict = "green"

    return {
        "bugs_received":    len(bugs),
        "auto_fixed":       auto_fixed,
        "needs_human":      needs_human,
        "fixes":            fixes,
        "updated_verdict":  updated_verdict,
    }


def _attempt_fix(bug: dict, project, branch: str, session_id: str, project_id: int) -> dict:
    """Attempt to fix a single bug. Returns fix result."""
    file_path = bug.get("file", "")
    category  = bug.get("category", "")
    desc      = bug.get("description", "")

    try:
        f = project.files.get(file_path=file_path, ref=branch)
        content = f.decode().decode("utf-8", errors="replace")
        fixed_content = content
        fix_applied = False
        fix_desc = ""

        if category == "async":
            # Fix missing await patterns
            patterns = [
                (r'(?<![a-zA-Z])session\.destroy\(\)', 'await session.destroy()'),
                (r'(?<![a-zA-Z])session\.save\(\)',    'await session.save()'),
                (r'(?<![a-zA-Z])session\.reload\(\)',  'await session.reload()'),
                (r'(?<![a-zA-Z])cache\.del\(',         'await cache.del('),
                (r'(?<![a-zA-Z])cache\.set\(',         'await cache.set('),
            ]
            for pattern, replacement in patterns:
                if re.search(pattern, fixed_content):
                    fixed_content = re.sub(pattern, replacement, fixed_content)
                    fix_applied = True
                    fix_desc = f"Added await to async call in {file_path}"
                    break

        elif category == "dead_code":
            # Remove clearly unused imports (simple heuristic)
            unused_import_match = re.search(r"import \{([^}]+)\} from '([^']+)'", desc)
            if unused_import_match:
                import_line = unused_import_match.group(0)
                if import_line in content:
                    fixed_content = content.replace(import_line + "\n", "")
                    fix_applied = True
                    fix_desc = f"Removed unused import in {file_path}"

        if fix_applied and fixed_content != content:
            project.files.update(
                file_path=file_path,
                branch=branch,
                content=fixed_content,
                commit_message=f"[AgentCore Auto-Healer] Fix {bug['id']}: {fix_desc}",
                author_name="AgentCore Auto-Healer",
                author_email="agentcore@gitlab-duo",
            )
            return {"bug_id": bug["id"], "status": "fixed", "fix_type": "auto_fix", "description": fix_desc, "test_passed": None}
        else:
            return {"bug_id": bug["id"], "status": "needs_human", "reason": "No auto-fix pattern matched"}

    except Exception as e:
        return {"bug_id": bug["id"], "status": "error", "reason": str(e)}


# =============================================================================
# CROSS-SPRINT MEMORY
# =============================================================================

def store_bug_pattern(project_id: int, bug: dict, session_id: str) -> str:
    """Store a confirmed bug as a learnable pattern."""
    db = _db()

    pattern_id = f"bug-{bug.get('category','unknown')}-{_slug(bug.get('description',''))}"
    existing = db.collection("agentcore_memory").document(f"{project_id}::{pattern_id}").get()

    if existing.exists:
        db.collection("agentcore_memory").document(f"{project_id}::{pattern_id}").update({
            "seen_count": firestore.Increment(1),
            "last_seen":  _now(),
        })
    else:
        db.collection("agentcore_memory").document(f"{project_id}::{pattern_id}").set({
            "pattern_id":    pattern_id,
            "project_id":    project_id,
            "type":          "bug_pattern",
            "title":         bug.get("description", "")[:80],
            "category":      bug.get("category"),
            "severity":      bug.get("severity"),
            "trigger_files": [bug.get("file", "")],
            "seen_count":    1,
            "first_seen":    _now(),
            "last_seen":     _now(),
            "session_ids":   [session_id],
        })

    return pattern_id


def get_relevant_memories(project_id: int, query: str, top_k: int = 5) -> list[dict]:
    """Retrieve memory patterns relevant to a given query or issue description."""
    db = _db()

    all_patterns = list(
        db.collection("agentcore_memory")
          .where("project_id", "==", project_id)
          .order_by("seen_count", direction=firestore.Query.DESCENDING)
          .limit(50)
          .stream()
    )

    query_lower = query.lower()
    scored = []
    for p in all_patterns:
        d = p.to_dict()
        title_lower = d.get("title", "").lower()
        files = " ".join(d.get("trigger_files", [])).lower()

        score = 0
        for word in query_lower.split():
            if word in title_lower: score += 2
            if word in files: score += 1

        score += d.get("seen_count", 0) * 0.5
        scored.append((score, d))

    scored.sort(key=lambda x: -x[0])
    return [d for _, d in scored[:top_k] if _ > 0]


def _slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower())[:30]


def _now() -> str:
    return datetime.datetime.utcnow().isoformat() + "Z"

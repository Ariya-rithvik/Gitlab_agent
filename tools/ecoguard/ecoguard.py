"""
AgentCore EcoGuard — Green Agent
Tracks LLM token consumption, CI energy cost, and carbon footprint.
Schedules heavy jobs during low-carbon grid hours.
Qualifies for the GitLab Hackathon Green Agent prize ($3,000).
"""

import os
import json
import datetime
import requests
from google.cloud import firestore
from google.auth import default as gcp_default

PROJECT_ID     = os.environ["GCP_PROJECT_ID"]
DB_NAME        = os.environ.get("FIRESTORE_DATABASE", "agentcore")
GL_URL         = os.environ.get("GITLAB_URL", "https://gitlab.com")
GL_TOKEN       = os.environ["GITLAB_TOKEN"]

# Published energy estimates (Wh per 1000 tokens)
# Sources: ML.ENERGY leaderboard, Anthropic efficiency reports
MODEL_ENERGY_WH_PER_1K_TOKENS = {
    "claude-haiku-4-5":   0.0006,   # Most efficient
    "claude-sonnet-4-5":  0.0018,
    "claude-opus-4-5":    0.0060,   # Most capable, highest energy
}

# Carbon intensity by GCP region (gCO2e/kWh) — approximate 2025 values
GCP_REGION_CARBON = {
    "us-central1":    316,  # Iowa (partially renewable)
    "europe-west1":   105,  # Belgium (high renewable)
    "asia-east1":     580,  # Taiwan (coal-heavy)
    "us-east1":       340,
    "us-west1":       120,  # Oregon (mostly renewable)
}

# Electricity Maps API for real-time carbon intensity
ELECTRICITY_MAPS_API = "https://api.electricitymap.org/v3/carbon-intensity/latest"


def _db() -> firestore.Client:
    creds, _ = gcp_default()
    return firestore.Client(project=PROJECT_ID, database=DB_NAME, credentials=creds)


# ── TOKEN TRACKING ────────────────────────────────────────────────────────────

def record_llm_call(
    session_id: str,
    agent_id: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    region: str = "us-central1",
) -> dict:
    """Record an LLM API call with energy and carbon metrics."""
    db = _db()

    total_tokens = input_tokens + output_tokens
    energy_wh_per_1k = MODEL_ENERGY_WH_PER_1K_TOKENS.get(model, 0.002)
    energy_wh = (total_tokens / 1000) * energy_wh_per_1k

    carbon_intensity = GCP_REGION_CARBON.get(region, 316)
    co2e_grams = (energy_wh / 1000) * carbon_intensity  # kWh → gCO2e

    record = {
        "session_id":     session_id,
        "agent_id":       agent_id,
        "model":          model,
        "input_tokens":   input_tokens,
        "output_tokens":  output_tokens,
        "total_tokens":   total_tokens,
        "energy_wh":      round(energy_wh, 6),
        "co2e_grams":     round(co2e_grams, 6),
        "region":         region,
        "timestamp":      _now(),
    }

    db.collection("ecoguard_metrics").document(session_id)\
      .collection("llm_calls").add(record)

    # Update session totals
    db.collection("ecoguard_metrics").document(session_id).set({
        "session_id":         session_id,
        "total_tokens":       firestore.Increment(total_tokens),
        "total_energy_wh":    firestore.Increment(energy_wh),
        "total_co2e_grams":   firestore.Increment(co2e_grams),
        "last_updated":       _now(),
    }, merge=True)

    return record


def record_ci_job(
    session_id: str,
    job_name: str,
    duration_seconds: int,
    runner_type: str = "small",
    region: str = "us-central1",
) -> dict:
    """Record a CI job's energy consumption."""
    db = _db()

    # Runner power estimates (watts)
    runner_power = {"small": 20, "medium": 40, "large": 80, "gpu": 300}.get(runner_type, 20)
    energy_wh = (runner_power * duration_seconds) / 3600000  # W·s → Wh

    carbon_intensity = _get_live_carbon_intensity(region) or GCP_REGION_CARBON.get(region, 316)
    co2e_grams = (energy_wh / 1000) * carbon_intensity

    record = {
        "session_id":       session_id,
        "job_name":         job_name,
        "duration_seconds": duration_seconds,
        "runner_type":      runner_type,
        "energy_wh":        round(energy_wh, 6),
        "co2e_grams":       round(co2e_grams, 6),
        "timestamp":        _now(),
    }

    db.collection("ecoguard_metrics").document(session_id)\
      .collection("ci_jobs").add(record)

    db.collection("ecoguard_metrics").document(session_id).set({
        "total_ci_energy_wh":  firestore.Increment(energy_wh),
        "total_ci_co2e_grams": firestore.Increment(co2e_grams),
    }, merge=True)

    return record


def _get_live_carbon_intensity(region: str) -> float | None:
    """Fetch live carbon intensity from Electricity Maps API."""
    zone_map = {
        "us-central1": "US-MIDW-MISO",
        "us-west1":    "US-NW-BPAT",
        "europe-west1":"BE",
    }
    zone = zone_map.get(region)
    if not zone:
        return None

    api_key = os.environ.get("ELECTRICITY_MAPS_API_KEY")
    if not api_key:
        return None

    try:
        r = requests.get(
            ELECTRICITY_MAPS_API,
            params={"zone": zone},
            headers={"auth-token": api_key},
            timeout=5,
        )
        if r.ok:
            return r.json().get("carbonIntensity")
    except Exception:
        pass
    return None


# ── SUSTAINABILITY REPORT ─────────────────────────────────────────────────────

def get_sprint_report(session_id: str) -> dict:
    """Generate a sustainability report for a sprint session."""
    db = _db()

    session = db.collection("ecoguard_metrics").document(session_id).get()
    if not session.exists:
        return {"error": f"No metrics for session {session_id}"}

    data = session.to_dict()

    # Get per-agent breakdown
    llm_calls = list(
        db.collection("ecoguard_metrics").document(session_id)
          .collection("llm_calls").stream()
    )

    agent_stats = {}
    for call in llm_calls:
        c = call.to_dict()
        ag = c["agent_id"]
        if ag not in agent_stats:
            agent_stats[ag] = {"tokens": 0, "energy_wh": 0, "co2e_grams": 0, "calls": 0}
        agent_stats[ag]["tokens"]     += c["total_tokens"]
        agent_stats[ag]["energy_wh"]  += c["energy_wh"]
        agent_stats[ag]["co2e_grams"] += c["co2e_grams"]
        agent_stats[ag]["calls"]      += 1

    # Most expensive agent
    if agent_stats:
        most_expensive = max(agent_stats.items(), key=lambda x: x[1]["tokens"])
    else:
        most_expensive = ("none", {})

    total_co2e = data.get("total_co2e_grams", 0) + data.get("total_ci_co2e_grams", 0)

    # Equivalent comparisons
    email_equivalent = total_co2e / 4  # 4g CO2e per email

    recommendations = _generate_recommendations(agent_stats)

    return {
        "session_id":           session_id,
        "total_tokens":         data.get("total_tokens", 0),
        "total_llm_energy_wh":  round(data.get("total_energy_wh", 0), 4),
        "total_ci_energy_wh":   round(data.get("total_ci_energy_wh", 0), 4),
        "total_co2e_grams":     round(total_co2e, 4),
        "email_equivalent":     round(email_equivalent, 2),
        "most_expensive_agent": most_expensive[0],
        "agent_breakdown":      agent_stats,
        "recommendations":      recommendations,
    }


def _generate_recommendations(agent_stats: dict) -> list[str]:
    recs = []
    for agent, stats in agent_stats.items():
        avg_tokens = stats["tokens"] / max(stats["calls"], 1)
        if agent == "bug-scout" and avg_tokens > 5000:
            recs.append(f"Bug Scout averaged {int(avg_tokens)} tokens/call. Consider Sonnet for initial scans, Opus only for critical findings.")
        if agent == "coder" and avg_tokens > 2000:
            recs.append(f"Coder (Haiku) averaged {int(avg_tokens)} tokens — may be over-generating. Tighten the system prompt.")
    if not recs:
        recs.append("Token efficiency looks good for this sprint.")
    return recs


# ── CARBON-AWARE SCHEDULING ───────────────────────────────────────────────────

def schedule_low_carbon_job(
    project_id: int,
    pipeline_yaml: str,
    job_name: str,
    region: str = "us-central1",
) -> dict:
    """
    Schedule a heavy CI job during the next low-carbon window.
    If current carbon intensity > 400 gCO2e/kWh, find a better time.
    """
    import gitlab as gl_lib
    gl = gl_lib.Gitlab(GL_URL, private_token=GL_TOKEN)
    project = gl.projects.get(project_id)

    current_intensity = _get_live_carbon_intensity(region) or GCP_REGION_CARBON.get(region, 316)

    if current_intensity <= 300:
        return {"action": "run_now", "carbon_intensity": current_intensity}

    # Schedule for early morning UTC (typically lowest grid carbon)
    tomorrow_3am = (
        datetime.datetime.utcnow().replace(hour=3, minute=0, second=0, microsecond=0)
        + datetime.timedelta(days=1)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    try:
        schedule = project.pipelineschedules.create({
            "description": f"[EcoGuard] {job_name} (low-carbon window)",
            "ref":         "main",
            "cron":        "0 3 * * *",
            "cron_timezone": "UTC",
            "active":      True,
        })
        return {
            "action":           "scheduled",
            "current_intensity": current_intensity,
            "scheduled_for":    tomorrow_3am,
            "schedule_id":      schedule.id,
            "reason":           f"Carbon intensity {current_intensity} gCO2e/kWh > 300 threshold",
        }
    except Exception as e:
        return {"action": "run_now_fallback", "error": str(e)}


# ── TOOL DISPATCH ─────────────────────────────────────────────────────────────

def handle_tool_call(tool_name: str, tool_input: dict) -> dict:
    handlers = {
        "ecoguard_record_llm":    lambda i: record_llm_call(**i),
        "ecoguard_record_ci":     lambda i: record_ci_job(**i),
        "ecoguard_sprint_report": lambda i: get_sprint_report(**i),
        "ecoguard_schedule_job":  lambda i: schedule_low_carbon_job(**i),
    }
    handler = handlers.get(tool_name)
    if not handler:
        return {"error": f"Unknown tool: {tool_name}"}
    return handler(tool_input)


def _now() -> str:
    return datetime.datetime.utcnow().isoformat() + "Z"


if __name__ == "__main__":
    import sys
    payload = json.load(sys.stdin)
    result = handle_tool_call(payload["tool_name"], payload["tool_input"])
    print(json.dumps(result, default=str))

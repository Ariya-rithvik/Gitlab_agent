---
name: agentcore-ecoguard
description: Green Agent — tracks LLM token consumption, CI pipeline energy cost, and carbon footprint per sprint. Reports sustainability metrics and automatically schedules heavy CI jobs during low-carbon grid hours. Qualifies for the Green Agent prize track.
metadata:
  slash-command: enabled
---

# AgentCore EcoGuard — Green Agent

EcoGuard tracks the environmental footprint of every AI agent action and CI pipeline run.
It helps teams understand and reduce the carbon cost of AI-assisted development.

## What EcoGuard measures

### LLM token consumption per agent
Every Anthropic API call is logged with:
- Model used (Haiku vs Sonnet vs Opus — 10x cost difference)
- Input tokens + output tokens
- Estimated energy in Wh (based on published model efficiency data)
- Estimated CO₂e grams

### CI pipeline energy
Each GitLab CI job is tracked with:
- Runner type and region
- Job duration in seconds
- Estimated CPU/GPU watt-hours
- Carbon intensity of the grid region (via electricity maps API)

### Sprint-level sustainability report
At each Conference Room checkpoint, EcoGuard adds a sustainability section:
```
## EcoGuard Sustainability Report — 40% checkpoint

LLM calls this sprint: 47
Total tokens: 284,000 (input: 198,000 / output: 86,000)
Estimated energy: 0.42 Wh
Estimated CO₂e: 0.18g

Most expensive agent: Bug Scout (Claude Opus) — 68% of tokens
Recommendation: Bug Scout Opus used 3× more tokens than needed on task-2.
Consider Sonnet for initial scan, Opus only for critical findings.

CI jobs this sprint: 8
Total CI minutes: 24.3
Estimated CI energy: 1.8 Wh
Carbon intensity (us-central1): 312 gCO₂e/kWh
Estimated CI CO₂e: 0.56g

Total sprint footprint: 0.74g CO₂e
Equivalent to: sending 0.06 emails
```

## Carbon-aware CI scheduling

When a heavy CI job is triggered (Oracle full re-index, full test suite), EcoGuard:
1. Calls the Electricity Maps API for the runner region
2. If carbon intensity > 400 gCO₂e/kWh → schedules job for next low-carbon window
3. Posts a GitLab CI/CD schedule via API for the optimal time
4. Notifies via MR comment: "Heavy job scheduled for 03:00 UTC (grid: 180 gCO₂e/kWh)"

## Model routing recommendations

EcoGuard monitors token efficiency and flags waste:
- If Coder (Haiku) uses >2000 output tokens on a simple edit → warns about over-generation
- If Bug Scout (Opus) finds zero bugs → suggests switching to Sonnet for next scan
- If Reviewer makes the same finding 3+ times → suggests adding it to AGENTS.md rules

## Firestore storage

All metrics stored in `ecoguard_metrics` collection:
```json
{
  "session_id": "session-123-42-20260325",
  "sprint_id": "sprint-42",
  "llm_calls": [
    {
      "agent": "bug-scout",
      "model": "claude-opus-4-5",
      "input_tokens": 8400,
      "output_tokens": 1200,
      "energy_wh": 0.18,
      "co2e_grams": 0.074,
      "timestamp": "2026-03-25T14:22:11Z"
    }
  ],
  "ci_jobs": [],
  "total_co2e_grams": 0.74,
  "total_tokens": 284000
}
```

## Sustainability dashboard

Run `/agentcore-ecoguard` in GitLab Duo Chat to get:
- Carbon footprint for the current sprint
- Token efficiency score per agent
- Comparison vs previous sprints
- Recommendations to reduce footprint

# AI Agent Architecture & International Portability (M3.2–M3.6)

## Deterministic-First Orchestration

`app/agent/` separates intent recognition, parameter extraction, tool dispatch,
evidence collection, and optional LLM synthesis:

1. **Deterministic mode (default):** Works with zero external API keys or paid services.
   `run_agent_turn()` classifies intent (`recognize_intent`), extracts parameters, invokes
   read-only tools in `AGENT_TOOL_REGISTRY`, collects `AgentEvidenceItem` records and
   `source_references`, and generates a grounded answer.
2. **Optional LLM mode (`app/agent/llm_adapter.py`):** Enabled only when server-side
   `AGENT_LLM_BASE_URL`, `AGENT_LLM_API_KEY`, and `AGENT_LLM_MODEL` are set in `.env`.
   The LLM only polishes already-computed deterministic evidence; timeouts, HTTP errors,
   rate limits, or unsupported numeric facts automatically fall back to deterministic mode.
3. **Safety:** No arbitrary code execution, no raw file access, no automatic road-graph
   loading or optimization runs, and no credentials exposed to the frontend.

## International Portability Assessment

- **Reusable core:** `StudyArea`, `app/health_burden/`, `app/priority/`, `app/agent/`,
  `app/geospatial/`, and `app/optimization/` contain zero hardcoded country or Azilal
  logic.
- **Country-specific configuration:** `study_areas.json`, `catalog.json`,
  `health_burden_catalog.json`, projected CRS, travel thresholds, and speed profiles.
- **Onboarding a new country:** Register a `StudyArea` (ISO 3166-1 alpha-2, projected
  metric CRS, optional `parent_administrative_region`), ingest validated boundary/population/
  facility/road datasets, run Phase 3 accessibility, register indicators in
  `health_burden_catalog.json`, and ingest country/regional/local health snapshots.

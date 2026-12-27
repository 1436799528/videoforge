# VIDEOFORGE — LLM providers (local-first, free-tier cloud as opt-in fallback)

_Last updated: 2026-12-26. Limits below were checked in December 2026 and
change frequently — always confirm on the provider's own limits page._

## The model in one sentence

VIDEOFORGE never sends a prompt off your machine unless a project explicitly
opts in; with opt-in, a local-Ollama failure falls back through a small,
circuit-broken chain of **free-tier** providers, and the artifact records
exactly which provider/model produced the text.

## Provider chain (default order: `VIDEOFORGE_LLM_CLOUD_CHAIN=groq,gemini,openrouter`)

| # | Provider | Host | Free-tier reality (Dec 2026) | Licence/ToS notes |
|---|---|---|---|---|
| local | Ollama | `localhost:11434` | unlimited, private, free | none — fully yours |
| 1 | Groq | `api.groq.com` | `openai/gpt-oss-120b`, `gpt-oss-20b`, `qwen3.8-27b`; ~30 RPM / 1K RPD (some reports: 10 RPM / 100 RPD after Dec 8 2026); 200K tokens/day; no card | Groq's terms: no training on your prompts |
| 2 | Google AI Studio | `generativelanguage.googleapis.com` | Gemini 3.x/2.5 Flash + Flash-Lite, Gemma 4; limits set per project in AI Studio (docs no longer publish them); no card | **Free-tier content may be used to improve Google's products outside EEA/UK/CH** (paid tier is not) |
| 3 | OpenRouter | `openrouter.ai` | models with `:free` suffix (default `openrouter/free` router); 20 RPM; **50 requests/day** until ≥$10 of credit is purchased once, then 1,000/day; no card | Free model hosts may log prompts; read each model's page |

**What is *not* in the chain anymore** (common stale tutorials): GitHub Models
(retired 2026-07-30), Cerebras (only a $5 trial ending after 30 days).

## Enabling it

1. **Keys** — environment only, never in the DB, never in logs:
   ```bash
   export VIDEOFORGE_GROQ_API_KEY=...      # https://console.groq.com
   export VIDEOFORGE_GEMINI_API_KEY=...    # https://aistudio.google.com/apikey
   export VIDEOFORGE_OPENROUTER_API_KEY=...# https://openrouter.ai/keys
   ```
2. **Per-project opt-in** (required — there is no global "cloud on" switch):
   - at project creation: `POST /api/projects` with
     `{"name": "...", "settings": {"llm_cloud_opt_in": true}}`
   - per pipeline run (overrides project setting): `inputs.llm_cloud_opt_in`
     in `POST /api/pipeline/run` (e.g. `{"inputs": {"topic": "...",
     "llm_cloud_opt_in": true}}`)
   - per single agent call: `POST /api/agents/{name}/run` with
     `{"inputs": {"llm_cloud_opt_in": true, ...}}`
   - there is currently **no** `PATCH /api/projects/{id}` — to flip an
     existing project, re-create it or update `projects.settings` directly
     (PATCH planned in roadmap).
3. **Chain customisation** (optional):
   ```bash
   export VIDEOFORGE_LLM_CLOUD_CHAIN=gemini,groq     # skip openrouter entirely
   export VIDEOFORGE_GROQ_MODEL=openai/gpt-oss-20b
   export VIDEOFORGE_GEMINI_MODEL=gemini-2.5-flash   # GA; free-tier calls currently
                                                     # route to the current Flash (3.8)
   export VIDEOFORGE_OPENROUTER_MODEL=openrouter/free
   export VIDEOFORGE_LLM_CIRCUIT_BREAKER_SECONDS=600
   ```

## Security & fairness contract (enforced in code — see `skills/cloud.py`)

- One env key per provider. **VIDEOFORGE does no key pooling/rotation to
  multiply quota** — that violates provider terms.
- HTTP 429 or 5xx/network → provider's circuit opens for
  `llm_circuit_breaker_seconds` (default 600) and it is skipped on subsequent
  prompts. HTTP 401/403/400/404 → provider is disabled for the process.
- Every call appends to `<data_dir>/llm_usage.jsonl`: timestamp, provider,
  model, project_id, outcome, duration_ms, prompt **size** — never prompt text.
- Health endpoint (`/api/skills/health → llm_providers`) reports only
  `key_configured` (bool), host and circuit state. No values, no live calls.
- Audit trail (`<data_dir>/audit/skills.jsonl`) records skill invocations with
  payload keys only.

## What this does and does not solve

✅ Resilience: if Ollama is down and the project opted in, the 13-stage
pipeline still gets a script instead of dying at stage 1.
✅ Honest provenance: `model_used`/`provider` in every artifact says exactly
what ran, e.g. `groq:openai/gpt-oss-120b` or `fallback:template`.
✅ Privacy by default: no opt-in → zero cloud traffic, ever.
❌ No quality guarantee: free-tier open models follow VIDEOFORGE's long
prompts worse than frontier models. Mitigations already in place: JSON-ish
contracts, schema checks in the pipeline, and the deterministic template
fallback as a last resort.
❌ No throughput: 50 requests/day (OpenRouter) or a few hundred (Groq/Gemini)
is enough for demo runs, not for batch queue of 100 videos/day.
❌ Chain order matters for privacy: Gemini trains on free-tier content outside
EEA/UK/CH — if that bothers you, `VIDEOFORGE_LLM_CLOUD_CHAIN=groq,openrouter`.

## Troubleshooting

- `llm.route` returns "cloud providers are disabled for this project" →
  project needs `settings.llm_cloud_opt_in: true` (or pass the flag in the
  pipeline request body).
- A provider stays skipped after one error → its circuit is open for 10 min;
  check `llm_usage.jsonl` for `failed:rate_limited`.
- 401s → key invalid/expired; the provider is disabled for the process until
  restart (fix the env var, restart the backend).
- Gemini "model not found" (HTTP 404) → set `VIDEOFORGE_GEMINI_MODEL` to a
  current model id from AI Studio.
- Groq 429s → you hit the daily cap (100–1000/day depending on which limit
  regime applies); it resets at midnight Pacific time.

## Verifying your setup locally (no keys needed)

```bash
cd videoforge/backend && python -m pytest tests/test_cloud_llm.py -q
```
Expected: 12 passed. Everything network-related is mocked.

## To be done (tracked in roadmap)

- Settings UI toggle for `llm_cloud_opt_in` (currently API/file only)
- Per-stage provider binding (script→gemini, thumbnails→local) via config
- Quota ledger rendering in the Settings page (data already collected in
  `llm_usage.jsonl`)
- Retry-with-validation-error loop for structured outputs

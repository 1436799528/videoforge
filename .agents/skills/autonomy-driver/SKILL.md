---
name: autonomy-driver
description: Drive the bounded OBSERVE → PLAN → EXECUTE → VERIFY → REMEMBER loop for the reference_study goal. Structured tools only; approvals are explicit; sessions persist.
trigger: user asks VIDEOFORGE to study an authorised reference and prepare the production plan
---
# autonomy-driver

## Purpose
Run and inspect autonomy sessions; never improvise outside the registered stages.

## Preconditions
Goal `reference_study`; project exists; reference path supplied; verify has run.

## Exact commands (API)
`POST /api/autonomy/sessions` `{ "goal": "reference_study", "params": { "project_id": N, "reference": "<abs>", "whisper_model": "tiny" }, "approved": ["install:none", "network:none", "external:none"] }`
`GET /api/autonomy/sessions/{session_id}` — poll stages; states: pending → running → done/failed/awaiting_approval.
Session file: `data/autonomy/<session_id>.json` — full stage ledger, persisted between polls.

## Stage semantics
OBSERVE: validate reference + collect dependency state → PLAN: fix the pipeline
(analyze → style → route) → EXECUTE: whisper tiny (fallback: re-run with tiny — never upgrade tools mid-run without approval) + style generation → VERIFY:
artifacts exist on disk (analysis JSON, frames/, style files) → REMEMBER: append
outcome to project `MEMORY.md`.

## Approval gates (hard)
Installs, network fetches, external publishing, spend. If a stage needs one it
emits `awaiting_approval` with the exact capability id — it does not proceed.

## Failure handling
VERIFY failure → session `failed` with the missing artifact named; fix the root
cause (usually a skipped EXECUTE stage), do not loosen the check. MEMORY.md
records the failure too — the log is part of the product.

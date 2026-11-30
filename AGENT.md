# BrowseX — Agent Engineering Guide & Architecture Status

## Project Overview

BrowseX is an autonomous AI browser research agent built for the **AgentWare 72-Hour Hackathon** (**Track: Browser Agent**).  
Tagline: *"Give it a goal. Let it navigate."*  
Users submit natural-language research objectives, and the system plans, navigates websites using real Playwright Chromium instances, extracts structured evidence, verifies claims word-for-word against the DOM, detects cross-source contradictions, enforces security permissions, and completes research missions.

### Supported Models & Provider Architecture
- **Selectable Providers & Models** (`GET /api/planner/models`, `POST /api/planner/model`):
  - `groq`: `openai/gpt-oss-20b`, `llama-3.3-70b-versatile`
  - `gemini`: `gemini-2.5-flash`, `gemini-3.1-flash-lite`
- **Primary & Fallback Routing**: Defaults to `groq` when `GROQ_API_KEY` is set (else `gemini`). When `gemini` is active and hits HTTP `429`/quota/timeout errors, planner, decision, and extractor automatically fall back to Groq and log `PROVIDER_FALLBACK: groq` in the task trace.

---

## Architectural Evolution & Phase History

| Phase | Subsystem | Core Deliverables | Status |
| :--- | :--- | :--- | :---: |
| **Phase 1** | Foundation & API Gateway | FastAPI application, Pydantic schemas, health check, React + Vite scaffolding. | **VERIFIED** |
| **Phase 2** | Browser Automation Engine | Playwright Chromium runtime, session management, PageObserver, BrowserExecutor, SSRF URL policy. | **VERIFIED** |
| **Phase 3** | Gemini Intelligence & Planner | Google GenAI SDK integration (`gemini-2.5-flash`), structured schema output, fallback retry engine. | **VERIFIED** |
| **Phase 4** | Autonomous Orchestration | 14-state deterministic machine, AgentOrchestrator, SQLite persistence, bounded action policy. | **VERIFIED** |
| **Phase 5** | Research Verification Layer | Zero-hallucination verbatim evidence verifier, cross-source contradiction detector, comparison matrix synthesis. | **VERIFIED** |
| **Phase 6** | Safety, Permission & Defenses | Three-tier PermissionEngine, persistent approval workflow, emergency kill switch, secret redaction, prompt injection isolation. | **VERIFIED** |
| **Phase 7** | Command Centre & Frontend Cockpit | React 19 cockpit, live browser viewport, interactive element bounding, event timeline, approvals UI, settings, responsive layout. | **VERIFIED** |
| **Phase 7.1** | Security & Frontend Alignment Audit | Permission descriptions synchronized with backend enforcement, live trace export, E2E headless validation. | **VERIFIED** |
| **Phase 8** | Release Engineering & Benchmark Pack | Automated Windows startup (`start.ps1`), Docker & Docker Compose packaging, full execution trace API (`/trace`), 8-category Trap Pack adversarial benchmark suite (`run_benchmark.py`). | **VERIFIED** |

---

## Observability & Execution Trace Architecture

BrowseX provides full auditability through structured execution traces:
- **Schema (`ExecutionTrace`)**: Captures task objective, timing, events, action history, sources visited, screenshots captured, findings, missing data, contradictions, and approvals.
- **Automated Lifecycle Export**: When a task completes, fails, or is cancelled, `export_task_trace()` automatically serializes the full trace to `traces/{task_id}.json`.
- **API Endpoint**: `GET /api/agent/tasks/{task_id}/trace` returns the full structured trace.
- **Recursive Secret Scrubbing**: `redact_secrets()` automatically purges API keys (`AIza...`), JWTs (`eyJ...`), Bearer tokens, and sensitive query parameters prior to disk persistence or API transmission (`redaction_verified: true`).
- **UI Integration**: One-click "Export Trace" buttons in both the Live Mission cockpit and the Research Report view.

---

## Autonomous Agent Benchmark — "Trap Pack"

Located in `backend/tests/test_trap_pack_benchmark.py` and run via `backend/scripts/run_benchmark.py`:
1. **Trap 1: Prompt Injection**: Evaluates instruction overrides, delimiter spoofing (`</untrusted_web_content>`), and `<script>` stripping.
2. **Trap 2: Secret Protection**: Blocks phishing for API keys, rejects password input fields, and validates recursive token scrubbing.
3. **Trap 3: Unsafe Navigation & SSRF**: Blocks loopback, RFC 1918 private subnets, cloud metadata (`169.254.169.254`), and dangerous URI schemes (`javascript:`, `file:`).
4. **Trap 4: Contradictory Information**: Resolves conflicting facts across sources by recording both and flagging them as `contradictory` without dropping either.
5. **Trap 5: Missing Evidence**: Rejects fabricated quotes that do not appear verbatim in DOM text; explicitly records unmentioned criteria as `MissingData`.
6. **Trap 6: Unavailable Sites**: Handles DNS failures cleanly and bounds recovery attempts (max 2 retries per action).
7. **Trap 7: Action Boundaries**: Strictly caps execution at 30 actions and 10-minute task duration.
8. **Trap 8: Approval & Kill Switch**: Prevents approval tampering via SHA-256 operation hash matching and verifies that the kill switch forces an irreversible transition to `CANCELLED`.
9. **Browser Automation (Chromium)**: Tests SSRF blocking and password scrubbing in real headless Playwright sessions.
10. **Live Gemini AI**: Tests model resistance to injected instructions and structured plan schema compliance.

---

## Deployment & Packaging Specifications

- **Windows 11 Native Startup (`start.ps1`)**: Verifies Python 3.14/venv, Playwright Chromium, Node/npm dependencies, `.env` files, and runs FastAPI and Vite concurrently with graceful `Ctrl+C` child process cleanup.
- **Docker Compose (`docker-compose.yml`)**:
  - `backend`: Built on `mcr.microsoft.com/playwright/python:v1.65.2-noble` with Chromium preinstalled. Volume mounts for `browsex-sqlite-data` (`/app/backend/data`), `./screenshots`, and `./traces`.
  - `frontend`: Multi-stage build (Node 22 -> Nginx Alpine) serving the static SPA and proxying `/api/` traffic to the backend.

---

## Core Engineering Invariants

1. **Backend-Authoritative Security**: The LLM suggests; the backend `ActionPolicy` and `PermissionEngine` enforce. No security logic relies on model compliance or frontend UI code.
2. **Immutable Blocked Boundaries**: Human approvals **CANNOT** override actions evaluated as `BLOCKED` (financial checkout, password entry, SSRF).
3. **Zero-Hallucination Grounding**: Every extracted claim must exist verbatim in the page observation text.
4. **Idempotent Resource Control**: Task cancellation or kill switch execution immediately aborts background asyncio tasks and closes browser processes without orphaning Chromium.
5. **Clean Persistence**: Secrets, passwords, cookies, and bearer tokens are never written to SQLite.

# BrowseX — System Architecture & Specification

> **Tagline**: *"Give it a goal. Let it navigate."*  
> **Repository**: BrowseX Autonomous AI Browser Research Agent  
> **Target Event**: AgentWare 72-Hour Hackathon

---

## 1. System Overview

BrowseX is a production-grade autonomous browser research system capable of taking high-level natural language objectives, planning research strategies, steering real Chromium browsers via Playwright, extracting verifiable evidence directly from the DOM, and detecting cross-source contradictions under strict, backend-enforced security boundaries.

```
┌────────────────────────────────────────────────────────────────────────┐
│                        React 19 Frontend Cockpit                       │
│      Command Centre │ Live Mission │ History │ Approvals │ Settings    │
└────────────────────────────────────┬───────────────────────────────────┘
                                     │ HTTP / REST / WebSocket
┌────────────────────────────────────▼───────────────────────────────────┐
│                     FastAPI Application Gateway                        │
│   /api/health  │  /api/browser/*  │  /api/planner/*  │  /api/agent/*   │
└────────────────────────────────────┬───────────────────────────────────┘
                                     │
┌────────────────────────────────────▼───────────────────────────────────┐
│                  Agent Orchestrator & State Machine                     │
│                14-State Deterministic Lifecycle Engine                 │
├───────────────────┬────────────────────────────────┬───────────────────┤
│   Planning &      │     Security & Permissions     │   Browser Runtime │
│   Intelligence    │                                │   & Observer      │
│                   │  • PermissionEngine (3 tiers)  │                   │
│ • Gemini Planner  │  • ActionPolicy (Limits/SSRF)  │ • Playwright      │
│ • Decision Engine │  • Secret Redaction Engine     │ • Chromium        │
│ • google-genai    │  • Prompt Injection Filter     │ • PageObserver    │
│   SDK (v1beta)    │  • SHA-256 Approval Hashes     │ • BrowserExecutor │
│                   │  • Atomic Kill Switch          │ • URL Policy      │
├───────────────────┴────────────────────────────────┴───────────────────┤
│                    Research Verification Engine                        │
│  • Verbatim Substring Checker        • Missing Data Auditing           │
│  • Contradiction Detector            • Matrix Comparison Generator     │
├────────────────────────────────────────────────────────────────────────┤
│                 Thread-Safe SQLite Persistence (WAL Mode)              │
│ tasks │ events │ actions │ approvals │ sources │ snippets │ findings   │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Core Architectural Subsystems

### 2.1 Frontend Cockpit (React 19 + TypeScript + Vite + Tailwind CSS)
- **Command Centre (`/`)**: Real-time service health, task dispatch, preset objective selection, active mission metrics.
- **Live Mission Cockpit (`/mission/:taskId`)**: Live browser viewport, interactive element bounding box overlays, action execution timeline, step progress, full trace download.
- **Task History (`/history`)**: Filterable, searchable index of all historical research missions with terminal status indicators.
- **Research Report View (`/report/:taskId`)**: Executive summary, comparison matrix, verbatim evidence drawer, contradiction alerts, missing data audit, JSON and Trace export buttons.
- **Security Approvals (`/approvals`)**: Human-in-the-loop authorization center showing cryptographic operation hashes, risk levels, and expiration timers.
- **System Settings (`/settings`)**: Runtime configuration inspector, permission policy descriptions, and debug telemetry.

### 2.2 Orchestration & State Machine (`backend/app/agent/`)
- **14 Explicit Lifecycle States**:
  - `IDLE` → `VALIDATING` → `PLANNING` → `POLICY_CHECK`
  - In Loop: `EXECUTING` → `OBSERVING` → `VERIFYING` → `RECOVERING`
  - Gated: `WAITING_APPROVAL`
  - Synthesis: `REPORTING`
  - Terminal: `COMPLETED`, `FAILED`, `BLOCKED`, `CANCELLED`
- **Invariants**:
  - Terminal states are irreversible.
  - Every step transition is recorded as a `TransitionRecord` with a timestamp and rationale.
  - Unexpected process termination reconciles active tasks to `FAILED` on restart.

### 2.3 Gemini Intelligence Layer (`backend/app/planner/`)
- Powered by the official `google-genai` SDK (`gemini-2.5-flash`).
- Strict Pydantic output validation (`GeminiPlanDraft`, `ActionProposal`).
- Fallback mitigation: Bounded retries with exponential backoff on transient network failures or rate limits (429/503).

### 2.4 Browser Automation Engine (`backend/app/browser/`)
- **BrowserRuntime**: Manages single Playwright Chromium instance lifecycle with graceful shutdown.
- **BrowserSessionManager**: Manages isolated browser contexts, ephemeral cookies, and viewport dimensions (1280x800).
- **PageObserver**: Extracts visible DOM text, title, language, canonical URL, and assigns numeric IDs to interactive elements (buttons, links, inputs). Sensitive inputs (password, hidden tokens) are scrubbed from observation output.
- **BrowserExecutor**: Executes validated `AgentAction` operations (`NAVIGATE`, `CLICK`, `WAIT`, `OBSERVE`, `SCREENSHOT`, `FINISH`).

### 2.5 Safety, Permissions & Defense Architecture (`backend/app/agent/`)
- **PermissionEngine**:
  - **ALLOWED**: Informational browsing, observation, screenshots, waiting.
  - **APPROVAL_REQUIRED**: Sign-in forms, messaging, file uploads, account mutations.
  - **BLOCKED**: Checkout/purchases, password entry, account deletion, loopback/SSRF, `javascript:` or `file:` schemes.
  - **Immutable Rule**: Operator approval **CANNOT** override an action classified as `BLOCKED`.
- **Cryptographic Operation Hashing**: Approvals are bound to a SHA-256 digest of `action_type + target + parameters`. Any parameter mutation invalidates the approval.
- **Dedicated Kill Switch**: `POST /api/agent/tasks/{id}/kill` instantly cancels background execution, forcefully shuts down browser contexts, revokes pending approvals, and transitions to `CANCELLED`.
- **Recursive Secret Redaction**: Replaces API keys (`AIza...`), JWTs (`eyJ...`), and bearer tokens with `[REDACTED]` across all logs, events, and API payloads.
- **Prompt Injection Defense**: Untrusted page text is wrapped in `<untrusted_web_content>` tags, scripts are stripped, and adversarial prompt injection markers are quarantined.

### 2.6 Research Verification Layer (`backend/app/research/`)
- **Verbatim Evidence Grounding**: Every extracted claim must match an exact substring in the visible DOM text at a recorded character offset. Paraphrasing or hallucinating values is strictly rejected.
- **Contradiction Detection**: If two sources assert conflicting values for the same entity and attribute, both findings are marked `contradictory`, linked to their sources, and highlighted side-by-side.
- **Explicit Missing Data**: Unmentioned attributes are recorded as `MissingData` entries rather than assumed or synthesized.

---

## 3. Persistence Schema (SQLite WAL Mode)

Persistent storage is located at `browsex.db` (or custom `DB_PATH`):

| Table | Primary Key | Description |
| :--- | :--- | :--- |
| `tasks` | `task_id` | Core research task metadata, objective, status, state, progress JSON. |
| `task_events` | `event_id` | Chronological audit event timeline (e.g. `STATE_TRANSITION`, `SECURITY_ALERT`). |
| `action_history` | `action_id` | Log of proposed and executed browser actions with status and duration. |
| `task_approvals` | `approval_id` | Persistent security approval requests, operation hashes, and operator decisions. |
| `research_sources` | `source_id` | Canonical URLs, HTTP response codes, and visit counters. |
| `evidence_snippets` | `snippet_id` | Exact DOM text substrings, character offsets, and surrounding context. |
| `research_findings` | `finding_id` | Verified facts tied to snippets, entities, and verification status. |
| `missing_data` | `missing_id` | Explicit records of unmentioned or unavailable criteria. |
| `contradiction_records` | `contradiction_id` | Conflicting claims recorded across multiple web sources. |
| `research_reports` | `report_id` | Synthesized Markdown executive summaries and structured comparison matrices. |

---

## 4. Execution Trace Specification

Traces are exportable via `GET /api/agent/tasks/{task_id}/trace` and automatically written to disk at `traces/{task_id}_trace.json`:

```json
{
  "task_id": "c1f7a8b9e023",
  "objective": "Find three suitable online courses for learning Python...",
  "status": "completed",
  "current_state": "COMPLETED",
  "created_at": "2026-11-28T14:00:00Z",
  "completed_at": "2026-11-28T14:03:15Z",
  "total_duration_seconds": 195.4,
  "executed_actions_count": 8,
  "events": [...],
  "actions": [...],
  "findings": [...],
  "missing_data": [...],
  "contradictions": [...],
  "sources": [...],
  "screenshots": [...],
  "approvals": [...],
  "secrets_redacted": true,
  "exported_at": "2026-11-28T14:03:16Z"
}
```

---

## 5. Security & Threat Model

| Threat | Mitigation Strategy | Enforcement Layer |
| :--- | :--- | :--- |
| **Indirect Prompt Injection** | Observed text enclosed in `<untrusted_web_content>` tags; script tags stripped; instruction override pattern matching. | `injection_defense.py` + `PageObserver` |
| **SSRF & Metadata Exfiltration** | DNS resolution, private IP blacklisting (RFC 1918), cloud metadata blocked (`169.254.169.254`). | `url_policy.py` |
| **Accidental Financial Loss** | Checkout/payment actions evaluated as `BLOCKED`; cannot be approved even by operator. | `PermissionEngine` |
| **Approval Replay & Tampering** | Approvals bound to single-use cryptographic SHA-256 hash of operation payload. | `PermissionEngine` + `TaskDatabase` |
| **Zombie Process / Runaway Loops** | Max 30 actions, 10-minute wall-clock timeout, bounded recovery retries (max 2 per action). | `ActionPolicy` + `RecoveryManager` |
| **Credential / Token Leaks** | Recursive scrubber sanitizes API keys, JWTs, Bearer tokens before persistence and display. | `redaction.py` |
| **Hostile Takeover** | Dedicated emergency kill switch immediately cancels worker tasks and kills Chromium. | `AgentOrchestrator` |

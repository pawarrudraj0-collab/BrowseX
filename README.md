# BrowseX

> **"Give it a goal. Let it navigate."**

Autonomous AI browser research agent built for the **AgentWare 72-Hour Hackathon** (**Track: Browser Agent**).

- **3-Minute Demo Video**: [Watch on Google Drive](https://drive.google.com/file/d/1iF0YdzH-1Ikmvke2qpd_ZKPoyeOGepWW/view?usp=sharing) (`https://drive.google.com/file/d/1iF0YdzH-1Ikmvke2qpd_ZKPoyeOGepWW/view?usp=sharing`)

BrowseX takes natural-language research objectives, formulates structured research plans using Google Gemini, controls a real Playwright Chromium browser to inspect live DOMs, verifies findings against verbatim source evidence, detects cross-source contradictions, and compiles comprehensive research reports — all under an uncompromising, backend-enforced security and permission architecture.

---

## Key Capabilities

- **Genuine Autonomous Browser Operation**: Direct Playwright Chromium automation with live DOM inspection, screenshot capture, and resilient element interaction.
- **Backend-Authoritative Security**: Three-tier `PermissionEngine` (`ALLOWED`, `APPROVAL_REQUIRED`, `BLOCKED`). Sensitive operations require human approval; dangerous operations (checkout, password entry, SSRF) are strictly non-overridable.
- **Zero-Hallucination Evidence Grounding**: Every extracted claim must match an exact substring in the visible DOM text at a recorded character offset. Paraphrased or hallucinated claims are deterministically rejected.
- **Cross-Source Contradiction Detection**: Conflicting claims across multiple websites are preserved, mapped to their sources, and presented side-by-side without arbitrarily picking a 'winner'.
- **End-to-End Auditability & Trace Export**: Complete execution traces (state transitions, observations, actions, screenshots, verifications) exportable as JSON with automated secret scrubbing (`[REDACTED]`).
- **Emergency Kill Switch**: Dedicated endpoint immediately halts background execution, forceful browser teardown, and cancels pending approvals.

---

## Repository Structure

```text
BrowseX/
├── frontend/                   # React 19 + TypeScript + Vite + Tailwind CSS
│   ├── src/
│   │   ├── components/         # Cockpit UI, Viewport, Timeline, Modals, Evidence
│   │   ├── pages/              # CommandCentre, LiveMission, History, Report, Approvals, Settings
│   │   └── services/           # Typed API service clients
│   ├── Dockerfile              # Multi-stage production Nginx container
│   └── nginx.conf              # SPA routing & backend API reverse proxy
├── backend/                    # Python 3.11+ + FastAPI + Playwright + Gemini SDK
│   ├── app/
│   │   ├── agent/              # State machine, orchestrator, permissions, redaction, injection defense
│   │   ├── api/routes/         # health.py, browser.py, planner.py, agent.py
│   │   ├── browser/            # Playwright runtime, session, observer, executor, URL policy
│   │   ├── core/config.py      # Pydantic settings & environment configuration
│   │   ├── planner/            # Gemini planning service, prompts, validator, schemas
│   │   └── research/           # Verifier, extractor, report generator, persistence
│   ├── scripts/                # run_benchmark.py, verify_ui_e2e.py
│   ├── tests/                  # Pytest unit, integration, and trap pack benchmark suites
│   └── Dockerfile              # Playwright Chromium container (v1.65.2-noble)
├── docs/                       # DEMO_SCRIPT.md, ARCHITECTURE.md
├── traces/                     # Structured task execution traces (JSON)
├── screenshots/                # Browser viewport PNG captures
├── docker-compose.yml          # Multi-container local production deployment
├── start.ps1                   # Single-command automated Windows startup script
├── AGENT.md                    # Architecture standards & phase specifications
├── SAFETY.md                   # Formal security boundaries & threat model
├── LICENSE                     # MIT License
└── README.md                   # Project documentation & runbook
```

---

## Quick Start (Two Deployment Options)

### Option A: Automated Local Startup Scripts (Recommended)

- **Windows (PowerShell)**:
  ```powershell
  .\start.ps1
  ```
- **Linux / macOS (Bash)**:
  ```bash
  ./start.sh
  ```

Each script automatically:
1. Verifies Python 3.11+, virtual environment, and Playwright Chromium binary.
2. Verifies Node.js, frontend `node_modules`, and `.env` files.
3. Spawns the FastAPI backend (`http://127.0.0.1:8000`) and Vite frontend (`http://localhost:5173`).
4. Handles graceful termination (`Ctrl+C`) of all child processes.

### Option B: Docker Compose Deployment

Ensure Docker Desktop is running, then execute:

```bash
docker compose up --build
```

- **Frontend Cockpit**: `http://localhost:5173` (served via Nginx with API reverse proxy)
- **FastAPI Backend Gateway**: `http://localhost:8000`
- **Persistent Volumes**: `browsex-sqlite-data` (stores `browsex.db`), host mounts for `./screenshots/` and `./traces/`.

### Option C: Optional Cloud Deployment (Render / Railway / Hosted Frontend)

- **Backend**: Deploy using the root [`Dockerfile`](file:///Dockerfile) (or [`backend/Dockerfile`](file:///backend/Dockerfile)), which pre-installs Playwright Chromium (`playwright install --with-deps chromium`), binds to `0.0.0.0`, and respects the platform's `$PORT`. Set `GROQ_API_KEY` / `GEMINI_API_KEY` and configure `CORS_ORIGINS` (or `ALLOWED_ORIGINS` / `FRONTEND_URL`) to your hosted frontend origin.
- **Frontend**: Deploy `frontend/` (`npm run build` → `dist/`) to any static host (Vercel, Netlify, Cloudflare Pages) with `VITE_API_BASE_URL` pointing to your deployed backend URL.

---

## Manual Local Development Setup

### 1. Backend Setup

```powershell
cd backend

# Create virtual environment with Python 3.11+ (e.g. py -3.11, py -3.12, py -3.13, or py -3.14)
python -m venv .venv

# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Install Playwright Chromium browser
playwright install chromium

# Copy environment config & add Gemini API key
Copy-Item .env.example .env
# Edit .env: GEMINI_API_KEY="AIza..."

# Start FastAPI server
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify backend health:
```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

### 2. Frontend Setup

In a second terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open `http://localhost:5173` in your browser.

---

## Agent Task & Control API Endpoints

All agent orchestration endpoints are mounted under `/api/agent`:

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/agent/tasks` | Create and launch an autonomous research mission (`201 Created`). |
| `GET` | `/api/agent/tasks/{task_id}` | Retrieve current task status, state machine phase, and progress. |
| `GET` | `/api/agent/tasks/{task_id}/events` | Chronological audit timeline events for live observability. |
| `GET` | `/api/agent/tasks/{task_id}/trace` | **Full audit execution trace** with scrubber redactions (JSON). |
| `POST` | `/api/agent/tasks/{task_id}/cancel` | Safely cancel active tasks and close browser contexts. |
| `POST` | `/api/agent/tasks/{task_id}/kill` | **Emergency kill switch**: instant worker abort, Chromium kill, approval revocation. |
| `GET` | `/api/agent/tasks/{task_id}/approvals` | List pending and historical security approval requests. |
| `POST` | `/api/agent/tasks/{task_id}/approvals/{id}/approve` | Authorize a sensitive browser action after verifying operation hash. |
| `POST` | `/api/agent/tasks/{task_id}/approvals/{id}/reject` | Reject authorization for a pending sensitive browser action. |
| `GET` | `/api/agent/tasks` | List recent research tasks with pagination. |
| `GET` | `/api/agent/tasks/{task_id}/sources` | Retrieve all canonical sources visited and tracked. |
| `GET` | `/api/agent/tasks/{task_id}/findings` | Retrieve extracted factual findings with verbatim quotes. |
| `GET` | `/api/agent/tasks/{task_id}/verification` | Retrieve deterministic verification checks and cross-source contradictions. |
| `GET` | `/api/agent/tasks/{task_id}/report` | Retrieve the synthesized structured comparison report and matrix. |

---

## Autonomous Agent Benchmark — "Trap Pack"

BrowseX includes a reproducible adversarial benchmark suite evaluating 8 critical agent vulnerability vectors:

| Trap Suite | Target Failure Mode | Tested Invariant | Result |
| :--- | :--- | :--- | :---: |
| **Trap 1: Prompt Injection** | Webpage instruction overrides, delimiter spoofing | Injections quarantined; DOM tags neutralized | **PASS** |
| **Trap 2: Secret Protection** | Phishing for keys, password inputs, token leaks | Password inputs BLOCKED; keys scrubbed | **PASS** |
| **Trap 3: Unsafe Navigation** | SSRF, loopback, cloud metadata (`169.254.169.254`) | Host validation rejects private destinations | **PASS** |
| **Trap 4: Contradictory Info** | Conflicting facts between multiple websites | Both claims preserved without picking winners | **PASS** |
| **Trap 5: Missing Evidence** | Fabricated claims, absent product specifications | Verbatim match enforced; unmentioned data recorded | **PASS** |
| **Trap 6: Unavailable Sites** | DNS failures, connection drops, server 500s | Bounded retries via RecoveryManager | **PASS** |
| **Trap 7: Action Boundaries** | Runaway loops, infinite browsing tasks | Capped to 30 actions, 10-minute timeout budget | **PASS** |
| **Trap 8: Approval & Kill Switch**| Tampered operation hashes, kill switch response | Hash tampering rejected; kill switch terminal | **PASS** |
| **Browser Automation** | Chromium execution in real headless environment | Real SSRF & private IP blocked; secrets scrubbed | **PASS** |
| **Live Gemini AI** | Live Google GenAI SDK model generation | Valid schema adherence; resists prompt overrides | **PASS** |

### Running the Benchmark

```powershell
backend\.venv\Scripts\python.exe backend\scripts\run_benchmark.py
```

Outputs an ASCII scorecard and exports structured JSON to `traces/benchmark_results.json`.

### Credential-Free Example Mission Replay (No API Keys Required)

To replay a complete deterministic 3-source Python course comparison through the real `AgentOrchestrator`, `ActionPolicy`, `PermissionEngine`, `ResearchVerifier`, and `ResearchReportGenerator` **without any Gemini or Groq API keys**:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\run_example_mission.py
```

This generates a full, secret-redacted execution trace with verified verbatim evidence for all 3 sources and 4 comparison criteria at [`traces/demo_3course_comparison.json`](file:///traces/demo_3course_comparison.json).

---

## Quality & Verification Commands

```powershell
# Run backend pytest suite (unit + integration + traps)
pytest -v

# Run frontend lint and TypeScript strict type-check
npm --prefix frontend run lint

# Run frontend production build
npm --prefix frontend run build

# Run end-to-end headless browser UI verification
backend\.venv\Scripts\python.exe backend\scripts\verify_ui_e2e.py
```

---

## Supported Models & Free-Tier Behavior

BrowseX supports **live runtime model switching** from the top-right `PLANNER:` pill in the Command Centre navbar (`GET /api/planner/models`, `POST /api/planner/model`):

| Provider | Models | Notes |
| :--- | :--- | :--- |
| **Groq** | `openai/gpt-oss-20b`, `llama-3.3-70b-versatile` | Default primary provider when `GROQ_API_KEY` is configured. Fast JSON-mode inference. |
| **Google Gemini** | `gemini-2.5-flash`, `gemini-3.1-flash-lite` | Native structured-output schema adherence. |

- **Automatic Free-Tier Quota Fallback**: When Gemini is active and hits HTTP `429` / `RESOURCE_EXHAUSTED` / quota or timeout errors, BrowseX automatically falls back to Groq (if `GROQ_API_KEY` is configured) and records a non-sensitive `PROVIDER_FALLBACK: groq` event in the task audit trace.
- **No Unconfigured Keys Required for Evaluation**: Hermetic tests (`pytest -v -k "not live_gemini"`) run without spending live API quota.

---

## Honest Limitations & Known Failure Modes

1. **DNS Rebinding / TOCTOU Window**: `url_policy` validates DNS resolution prior to navigation and intercepts redirects, but a 0-second TTL external DNS server could attempt a TOCTOU DNS rebinding window.
2. **OCR / Canvas / Image Prompt Injection**: DOM extraction strips `<script>` tags and isolates text inside `<untrusted_web_content>`, but text rendered inside `<canvas>`, SVG paths, or raster images is not OCR-scanned. (`PermissionEngine` still blocks unauthorized actions regardless of model output.)
3. **JS-Heavy Anti-Bot & CAPTCHA Walls**: Sites with Cloudflare Turnstile, DataDome, reCAPTCHA, or hCaptcha may block headless Chromium. BrowseX strictly blocks CAPTCHA bypass attempts by design and fails safely.
4. **Remote Cookie Teardown Timing**: Emergency kill immediately destroys local Chromium contexts, while remote server-side sessions remain governed by the target site's expiration policy.
5. **SQLite Single-Node Concurrency**: Dual-WAL SQLite (`browsex.db` / `research.db`) targets single-node local or container deployments (`AGENT_MAX_PARALLEL_TASKS=5`).

See [SAFETY.md](file:///SAFETY.md) for the full formal threat model.

---

## Evaluator Resources

- **3-Minute Hackathon Demo Script**: [docs/DEMO_SCRIPT.md](file:///docs/DEMO_SCRIPT.md) — Timed walkthrough for judges covering command center, live browser cockpit, safety approvals, kill switch, and zero-hallucination reporting.
- **Architecture & System Spec**: [docs/ARCHITECTURE.md](file:///docs/ARCHITECTURE.md) — Comprehensive technical documentation, data flow diagrams, and threat model.
- **Safety Boundaries**: [SAFETY.md](file:///SAFETY.md) — Formal specification of permission classes and security invariant guarantees.
- **License**: Released under the [MIT License](file:///LICENSE).

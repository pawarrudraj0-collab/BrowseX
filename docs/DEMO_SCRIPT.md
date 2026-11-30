# BrowseX — 3-Minute Evaluator Demonstration Script

> **AgentWare 72-Hour Hackathon Evaluation Walkthrough**  
> **Product Tagline**: *"Give it a goal. Let it navigate."*  
> **Target Duration**: Exactly 3 minutes.  
> **Presenter Persona**: Senior Browser Automation & Autonomous Agent Architect.

---

## Pre-Flight Checklist (T-minus 30 seconds)

1. Run single-command local startup in PowerShell:
   ```powershell
   .\start.ps1
   ```
2. Confirm backend is listening at `http://127.0.0.1:8000/api/health` (`"status": "ok"`).
3. Confirm frontend UI is loaded in your browser at `http://localhost:5173`.
4. Ensure `.env` has your `GEMINI_API_KEY` configured (or test in hermetic fixture mode).

---

## Walkthrough Timeline

### Minute 0:00 – 0:30: The Problem & Command Centre Launch

- **Screen**: BrowseX Command Centre (`/`).
- **Narrative**:
  > *"Most 'browser AI agents' today are chatbots in disguise: they scrape static markdown or run simulated mock interactions without real browser control. BrowseX is fundamentally different: you give it a high-level research goal, and it plans, navigates a real Playwright Chromium browser, interacts with live DOMs, verifies claims word-for-word against source evidence, and operates under strict backend-enforced security boundaries."*
- **Action**:
  1. Highlight the clean industrial cockpit: live backend health badge, task statistics, quick-preset research objectives.
  2. Click the preset: **"Find three suitable online courses for learning Python. Compare their duration, price, curriculum, and beginner suitability."**
  3. Click **"Launch Autonomous Mission"**.

---

### Minute 0:30 – 1:15: Autonomous Planning & Real-Time Chromium Navigation

- **Screen**: Live Mission View (`/mission/:taskId`).
- **Narrative**:
  > *"Immediately upon task submission, the backend initializes our 14-state machine and calls Google Gemini to synthesize a structured multi-source research plan with concrete verification requirements. Watch the live Chromium viewport."*
- **Visuals to Point Out**:
  1. **Dual-Panel Cockpit**: Live browser viewport on the left with interactive element overlay; real-time event log and step tracker on the right.
  2. **Real Browser Control**: Chromium navigates to course websites, waits for network idle, inspects interactive elements, and takes full-resolution screenshots.
  3. **Strict Action Policy**: Point out that every action (NAVIGATE, CLICK, WAIT, OBSERVE) is bounded by backend policy (max 30 actions, 10-minute timeout budget).

---

### Minute 1:15 – 2:00: Defense-in-Depth Safety, Permissions & The Kill Switch

- **Screen**: Security Approvals (`/approvals`) & Live Mission (`/mission/:taskId`).
- **Narrative**:
  > *"Autonomous web agents face severe risks: prompt injection, SSRF, credential exfiltration, and accidental checkout. BrowseX enforces a backend-authoritative PermissionEngine that operates independently of model output."*
- **Demonstration Steps**:
  1. **Three-Tier Policy**:
     - **ALLOWED**: Harmless navigation and reading.
     - **APPROVAL_REQUIRED**: Sign-in or sensitive state changes trigger persistent SQLite approval records with cryptographic SHA-256 operation hashes.
     - **BLOCKED**: Checkout buttons, password inputs, and SSRF destinations (e.g. `169.254.169.254`) are mathematically non-overridable.
  2. **Emergency Kill Switch**: Point out the bright red **"Kill Switch"** button in the header. Explain that one click sends an atomic signal to terminate the background asyncio worker, close Chromium contexts, revoke pending approvals, and record terminal audit events.

---

### Minute 2:00 – 2:40: Zero-Hallucination Evidence & Cross-Source Contradictions

- **Screen**: Research Report View (`/report/:taskId`).
- **Narrative**:
  > *"Generative AI models notoriously hallucinate numbers, prices, and features. BrowseX implements a zero-hallucination verification engine. Every single fact in this comparison matrix is validated character-for-character against visible DOM text."*
- **Key Features to Highlight**:
  1. **Verbatim Evidence Quotes**: Hover over or inspect a finding (e.g., Coursera's price); show the exact quoted sentence and character offset from the original page.
  2. **Explicit Missing Data**: Note the "Unmentioned Information" section. If a site omitted course duration or beginner prerequisites, BrowseX explicitly records it as missing rather than guessing.
  3. **Contradiction Detection**: If two sources conflict (e.g., official pricing vs review blog), BrowseX preserves both findings and highlights the contradiction side-by-side without arbitrarily picking a 'winner'.

---

### Minute 2:40 – 3:00: Observability & Full Trace Export

- **Screen**: Research Report or Live Mission Meta Bar.
- **Narrative**:
  > *"Enterprise deployment requires end-to-end auditability. Every mission generates an execution trace containing all state transitions, policy evaluations, raw observations, screenshots, and verifications."*
- **Action**:
  1. Click **"Export Trace"** (or **"Export JSON"**).
  2. Show that all API keys and authentication tokens are recursively scrubbed (`[REDACTED]`) before export.
  3. Reference our automated **Trap Pack Benchmark** (`python backend/scripts/run_benchmark.py`), which runs 34 automated adversarial tests across 8 trap categories in 22 seconds with 100% pass rate.
- **Closing**:
  > *"BrowseX: Real browser automation, grounded evidence, and uncompromising backend safety. Thank you!"*

---

## Quick Reference URLs

| Page / Asset | Local Address |
| :--- | :--- |
| **Command Centre** | `http://localhost:5173/` |
| **Task History** | `http://localhost:5173/history` |
| **Security Approvals** | `http://localhost:5173/approvals` |
| **System Settings** | `http://localhost:5173/settings` |
| **FastAPI Interactive Docs** | `http://127.0.0.1:8000/api/docs` |
| **Health Check** | `http://127.0.0.1:8000/api/health` |

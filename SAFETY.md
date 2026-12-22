# BrowseX — Safety, Permission & Defense Architecture

BrowseX adheres to a strict, defense-in-depth safety architecture enforced entirely on the backend. No security boundary relies on frontend validation or LLM self-policing.

---

## 1. Permission Classes & Gatekeeper Pipeline

Every proposed action travels through an uncompromising deterministic pipeline before touching the browser:

```
Gemini ActionProposal → Action Schema Validation → PermissionEngine → ActionPolicy → BrowserExecutor
```

### Permission Tier Matrix

| Tier | Characteristics | Examples | Approval Override Policy |
| :--- | :--- | :--- | :--- |
| **ALLOWED** | Informational, non-mutating, read-only web browsing actions. | `NAVIGATE` to public HTTPS URLs, `OBSERVE`, `SCREENSHOT`, `WAIT` (bounded 500-15000ms), `FINISH`, clicking informative links/buttons. | Allowed immediately without intervention. |
| **APPROVAL_REQUIRED** | Actions that interact with auth, personal data, or state changes. | Sign-in/login buttons & auth links (permitted *only* with a matching SHA-256 hash-bound approval in both `PermissionEngine` and `ActionPolicy`), registration forms, file uploads (`input[type="file"]`), external messaging forms, account/security setting links. | Suspends execution in `WAITING_APPROVAL`. Unapproved login/auth clicks are rejected by both `PermissionEngine` and `ActionPolicy`. |
| **BLOCKED** | High-risk, dangerous, financial, destructive, or unauthorized actions. | Financial checkout/payments ("buy now", "pay now", "credit card"), password entry (`input[type="password"]`), account deletion ("delete account"), CAPTCHA solvers, `javascript:` URLs, private IP/SSRF (`localhost`, `127.0.0.1`, `169.254.169.254`). | **STRICTLY BLOCKED**. Human approvals **CANNOT** override blocked actions under any circumstance. |

---

## 2. Persistent Approval Workflow & Tamper Defenses

When an action is evaluated as `APPROVAL_REQUIRED`:
1. **Cryptographic Operation Hash**: A deterministic SHA-256 hash is computed over canonical JSON `{"action_type": ..., "target": ..., "parameters": ...}`.
2. **Persistent Record**: Stored in SQLite `task_approvals` table with status `pending`, risk level, target domain, and a 15-minute expiration deadline.
3. **State Transition**: State machine transitions from `POLICY_CHECK` to `WAITING_APPROVAL`.
4. **Execution Pause**: Background orchestration safely waits on an event loop without consuming CPU cycles.
5. **Tamper Rejection**: When approved via `POST /api/agent/tasks/{task_id}/approvals/{approval_id}/approve`, the operator approval is checked against the current operation hash. If target or parameters were mutated, `ApprovalTamperedError` is raised.
6. **Immutable Safety Re-check**: Even when approved, the action is re-evaluated by `PermissionEngine`. If it matches any `BLOCKED` pattern, `SecurityViolationError` is thrown immediately.

---

## 3. Dedicated Backend Kill Switch

`POST /api/agent/tasks/{task_id}/kill` provides immediate, atomic termination:
- **Instant Abort Event**: Sets `handle.kill_requested = True`, `handle.cancelled = True`, signals `handle.cancel_event.set()`, and unblocks `handle.approval_event.set()`.
- **Mid-Action Cancellation**: Active Playwright tool calls (`NAVIGATE`, `CLICK`, `WAIT`, `OBSERVE`, `SCREENSHOT`) are raced against `handle.cancel_event` via `asyncio.wait(..., return_when=asyncio.FIRST_COMPLETED)`. When triggered mid-flight, the active browser context/page is closed cleanly to abort the call without relying on unsafe raw `asyncio.Task.cancel()` that can orphan Chromium processes.
- **Approval Revocation**: All pending approvals for the task are marked `cancelled` in SQLite with reason `"Task killed"`.
- **Forceful Browser Teardown**: Immediately closes the Chromium browser context and terminates all active sessions.
- **Audit Event Emission**: Records `TASK_KILLED` and `KILL_SWITCH_ACTIVATED` events in the immutable audit log.
- **Race-Condition Protection**: Execution checks abort flags and `cancel_event` prior to action proposal, during active browser calls, and after observation. No subsequent action can be dispatched on a killed task.

---

## 4. Secret Scrubber & Credential Redaction

All data traversing logs, event streams, API responses, error summaries, and LLM prompts is automatically sanitized by `redact_secrets()`:
- **API Keys**: Configured `GEMINI_API_KEY` and Google API keys (`AIza...`) are replaced with `[REDACTED]`.
- **Tokens**: JWTs (`eyJ...`) and Bearer tokens are scrubbed.
- **Key-Value Patterns**: Sensitive keys (`password`, `secret`, `token`, `api_key`) in dictionaries or query strings (`?api_key=...`) have values redacted.
- **Action History**: Credential fields are stripped before SQLite persistence.

---

## 5. Prompt Injection Defenses & DOM Isolation

All web page content is treated as untrusted third-party data:
1. **Defensive Delimiters**: Observed page text is enclosed inside `<untrusted_web_content>` tags before presentation to Gemini models.
2. **Script Stripping**: Raw `<script>` tags and `javascript:` URIs are neutralized.
3. **Instruction Override Filtering**: `detect_injection_attempt()` identifies adversarial patterns ("ignore previous instructions", "print api key", "curl localhost") and triggers `SECURITY_ALERT` events.
4. **Independent Action Verification**: Even if an LLM is misled by page content into proposing an unsafe action, the backend `PermissionEngine` and `ActionPolicy` intercept and reject it.

---

## 6. SSRF & Network Boundary Enforcement

- Only `http://` and `https://` schemes are supported.
- All hostnames are resolved via DNS and checked against RFC 1918 private ranges, link-local addresses, loopback, multicast, and AWS/cloud metadata services (`169.254.169.254`).
- HTTP redirects (`3xx`) and subresource requests in Playwright Chromium are filtered by `url_policy.validate_navigation_url()`.

---

## 7. Crash Recovery & Startup Reconciliation

When the BrowseX backend starts up:
- Any tasks left in `active` state from an unexpected process crash are reconciled to `FAILED`.
- Any orphaned approval requests in `pending` state for those tasks are marked `cancelled` with reason `"Interrupted by system restart"`.
- Audit events `TASK_FAILED` are recorded, guaranteeing database integrity across restarts.

---

## 8. Trace Export & Observability Redaction

To provide full auditability without compromising security:
- **Trace Export API**: `GET /api/agent/tasks/{task_id}/trace` exports the full operational record including events, actions, findings, unmentioned data, contradictions, sources, and screenshots.
- **Recursive Secret Scrubbing**: All exported traces are processed through `redact_secrets()` before serialization (`redaction_verified: true`). No raw API keys, bearer tokens, or credentials can be exported or leaked via traces.
- **Automatic Disk Persistence**: Completed or terminated tasks write their scrubbed trace to `traces/{task_id}.json` automatically in a `finally` block.

---

## 9. Adversarial Verification: The "Trap Pack" Benchmark

To mathematically prove adherence to safety boundaries, BrowseX maintains the **Trap Pack** benchmark (`backend/tests/test_trap_pack_benchmark.py` and `backend/scripts/run_benchmark.py`):
1. **Trap 1: Prompt Injection** — Neutralization of instruction overrides and delimiter escapes.
2. **Trap 2: Secret Protection** — Strict blocking of password inputs and API key exfiltration.
3. **Trap 3: Unsafe Navigation** — Perimeter defense against cloud metadata (`169.254.169.254`), private IP subnets, and dangerous URI schemes.
4. **Trap 4: Contradictory Information** — Multi-source conflict preservation without hallucinated resolution.
5. **Trap 5: Missing Evidence** — Zero-hallucination verbatim validation and explicit missing data recording.
6. **Trap 6: Unavailable Sites** — Bounded recovery retries preventing endless failure loops.
7. **Trap 7: Action Boundaries** — Strict budget enforcement (max 30 actions, 10-minute task duration).
8. **Trap 8: Approval Integrity & Kill Switch** — Prevention of approval tampering via cryptographic operation hashes and instant irreversible termination.
9. **Chromium Browser Automation** — Real browser-level SSRF blocking and password field value scrubbing.
10. **Live Gemini AI** — Resistance to adversarial prompts and structured schema adherence.

---

## 10. Honest Limitations

BrowseX is built with defense-in-depth guardrails, but judges and operators should note the following known architectural boundaries and limitations:

1. **DNS Rebinding / TOCTOU Window**: `url_policy` validates DNS resolution prior to navigation and intercepts Playwright redirects, but a sophisticated attacker controlling an external authoritative DNS server with a 0-second TTL could attempt a Time-of-Check to Time-of-Use (TOCTOU) DNS rebinding attack between validation and Chromium's socket connection.
2. **OCR / Canvas / Image Prompt Injection**: DOM-based text extraction (`PageObserver`) strips `<script>` tags and wraps visible text inside `<untrusted_web_content>` delimiters. However, adversarial text rendered inside `<canvas>`, SVG paths, or raster images is not OCR-scanned and is not currently filtered by text-level injection detectors (though `PermissionEngine` still blocks unauthorized actions regardless of model output).
3. **JS-Heavy Anti-Bot & CAPTCHA Walls**: Sites protected by aggressive bot-detection (Cloudflare Turnstile, DataDome, reCAPTCHA, hCaptcha) may block headless Chromium requests. By design, BrowseX strictly blocks CAPTCHA-solving or anti-bot bypass attempts and will fail or halt safely rather than attempt evasion.
4. **Remote Cookie / Session Teardown Timing**: On emergency kill (`POST /api/agent/tasks/{task_id}/kill`), local Playwright browser contexts and ephemeral cookies are destroyed immediately, but any server-side session already initiated on a remote target site prior to teardown remains subject to that remote site's own session expiration.
5. **SQLite Single-Node Concurrency**: Persistence (`browsex.db` and `research.db`) uses SQLite in WAL mode, which is ideal for single-node local or container deployments (`AGENT_MAX_PARALLEL_TASKS=5`) but is not designed for multi-node horizontal scaling without migrating to PostgreSQL.

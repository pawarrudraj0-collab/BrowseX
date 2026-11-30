import type { HealthResponse } from '../types/health';
import type { PlannerStatusResponse } from '../types/planner';
import { getBackendStatus, getPlannerStatus } from '../services/healthService';
import { ShieldCheckIcon, TerminalIcon, SettingsIcon, RefreshIcon } from '../components/common/Icons';

interface SettingsProps {
  health: HealthResponse | null;
  planner: PlannerStatusResponse | null;
  onRecheckHealth: () => void;
}

export function Settings({ health, planner, onRecheckHealth }: SettingsProps) {
  const backendStatus = getBackendStatus(health);
  const plannerStatus = getPlannerStatus(planner);
  return (
    <div className="space-y-8 animate-in fade-in duration-200">
      {/* Header */}
      <div className="border-b border-zinc-800 pb-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 font-mono text-xs text-lime-400 uppercase tracking-widest font-semibold">
            <span>System Telemetry & Safety Architecture</span>
          </div>
          <h1 className="mt-1 text-2xl font-bold font-sans text-zinc-100">
            System Settings & Specifications
          </h1>
          <p className="mt-1 text-xs text-zinc-400 font-sans">
            Technical runtime parameters, security specifications, and resource boundaries.
          </p>
        </div>

        <button
          type="button"
          onClick={onRecheckHealth}
          className="inline-flex items-center gap-1.5 rounded border border-zinc-700 bg-zinc-800 px-3 py-1.5 text-xs font-mono text-zinc-300 hover:text-white transition self-start sm:self-auto"
        >
          <RefreshIcon className="h-3.5 w-3.5" />
          <span>Ping Services</span>
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Backend & Intelligence Runtime Card */}
        <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-5 space-y-4">
          <div className="flex items-center gap-2 border-b border-zinc-800 pb-3">
            <TerminalIcon className="h-4 w-4 text-lime-400" />
            <h3 className="text-sm font-semibold font-mono text-zinc-100 uppercase tracking-wider">
              Runtime Telemetry
            </h3>
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 font-mono text-xs">
            <dt className="text-zinc-400">Backend Service</dt>
            <dd className="text-zinc-100 font-semibold">{health?.service || 'BrowseX API'}</dd>

            <dt className="text-zinc-400">API Version</dt>
            <dd className="text-zinc-100">{health?.version || '0.1.0'}</dd>

            <dt className="text-zinc-400">Environment</dt>
            <dd className="text-zinc-100 uppercase">{health?.environment || 'development'}</dd>

            <dt className="text-zinc-400">Engine Health</dt>
            <dd
              className={`font-bold ${
                backendStatus === 'READY'
                  ? 'text-emerald-400'
                  : backendStatus === 'DEGRADED'
                  ? 'text-amber-400'
                  : 'text-rose-400'
              }`}
            >
              {backendStatus === 'READY' ? 'READY (HEALTHY)' : backendStatus}
            </dd>

            <dt className="text-zinc-400">Gemini Planner</dt>
            <dd
              className={`font-bold ${
                plannerStatus === 'READY'
                  ? 'text-lime-400'
                  : plannerStatus === 'DEGRADED'
                  ? 'text-amber-400'
                  : 'text-rose-400'
              }`}
            >
              {plannerStatus === 'READY'
                ? 'READY'
                : plannerStatus === 'DEGRADED'
                ? (planner?.configured ? 'DEGRADED (NOT READY)' : 'UNCONFIGURED')
                : 'UNAVAILABLE'}
            </dd>

            <dt className="text-zinc-400">Model Assigned</dt>
            <dd className="text-zinc-100">{planner?.model || 'gemini-2.5-flash'}</dd>

            <dt className="text-zinc-400">Database Engine</dt>
            <dd className="text-zinc-100">SQLite Dual-WAL (Tasks + Research)</dd>

            <dt className="text-zinc-400">Browser Automation</dt>
            <dd className="text-zinc-100">Playwright Chromium Headless</dd>
          </dl>
        </div>

        {/* Resource Bounds & Limits */}
        <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-5 space-y-4">
          <div className="flex items-center gap-2 border-b border-zinc-800 pb-3">
            <SettingsIcon className="h-4 w-4 text-lime-400" />
            <h3 className="text-sm font-semibold font-mono text-zinc-100 uppercase tracking-wider">
              Operational Safety Bounds
            </h3>
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 font-mono text-xs">
            <dt className="text-zinc-400">Max Actions per Task</dt>
            <dd className="text-zinc-100">30 actions</dd>

            <dt className="text-zinc-400">Max Task Duration</dt>
            <dd className="text-zinc-100">600 seconds (10 min)</dd>

            <dt className="text-zinc-400">Max Concurrent Tasks</dt>
            <dd className="text-zinc-100">5 parallel workers</dd>

            <dt className="text-zinc-400">Navigation Timeout</dt>
            <dd className="text-zinc-100">15,000 ms</dd>

            <dt className="text-zinc-400">Action Timeout</dt>
            <dd className="text-zinc-100">10,000 ms</dd>

            <dt className="text-zinc-400">Max Text Per Observation</dt>
            <dd className="text-zinc-100">8,000 characters</dd>

            <dt className="text-zinc-400">Recovery Budget</dt>
            <dd className="text-zinc-100">Max 2 attempts per failure</dd>

            <dt className="text-zinc-400">Approval TTL</dt>
            <dd className="text-zinc-100">15 minutes (auto-expiring)</dd>
          </dl>
        </div>
      </div>

      {/* Security Architecture Specifications Full-width Card */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-6 space-y-4">
        <div className="flex items-center gap-2 border-b border-zinc-800 pb-3">
          <ShieldCheckIcon className="h-5 w-5 text-lime-400" />
          <h3 className="text-sm font-semibold font-mono text-zinc-100 uppercase tracking-wider">
            Backend-Enforced Security Architecture Specifications
          </h3>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 font-mono text-xs">
          {/* Tier 1 */}
          <div className="rounded border border-emerald-500/20 bg-emerald-950/20 p-4 space-y-2">
            <span className="font-bold text-emerald-300 uppercase">1. ALLOWED TIER</span>
            <p className="font-sans text-zinc-300 leading-relaxed text-xs">
              Autonomous public HTTP/HTTPS navigation (cross-origin navigation across public domains is permitted without approval), read-only DOM inspection, screenshot capture, bounded wait (500–15,000ms), and non-sensitive link traversal.
            </p>
          </div>

          {/* Tier 2 */}
          <div className="rounded border border-amber-500/20 bg-amber-950/20 p-4 space-y-2">
            <span className="font-bold text-amber-300 uppercase">2. APPROVAL_REQUIRED TIER</span>
            <p className="font-sans text-zinc-300 leading-relaxed text-xs">
              Operator approval required with cryptographic SHA-256 operation signature: Interactive form submissions, public authentication workflow buttons (login/signup navigation), account preference modifications, and file upload element interactions.
            </p>
          </div>

          {/* Tier 3 */}
          <div className="rounded border border-rose-500/20 bg-rose-950/20 p-4 space-y-2">
            <span className="font-bold text-rose-300 uppercase">3. STRICTLY BLOCKED TIER</span>
            <p className="font-sans text-zinc-300 leading-relaxed text-xs">
              Permanently blocked by backend gatekeepers — cannot be overridden or authorized by human approval: Financial purchases, credit card entry, password fields (<code className="text-rose-300">type="password"</code>), hidden fields (<code className="text-rose-300">type="hidden"</code>), credential disclosures, arbitrary JavaScript execution (<code className="text-rose-300">javascript:</code> URLs, eval), arbitrary file downloads, local filesystem writes, CAPTCHA bypass, SSRF/private network destinations (127.0.0.1, RFC 1918, 169.254.169.254), and unsupported action types.
            </p>
          </div>
        </div>

        <div className="border-t border-zinc-800 pt-4 font-mono text-[11px] text-zinc-400 leading-relaxed">
          <strong>Zero Secret Disclosure Guarantee:</strong> Internal API credentials (including GEMINI_API_KEY) are completely redacted by recursive backend regex scrubbers before serialization to events, logs, error summaries, or client payloads.
        </div>
      </div>
    </div>
  );
}

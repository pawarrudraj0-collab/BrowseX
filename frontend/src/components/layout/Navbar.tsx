import { useState, useEffect, useRef } from 'react';
import type { AppView } from '../../types/navigation';
import type { HealthResponse } from '../../types/health';
import type { PlannerStatusResponse, SelectableModelOption } from '../../types/planner';
import { getBackendStatus, getPlannerStatus } from '../../services/healthService';
import { fetchPlannerModels, setPlannerModel } from '../../services/plannerService';
import {
  CompassIcon,
  TerminalIcon,
  FileTextIcon,
  HistoryIcon,
  ShieldAlertIcon,
  SettingsIcon,
  EyeIcon,
} from '../common/Icons';

interface NavbarProps {
  currentView: AppView;
  onNavigate: (view: AppView) => void;
  health: HealthResponse | null;
  planner: PlannerStatusResponse | null;
  pendingApprovalsCount: number;
  activeTaskId: string | null;
  onModelChanged?: () => void;
}

export function Navbar({
  currentView,
  onNavigate,
  health,
  planner,
  pendingApprovalsCount,
  activeTaskId,
  onModelChanged,
}: NavbarProps) {
  const backendStatus = getBackendStatus(health);
  const plannerStatus = getPlannerStatus(planner);

  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [models, setModels] = useState<SelectableModelOption[]>([]);
  const [activeLabelOverride, setActiveLabelOverride] = useState<string | null>(null);
  const [isSwitching, setIsSwitching] = useState(false);
  const dropdownRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setActiveLabelOverride(null);
  }, [planner?.model]);

  useEffect(() => {
    if (!dropdownOpen) return;
    const handleOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, [dropdownOpen]);

  const handleToggleDropdown = async () => {
    const next = !dropdownOpen;
    setDropdownOpen(next);
    if (next) {
      try {
        const res = await fetchPlannerModels();
        setModels(res.models);
        setActiveLabelOverride(res.label);
      } catch {
        // Ignore transient fetch errors
      }
    }
  };

  const handleSelectModel = async (opt: SelectableModelOption) => {
    if (!opt.available || isSwitching) return;
    setIsSwitching(true);
    try {
      const updated = await setPlannerModel(opt.provider, opt.model);
      setActiveLabelOverride(updated.label);
      setDropdownOpen(false);
      onModelChanged?.();
    } catch {
      // Ignore error
    } finally {
      setIsSwitching(false);
    }
  };

  const navItems: { view: AppView; label: string; icon: React.ReactNode; badge?: number }[] = [
    { view: 'command', label: 'Command Centre', icon: <TerminalIcon className="h-4 w-4" /> },
    {
      view: 'mission',
      label: 'Live Mission',
      icon: <EyeIcon className="h-4 w-4" />,
      badge: activeTaskId ? 1 : undefined,
    },
    { view: 'report', label: 'Research Report', icon: <FileTextIcon className="h-4 w-4" /> },
    { view: 'history', label: 'Task History', icon: <HistoryIcon className="h-4 w-4" /> },
    {
      view: 'approvals',
      label: 'Approvals',
      icon: <ShieldAlertIcon className="h-4 w-4" />,
      badge: pendingApprovalsCount > 0 ? pendingApprovalsCount : undefined,
    },
    { view: 'settings', label: 'Settings', icon: <SettingsIcon className="h-4 w-4" /> },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-zinc-800 bg-[#090b0e]/95 backdrop-blur-md">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-4 sm:px-6">
        {/* Brand */}
        <div className="flex items-center gap-6">
          <button
            type="button"
            onClick={() => onNavigate('command')}
            className="flex items-center gap-2.5 text-left group"
          >
            <div className="flex h-8 w-8 items-center justify-center rounded border border-lime-500/30 bg-lime-950/40 text-lime-400 group-hover:border-lime-400 transition">
              <CompassIcon className="h-4 w-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-base font-bold tracking-tight text-zinc-100">BrowseX</span>
                <span className="rounded bg-zinc-800 px-1.5 py-0.2 text-[10px] font-mono text-lime-400 border border-lime-500/20">
                  AUTONOMOUS
                </span>
              </div>
              <p className="text-[10px] text-zinc-400 tracking-wider">Give it a goal. Let it navigate.</p>
            </div>
          </button>

          {/* Navigation Links (Desktop) */}
          <nav className="hidden md:flex items-center gap-1 border-l border-zinc-800 pl-6">
            {navItems.map((item) => {
              const isActive = currentView === item.view;
              return (
                <button
                  key={item.view}
                  type="button"
                  onClick={() => onNavigate(item.view)}
                  className={`relative flex items-center gap-2 rounded px-3 py-1.5 text-xs font-medium transition ${
                    isActive
                      ? 'bg-zinc-800/80 text-lime-300 border border-zinc-700/80'
                      : 'text-zinc-400 hover:text-zinc-200 hover:bg-zinc-900'
                  }`}
                >
                  {item.icon}
                  <span>{item.label}</span>
                  {item.badge !== undefined && (
                    <span
                      className={`ml-1 flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[10px] font-mono font-bold ${
                        item.view === 'approvals' && item.badge > 0
                          ? 'bg-amber-500 text-zinc-950 animate-pulse'
                          : 'bg-lime-500/20 text-lime-300 border border-lime-500/40'
                      }`}
                    >
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        {/* Telemetry Status Pills */}
        <div className="flex items-center gap-2 text-xs">
          {/* Backend Health */}
          <div className="hidden sm:flex items-center gap-1.5 rounded border border-zinc-800 bg-zinc-900/60 px-2.5 py-1">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                backendStatus === 'READY'
                  ? 'bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.5)]'
                  : backendStatus === 'DEGRADED'
                  ? 'bg-amber-400'
                  : 'bg-rose-500 animate-pulse'
              }`}
            />
            <span className="font-mono text-[11px] text-zinc-400">API:</span>
            <span
              className={`font-mono text-[11px] ${
                backendStatus === 'READY'
                  ? 'text-zinc-200'
                  : backendStatus === 'DEGRADED'
                  ? 'text-amber-300'
                  : 'text-rose-400'
              }`}
            >
              {backendStatus === 'READY' ? `v${health?.version}` : backendStatus}
            </span>
          </div>

          {/* Clickable Planner Model Switcher */}
          <div className="relative block" ref={dropdownRef}>
            <button
              type="button"
              onClick={() => void handleToggleDropdown()}
              title="Switch active LLM provider & model"
              className="flex items-center gap-1.5 rounded border border-zinc-800 bg-zinc-900/60 px-2 sm:px-2.5 py-1 hover:border-lime-500/40 hover:bg-zinc-900 transition cursor-pointer max-w-[155px] sm:max-w-none"
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  plannerStatus === 'READY'
                    ? 'bg-lime-400 shadow-[0_0_8px_rgba(163,230,53,0.5)]'
                    : plannerStatus === 'DEGRADED'
                    ? 'bg-amber-400'
                    : 'bg-rose-500'
                }`}
              />
              <span className="font-mono text-[11px] text-zinc-400 hidden sm:inline">PLANNER:</span>
              <span
                className={`font-mono text-[11px] truncate ${
                  plannerStatus === 'READY'
                    ? 'text-zinc-200'
                    : plannerStatus === 'DEGRADED'
                    ? 'text-amber-300'
                    : 'text-rose-400'
                }`}
              >
                {activeLabelOverride
                  ? activeLabelOverride
                  : plannerStatus === 'READY'
                  ? planner?.model
                  : plannerStatus === 'DEGRADED'
                  ? (planner?.configured ? 'DEGRADED' : 'UNCONFIGURED')
                  : 'OFFLINE'}
              </span>
              <span className="text-[9px] text-zinc-500 ml-0.5">▾</span>
            </button>

            {dropdownOpen && (
              <div className="absolute right-0 mt-1.5 w-72 rounded-md border border-zinc-800 bg-[#0f1318] shadow-xl py-1 z-50">
                <div className="px-3 py-1.5 border-b border-zinc-800 font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                  Select Primary LLM Model
                </div>
                {models.length === 0 ? (
                  <div className="px-3 py-2 font-mono text-[11px] text-zinc-400">Loading models...</div>
                ) : (
                  models.map((opt) => {
                    const optLabel = `${opt.provider} · ${opt.model}`;
                    const currentLabel = activeLabelOverride || planner?.model || '';
                    const isSelected = currentLabel === optLabel;
                    return (
                      <button
                        key={optLabel}
                        type="button"
                        disabled={!opt.available || isSwitching}
                        onClick={() => void handleSelectModel(opt)}
                        className={`w-full text-left px-3 py-2 flex items-center justify-between gap-2 font-mono text-[11px] transition ${
                          isSelected
                            ? 'bg-lime-950/40 text-lime-300'
                            : opt.available
                            ? 'text-zinc-200 hover:bg-zinc-800/70'
                            : 'text-zinc-600 cursor-not-allowed'
                        }`}
                      >
                        <span className="truncate">{optLabel}</span>
                        <span className="shrink-0 text-[10px]">
                          {isSelected ? 'ACTIVE' : opt.available ? 'READY' : 'NO KEY'}
                        </span>
                      </button>
                    );
                  })
                )}
              </div>
            )}
          </div>

          {/* Mobile view selector */}
          <div className="flex md:hidden">
            <select
              value={currentView}
              onChange={(e) => onNavigate(e.target.value as AppView)}
              className="rounded border border-zinc-800 bg-zinc-900 px-2 py-1 text-xs text-zinc-200 font-mono"
            >
              {navItems.map((item) => (
                <option key={item.view} value={item.view}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>
    </header>
  );
}

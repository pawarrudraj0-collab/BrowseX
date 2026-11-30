import { ShieldCheckIcon } from '../common/Icons';

export function Footer() {
  return (
    <footer className="border-t border-zinc-900 bg-[#07090c] py-6 px-4 sm:px-6 text-xs text-zinc-400">
      <div className="mx-auto flex max-w-7xl flex-col sm:flex-row items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <span className="font-mono text-zinc-300 font-semibold tracking-wide">BrowseX</span>
          <span className="text-zinc-600">|</span>
          <span className="text-zinc-400">Autonomous Browser Operations Console</span>
        </div>

        <div className="flex items-center gap-4 text-[11px] text-zinc-400 font-mono">
          <div className="flex items-center gap-1.5 text-zinc-300">
            <ShieldCheckIcon className="h-3.5 w-3.5 text-lime-400" />
            <span>SSRF & Permission Engine Guarded</span>
          </div>
          <span className="text-zinc-600">·</span>
          <span>Zero-Fabrication Research</span>
          <span className="text-zinc-600">·</span>
          <span>Dual WAL SQLite</span>
        </div>
      </div>
    </footer>
  );
}

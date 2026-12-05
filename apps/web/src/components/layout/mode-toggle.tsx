"use client";

import { usePlatformStore } from "@/store/platform";
import { cn } from "@/lib/utils";

export function ModeToggle() {
  const { mode, setMode } = usePlatformStore();

  return (
    <div role="group" aria-label="Trading view mode" className="grid w-full min-w-0 grid-cols-[minmax(0,1fr)_3rem_minmax(0,1fr)] items-center gap-2 sm:w-auto sm:grid-cols-[auto_3rem_auto] sm:gap-3">
      <button
        onClick={() => setMode("centralized")}
        aria-pressed={mode === "centralized"}
        className={cn(
          "min-h-11 min-w-0 rounded-full px-2 py-2 text-[10px] font-bold uppercase tracking-wide transition-all sm:px-5 sm:text-xs sm:tracking-wider",
          mode === "centralized"
            ? "bg-[rgba(0,242,255,0.2)] text-[var(--accent-cyan)] shadow-[0_0_20px_rgba(0,242,255,0.3)]"
            : "text-[var(--text-muted)] hover:text-[var(--accent-cyan)]"
        )}
      >
        Centralized Mode
      </button>
      <button type="button" role="switch" aria-label="DeFi mode" aria-checked={mode === "decentralized"}
        className="flex h-11 w-12 items-center" onClick={() => setMode(mode === "centralized" ? "decentralized" : "centralized")}>
        <span className="relative block h-6 w-12 rounded-full bg-[rgba(255,255,255,0.1)]">
          <span
            className={cn(
              "absolute top-0.5 h-5 w-5 rounded-full transition-all duration-300",
              mode === "centralized" ? "left-0.5 bg-[var(--accent-cyan)]" : "left-6 bg-[var(--accent-violet)]"
            )}
          />
        </span>
      </button>
      <button
        onClick={() => setMode("decentralized")}
        aria-pressed={mode === "decentralized"}
        className={cn(
          "min-h-11 min-w-0 rounded-full px-2 py-2 text-[10px] font-bold uppercase tracking-wide transition-all sm:px-5 sm:text-xs sm:tracking-wider",
          mode === "decentralized"
            ? "bg-[rgba(138,43,226,0.2)] text-[var(--accent-violet)] shadow-[0_0_20px_rgba(138,43,226,0.3)]"
            : "text-[var(--text-muted)] hover:text-[var(--accent-violet)]"
        )}
      >
        Decentralized Mode
      </button>
    </div>
  );
}

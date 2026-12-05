"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  TrendingUp,
  Dices,
  Wallet,
  Infinity,
  MoreHorizontal,
} from "lucide-react";
import { cn } from "@/lib/utils";

const mobileItems = [
  { href: "/", icon: LayoutDashboard, label: "Home" },
  { href: "/trade", icon: TrendingUp, label: "Trade" },
  { href: "/casino", icon: Dices, label: "Casino" },
  { href: "/wallet", icon: Wallet, label: "Wallet" },
  { href: "/omniverse", icon: Infinity, label: "Omni" },
];

const moreItems = [
  ["/market", "TessMarket"], ["/relics", "Relics"], ["/assets", "Assets"],
  ["/orders", "Orders"], ["/rewards", "Rewards"], ["/analytics", "Analytics"],
  ["/agents", "TessAgents"], ["/support", "Support"], ["/settings", "Settings"],
];

export function MobileNav() {
  const pathname = usePathname();

  return (
    <nav className="fixed bottom-0 left-0 right-0 z-50 flex items-center justify-around border-t border-[var(--border-glow)] bg-[rgba(5,7,10,0.98)] px-2 py-2 md:hidden">
      {mobileItems.map(({ href, icon: Icon, label }) => (
        <Link
          key={href}
          href={href}
          className={cn(
            "flex min-h-11 min-w-11 flex-col items-center justify-center gap-0.5 rounded-lg px-2 py-1 text-[9px] transition-colors",
            pathname === href
              ? "text-[var(--accent-cyan)]"
              : "text-[var(--text-muted)]"
          )}
        >
          <Icon className="h-5 w-5" />
          <span>{label}</span>
        </Link>
      ))}
      <details className="relative" onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.currentTarget.open = false;
          event.currentTarget.querySelector("summary")?.focus();
        }
      }}>
        <summary className="flex min-h-11 min-w-11 cursor-pointer list-none flex-col items-center justify-center gap-0.5 rounded-lg px-2 py-1 text-[9px] text-[var(--text-muted)]">
          <MoreHorizontal className="h-5 w-5" /><span>More</span>
        </summary>
        <div className="absolute bottom-full right-0 mb-3 grid w-64 max-w-[calc(100vw-16px)] grid-cols-2 gap-1 rounded-xl border border-[var(--border-glow)] bg-[#090e18] p-2 shadow-xl">
          {moreItems.map(([href, label]) => <Link key={href} href={href}
            className="flex min-h-11 items-center rounded-lg px-3 py-2 text-xs hover:bg-[rgba(0,242,255,0.1)] focus-visible:ring-2"
            onClick={(event) => { event.currentTarget.closest("details")?.removeAttribute("open"); }}>
            {label}
          </Link>)}
        </div>
      </details>
    </nav>
  );
}

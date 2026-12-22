"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import { useSim } from "@/lib/store";

const LINKS = [
  { href: "/", label: "3D Hospital" },
  { href: "/demo/3d", label: "Demo" },
  { href: "/dashboard", label: "Operations & Agents" },
  { href: "/evaluation", label: "Evaluation" },
];

export function Nav() {
  const pathname = usePathname();
  const connect = useSim((s) => s.connect);
  const connected = useSim((s) => s.connected);
  const snapshot = useSim((s) => s.snapshot);

  useEffect(() => connect(), [connect]);

  return (
    <header className="h-12 shrink-0 border-b border-line bg-panel-solid flex items-center gap-6 px-4">
      <div className="flex items-center gap-2 font-semibold tracking-tight">
        <span className="inline-block w-2.5 h-2.5 rounded-sm bg-accent" />
        MedFlow AI
      </div>
      <nav className="flex gap-1 text-sm">
        {LINKS.map((l) => (
          <Link
            key={l.href}
            href={l.href}
            className={`px-3 py-1.5 rounded-md ${
              (l.href === "/" ? pathname === "/" : pathname.startsWith(l.href.replace("/3d", ""))) ? "bg-[#1b2836] text-text" : "text-muted hover:text-text"
            }`}
          >
            {l.label}
          </Link>
        ))}
      </nav>
      <div className="ml-auto flex items-center gap-4 text-xs text-muted">
        {snapshot && (
          <>
            <span className="hidden md:inline">
              {snapshot.scenario.title} ·{" "}
              {snapshot.scenario.closed
                ? "episode complete (hospital keeps running)"
                : `minute ${snapshot.scenario.elapsed}/${snapshot.scenario.duration}`}
            </span>
            <span className="hidden md:inline">triage: {snapshot.triage_strategy}</span>
            {snapshot.paused && <span className="text-yellow-400">paused</span>}
          </>
        )}
        <span className="flex items-center gap-1.5">
          <span className={`w-2 h-2 rounded-full ${connected ? "bg-green-500" : "bg-red-500"}`} />
          {connected ? "live" : "backend offline"}
        </span>
      </div>
    </header>
  );
}

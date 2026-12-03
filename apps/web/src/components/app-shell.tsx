"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Clapperboard, LogOut, Receipt, Scissors } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { api, keys } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useLiveEvents } from "@/lib/events";

const nav = [
  { href: "/", label: "Видео", icon: Clapperboard, match: (p: string) => p === "/" || p.startsWith("/videos") || p.startsWith("/clips") },
  { href: "/costs", label: "Расходы", icon: Receipt, match: (p: string) => p.startsWith("/costs") },
];

export function AppShell({ children }: { children: ReactNode }) {
  useLiveEvents();
  const pathname = usePathname();
  const me = useQuery({ queryKey: keys.me, queryFn: api.me, staleTime: 60_000 });
  const logout = useMutation({ mutationFn: api.logout, onSuccess: () => window.location.assign("/login") });

  return (
    <div className="mx-auto flex min-h-dvh max-w-[1440px] flex-col md:flex-row">
      <header className="sticky top-0 z-20 flex items-center gap-1 border-b border-line bg-bg/90 px-4 py-2.5 backdrop-blur md:h-dvh md:w-52 md:shrink-0 md:flex-col md:items-stretch md:gap-1 md:border-r md:border-b-0 md:px-3 md:py-5">
        <Link href="/" className="mr-auto flex items-center gap-2 px-2 font-semibold tracking-tight md:mr-0 md:mb-6">
          <span className="flex size-7 items-center justify-center rounded-lg bg-accent text-accent-ink">
            <Scissors className="size-4" strokeWidth={2.5} />
          </span>
          ClipForge
        </Link>
        <nav className="flex gap-1 md:flex-col">
          {nav.map((item) => {
            const active = item.match(pathname);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex h-9 items-center gap-2.5 rounded-control px-3 text-sm transition-colors",
                  active ? "bg-raised text-fg" : "text-muted hover:bg-raised/60 hover:text-fg",
                )}
              >
                <item.icon className="size-4" />
                {item.label}
              </Link>
            );
          })}
        </nav>
        {me.data?.auth_enabled ? (
          <button
            type="button"
            onClick={() => logout.mutate()}
            className="flex h-9 cursor-pointer items-center gap-2.5 rounded-control px-3 text-sm text-muted hover:bg-raised/60 hover:text-fg md:mt-auto"
          >
            <LogOut className="size-4" />
            <span className="hidden md:inline">Выйти</span>
          </button>
        ) : null}
      </header>
      <main className="min-w-0 flex-1 px-4 py-6 md:px-8 md:py-8">{children}</main>
    </div>
  );
}

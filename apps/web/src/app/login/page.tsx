"use client";

import { useMutation } from "@tanstack/react-query";
import { Scissors } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Card, ErrorNote } from "@/components/ui/primitives";
import { api } from "@/lib/api";

export default function LoginPage() {
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: () => api.login(password),
    onSuccess: () => window.location.assign("/"),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (password) login.mutate();
  }

  return (
    <div className="flex min-h-dvh items-center justify-center px-4">
      <Card className="w-full max-w-sm p-6">
        <div className="mb-6 flex items-center gap-2 font-semibold">
          <span className="flex size-7 items-center justify-center rounded-lg bg-accent text-accent-ink">
            <Scissors className="size-4" strokeWidth={2.5} />
          </span>
          ClipForge
        </div>
        <form onSubmit={submit} className="space-y-4">
          <label className="block text-sm">
            <span className="mb-1.5 block text-muted">Пароль</span>
            <input
              type="password"
              autoFocus
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="h-10 w-full rounded-control border border-line bg-bg px-3 outline-none focus:border-accent"
            />
          </label>
          {login.error ? (
            <ErrorNote>{login.error.message === "invalid password" ? "Неверный пароль" : login.error.message}</ErrorNote>
          ) : null}
          <Button type="submit" variant="primary" className="w-full" disabled={!password || login.isPending}>
            {login.isPending ? "Вхожу…" : "Войти"}
          </Button>
        </form>
      </Card>
    </div>
  );
}

"use client";

/** What the login and sign-up pages share (the wey frontend's card, with our ring). */

import { ArrowRight, Eye, EyeOff, type LucideIcon } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";

import { Ring } from "@/components/ring";

export function AuthCard({
  title,
  subtitle,
  error,
  busy,
  submitLabel,
  onSubmit,
  children,
  footer,
  wide = false,
}: {
  title: string;
  subtitle: string;
  error: string;
  busy: boolean;
  submitLabel: string;
  onSubmit: () => void;
  children: ReactNode;
  footer: ReactNode;
  wide?: boolean;
}) {
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!busy) onSubmit();
  };
  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#1a1918] p-4">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,rgba(140,235,240,0.08),transparent_60%)]" />
      <div className={`relative w-full ${wide ? "max-w-xl" : "max-w-md"}`}>
        <form
          onSubmit={submit}
          className="rounded-2xl border border-border bg-card/80 p-8 shadow-2xl backdrop-blur-xl"
        >
          <div className="mb-6 text-center">
            <Ring size={112} className="mx-auto mb-2" />
            <h1 className="mb-1 text-2xl font-semibold">{title}</h1>
            <p className="text-sm text-muted-foreground">{subtitle}</p>
          </div>

          <div className="space-y-5">
            {error && (
              <div role="alert" className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">
                {error}
              </div>
            )}
            {children}
            <button
              type="submit"
              disabled={busy}
              className="group flex w-full items-center justify-center rounded-lg bg-primary px-4 py-3 font-semibold text-primary-foreground shadow-lg transition-all hover:bg-primary/90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy ? (
                <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary-foreground border-t-transparent" />
              ) : (
                <>
                  {submitLabel}
                  <ArrowRight className="ml-2 h-4 w-4 transition-transform group-hover:translate-x-1" />
                </>
              )}
            </button>
          </div>

          <p className="mt-6 text-center text-sm text-muted-foreground">{footer}</p>
        </form>
      </div>
    </div>
  );
}

export function Field({
  id,
  label,
  icon: Icon,
  value,
  onChange,
  type = "text",
  placeholder,
  autoComplete,
  autoFocus,
}: {
  id: string;
  label: string;
  icon: LucideIcon;
  value: string;
  onChange: (v: string) => void;
  type?: "text" | "email" | "password";
  placeholder?: string;
  autoComplete?: string;
  autoFocus?: boolean;
}) {
  const [show, setShow] = useState(false);
  const isPassword = type === "password";
  return (
    <div className="space-y-2">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <div className="relative">
        <Icon className="absolute top-1/2 left-3 h-5 w-5 -translate-y-1/2 text-muted-foreground" />
        <input
          id={id}
          type={isPassword && show ? "text" : type}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          autoComplete={autoComplete}
          autoFocus={autoFocus}
          required
          className={`w-full rounded-lg border border-input bg-background/50 py-3 pl-11 ${isPassword ? "pr-12" : "pr-4"} placeholder:text-muted-foreground/70 transition-all focus:border-brand/50 focus:ring-2 focus:ring-ring focus:outline-none`}
        />
        {isPassword && (
          <button
            type="button"
            onClick={() => setShow(!show)}
            aria-label={show ? "Esconder palavra-passe" : "Mostrar palavra-passe"}
            className="absolute top-1/2 right-3 -translate-y-1/2 text-muted-foreground hover:text-foreground"
          >
            {show ? <EyeOff className="h-5 w-5" /> : <Eye className="h-5 w-5" />}
          </button>
        )}
      </div>
    </div>
  );
}

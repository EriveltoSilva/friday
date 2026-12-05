"use client";

import { Lock, User } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { AuthCard, Field } from "@/components/auth-form";
import { ApiError, post } from "@/lib/api";
import { createSession } from "@/lib/auth";

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function login() {
    setBusy(true);
    setError("");
    try {
      const { access_token } = await post<{ access_token: string }>("/auth/token", { username, password });
      createSession(access_token);
      router.replace("/");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Não consegui falar com o servidor. Tenta daqui a pouco.");
      setBusy(false);
    }
  }

  return (
    <AuthCard
      title="Bem-vindo"
      subtitle="Entra com a tua conta para continuar"
      error={error}
      busy={busy}
      submitLabel="Entrar"
      onSubmit={login}
      footer={
        <>
          Não tens conta?{" "}
          <Link href="/criar-conta" className="font-medium text-foreground hover:text-brand">
            Criar conta
          </Link>
        </>
      }
    >
      <Field
        id="username"
        label="Username ou email"
        icon={User}
        value={username}
        onChange={setUsername}
        placeholder="o teu username"
        autoComplete="username"
        autoFocus
      />
      <Field
        id="password"
        label="Palavra-passe"
        icon={Lock}
        type="password"
        value={password}
        onChange={setPassword}
        placeholder="a tua palavra-passe"
        autoComplete="current-password"
      />
    </AuthCard>
  );
}

"use client";

import { Lock, Mail, User, UserCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { AuthCard, Field } from "@/components/auth-form";
import { ApiError, post } from "@/lib/api";
import { createSession } from "@/lib/auth";

export default function SignUpPage() {
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function signup() {
    if (password.length < 8) return setError("A palavra-passe precisa de pelo menos 8 caracteres.");
    if (!/^[A-Za-z0-9._-]{3,}$/.test(username))
      return setError("O username só pode ter letras, números, pontos, - e _ (mínimo 3).");
    setBusy(true);
    setError("");
    try {
      const { access_token } = await post<{ access_token: string }>("/auth/signup", {
        full_name: fullName,
        username,
        email,
        password,
      });
      createSession(access_token);
      router.replace("/");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Não consegui falar com o servidor. Tenta daqui a pouco.");
      setBusy(false);
    }
  }

  return (
    <AuthCard
      wide
      title="Criar conta"
      subtitle="Preenche os teus dados para começar"
      error={error}
      busy={busy}
      submitLabel="Criar conta"
      onSubmit={signup}
      footer={
        <>
          Já tens conta?{" "}
          <Link href="/login" className="font-medium text-foreground hover:text-brand">
            Entrar
          </Link>
        </>
      }
    >
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field
          id="fullName"
          label="Nome completo"
          icon={UserCheck}
          value={fullName}
          onChange={setFullName}
          placeholder="o teu nome"
          autoComplete="name"
          autoFocus
        />
        <Field
          id="username"
          label="Username"
          icon={User}
          value={username}
          onChange={setUsername}
          placeholder="ex.: ana.silva"
          autoComplete="username"
        />
      </div>
      <Field
        id="email"
        label="Email de trabalho"
        icon={Mail}
        type="email"
        value={email}
        onChange={setEmail}
        placeholder="nome@empresa.ao"
        autoComplete="email"
      />
      <Field
        id="password"
        label="Palavra-passe"
        icon={Lock}
        type="password"
        value={password}
        onChange={setPassword}
        placeholder="mínimo 8 caracteres"
        autoComplete="new-password"
      />
    </AuthCard>
  );
}

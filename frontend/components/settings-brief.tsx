"use client";

/**
 * Definições → O meu dia: the day's brief at a set hour (with a notification), on
 * which days, what it covers and in what order, the weather's city, the news'
 * interests, how it calls me, and whether the day's first conversation starts
 * from it. Also asked any time: "briefing", "bom dia", "o que tenho hoje?".
 * The text fields start from the saved values (the parent remounts it with a `key`).
 */

import Link from "next/link";
import { useState } from "react";

import { field } from "@/components/page-frame";
import { Toggle } from "@/components/settings-parts";
import type { BriefSectionKey, BriefSettings, UserSettings } from "@/lib/api";
import { cn } from "@/lib/utils";

const DAYS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"];
const SECTIONS: [BriefSectionKey, string][] = [
  ["attention", "À tua espera (confirmações, agentes, procedimentos)"],
  ["baio", "O que o BAIO fez e tem agendado"],
  ["reminders", "Lembretes de hoje"],
  ["weather", "Tempo"],
  ["news", "Notícias dos teus interesses"],
];

export function BriefSettingsForm({
  settings,
  change,
}: {
  settings: UserSettings;
  change: (body: Partial<UserSettings>) => Promise<void>;
}) {
  const brief = settings.brief;
  const [city, setCity] = useState(brief.city);
  const [interests, setInterests] = useState(brief.interests.join(", "));
  const [callMe, setCallMe] = useState(brief.call_me);

  const save = (part: Partial<BriefSettings>) => void change({ brief: { ...brief, ...part } });

  function toggleSection(key: BriefSectionKey) {
    const on = brief.sections.includes(key);
    // kept in the default order
    const next = SECTIONS.map(([k]) => k).filter((k) => (k === key ? !on : brief.sections.includes(k)));
    save({ sections: next });
  }

  function toggleDay(day: number) {
    const days = brief.days.includes(day) ? brief.days.filter((d) => d !== day) : [...brief.days, day].sort();
    save({ days });
  }

  return (
    <div className="space-y-4">
      <p className="text-xs text-muted-foreground">
        Pede-o quando quiseres, por texto ou voz («briefing», «bom dia», «o que tenho hoje?»), ou abre{" "}
        <Link href="/hoje" className="underline">
          O meu dia
        </Link>
        .
      </p>
      <Toggle
        label="Preparar todos os dias"
        detail="Fica pronto à hora marcada e recebes uma notificação."
        checked={brief.enabled}
        onChange={(enabled) => save({ enabled })}
      />
      {brief.enabled && (
        <div className="flex flex-wrap items-center gap-2 pl-1 text-sm">
          <input
            type="time"
            aria-label="Hora do resumo"
            value={brief.at}
            onChange={(e) => e.target.value && save({ at: e.target.value })}
            className="rounded-md border border-input bg-transparent px-2 py-1"
          />
          {DAYS.map((d, i) => (
            <button
              key={d}
              onClick={() => toggleDay(i)}
              className={cn(
                "rounded-md border px-2 py-1 text-xs",
                brief.days.includes(i) ? "border-brand bg-brand/10" : "border-border text-muted-foreground",
              )}
            >
              {d}
            </button>
          ))}
        </div>
      )}
      <div>
        <div className="mb-1 text-sm">O que entra</div>
        <div className="space-y-1">
          {SECTIONS.map(([key, label]) => (
            <label key={key} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={brief.sections.includes(key)} onChange={() => toggleSection(key)} />
              {label}
            </label>
          ))}
        </div>
        <p className="mt-1 text-xs text-muted-foreground">
          Agenda, email e tarefas entram quando ligares as contas do trabalho.
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-sm">
          Cidade do tempo
          <input
            className={cn(field, "mt-1")}
            value={city}
            maxLength={80}
            placeholder="Luanda"
            onChange={(e) => setCity(e.target.value)}
            onBlur={() => city !== brief.city && save({ city: city.trim() })}
          />
        </label>
        <label className="text-sm">
          País dos feriados
          <input
            className={cn(field, "mt-1 uppercase")}
            defaultValue={brief.country}
            maxLength={2}
            placeholder="AO"
            onBlur={(e) => {
              const v = e.target.value.trim().toUpperCase();
              if (/^[A-Z]{2}$/.test(v) && v !== brief.country) save({ country: v });
            }}
          />
        </label>
        <label className="text-sm">
          Como te trato
          <input
            className={cn(field, "mt-1")}
            value={callMe}
            maxLength={40}
            placeholder="o teu primeiro nome"
            onChange={(e) => setCallMe(e.target.value)}
            onBlur={() => callMe !== brief.call_me && save({ call_me: callMe.trim() })}
          />
        </label>
        <label className="text-sm sm:col-span-2">
          Interesses para as notícias (separados por vírgulas)
          <input
            className={cn(field, "mt-1")}
            value={interests}
            placeholder="banca, economia de Angola, tecnologia"
            onChange={(e) => setInterests(e.target.value)}
            onBlur={() => {
              const list = interests
                .split(",")
                .map((s) => s.trim())
                .filter((s) => s.length >= 2)
                .slice(0, 8);
              if (list.join(",") !== brief.interests.join(",")) save({ interests: list });
            }}
          />
        </label>
      </div>
      <Toggle
        label="Também para ouvir"
        detail="Uma versão falada, curta (60 a 90 segundos), que a voz lê."
        checked={brief.spoken}
        onChange={(spoken) => save({ spoken })}
      />
      <Toggle
        label="Começar a primeira conversa do dia pelo resumo"
        detail="Se o resumo de hoje já estiver feito, o BAIO começa por ele."
        checked={brief.on_first_chat}
        onChange={(on_first_chat) => save({ on_first_chat })}
      />
      <Toggle
        label="Contar-mo ao abrir o PC"
        detail="Na app de desktop: na primeira vez do dia que abres ou desbloqueias o PC, o BAIO conta-te o dia."
        checked={brief.on_unlock}
        onChange={(on_unlock) => save({ on_unlock })}
      />
      <Toggle
        label="Fecho do dia"
        detail="O que ficou feito, o que fica para amanhã e a primeira coisa de amanhã, com uma notificação."
        checked={brief.evening}
        onChange={(evening) => save({ evening })}
      />
      {brief.evening && (
        <input
          type="time"
          aria-label="Hora do fecho do dia"
          value={brief.evening_at}
          onChange={(e) => e.target.value && save({ evening_at: e.target.value })}
          className="ml-1 rounded-md border border-input bg-transparent px-2 py-1 text-sm"
        />
      )}
      <Toggle
        label="Avisos durante o dia"
        detail="Uma reunião daqui a 10 minutos, um email importante, um agente que terminou: no ecrã e na voz, num momento calmo."
        checked={brief.alerts}
        onChange={(alerts) => save({ alerts })}
      />
      <div className="flex flex-wrap items-center gap-2 pl-1 text-sm">
        <span>Não incomodar das</span>
        <input
          type="time"
          aria-label="Não incomodar desde"
          value={brief.quiet_from}
          onChange={(e) => e.target.value && save({ quiet_from: e.target.value })}
          className="rounded-md border border-input bg-transparent px-2 py-1"
        />
        <span>às</span>
        <input
          type="time"
          aria-label="Não incomodar até"
          value={brief.quiet_to}
          onChange={(e) => e.target.value && save({ quiet_to: e.target.value })}
          className="rounded-md border border-input bg-transparent px-2 py-1"
        />
        <span className="text-xs text-muted-foreground">(ficam nas notificações, sem aviso)</span>
      </div>
    </div>
  );
}

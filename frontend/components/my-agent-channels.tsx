"use client";

/**
 * O meu agente → Canais: talking to the BAIO from Teams, Telegram, WhatsApp or email (a code
 * asked here and sent from there links the account), or a generic webhook; on/off, the
 * brief and alerts there or not, unlink. Backend: src/chats/channels.
 */

import { MessageCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Switch } from "@/components/settings-parts";
import { Button } from "@/components/ui/button";
import { ConfirmButton } from "@/components/ui/confirm";
import { Input } from "@/components/ui/input";
import { api, patch, post, remove, type ChannelsInfo } from "@/lib/api";

export function Channels() {
  const [info, setInfo] = useState<ChannelsInfo | null>(null);
  const [code, setCode] = useState<{ channel: string; code: string; how: string } | null>(null);
  const [hook, setHook] = useState({ url: "", label: "Webhook" });
  const [inbound, setInbound] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => api<ChannelsInfo>("/channels").then(setInfo, () => setInfo(null)), []);
  useEffect(() => {
    void load();
  }, [load]);

  const fail = (e: unknown) => setError(e instanceof Error ? e.message : String(e));
  const pair = (channel: string) =>
    post<{ code: string; how: string }>(`/channels/${channel}/pair`, {}).then((r) => setCode({ channel, ...r }), fail);
  const addHook = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      const r = await post<{ inbound: string }>("/channels/webhook", hook);
      setInbound(r.inbound);
      setHook({ url: "", label: "Webhook" });
      await load();
    } catch (err) {
      fail(err);
    }
  };

  if (!info) return null;
  const title = Object.fromEntries(info.channels.map((c) => [c.name, c.title]));
  return (
    <div className="space-y-2">
      <p className="mb-3 text-xs text-muted-foreground">
        Fala com o BAIO fora da app, com a mesma memória; a conversa fica também aqui. O resumo do dia e os avisos chegam
        lá (fora do «não incomodar»). Ações que pedem o teu sim: um «sim» com código; as que não se desfazem, só na app.
      </p>
      {info.identities.map((i) => (
        <div key={i.id} className="flex items-start gap-3 rounded-lg border px-3 py-2 text-sm">
          <MessageCircle className="mt-0.5 size-4 shrink-0 text-brand" />
          <div className="min-w-0 flex-1">
            <div className="font-medium">
              {title[i.channel] ?? i.channel}
              <span className="ml-2 text-xs font-normal text-muted-foreground">{i.label}</span>
            </div>
            <label className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
              <input
                type="checkbox"
                checked={i.notify}
                onChange={(e) => patch(`/channels/identities/${i.id}`, { notify: e.target.checked }).then(load, fail)}
              />
              receber lá o resumo do dia e os avisos
            </label>
          </div>
          <Switch
            label={title[i.channel] ?? i.channel}
            checked={i.enabled}
            onChange={(on) => patch(`/channels/identities/${i.id}`, { enabled: on }).then(load, fail)}
          />
          <ConfirmButton variant="ghost" size="sm" onConfirm={() => remove(`/channels/identities/${i.id}`).then(load, fail)}>
            Desligar
          </ConfirmButton>
        </div>
      ))}
      <div className="flex flex-wrap gap-2 pt-1">
        {info.channels
          .filter((c) => c.name !== "webhook")
          .map((c) => (
            <Button key={c.name} variant="outline" size="sm" disabled={!c.available} onClick={() => void pair(c.name)}>
              Ligar {c.title}
            </Button>
          ))}
      </div>
      {info.channels.some((c) => c.name !== "webhook" && !c.available) && (
        <p className="text-xs text-muted-foreground">Os que estão cinzentos ainda não foram ativados neste servidor.</p>
      )}
      {code && (
        <p role="status" className="rounded-lg border border-brand/40 px-3 py-2 text-sm">
          O teu código para {title[code.channel]}: <strong className="font-mono text-base">{code.code}</strong> (vale 10
          minutos). {code.how}
        </p>
      )}
      <form onSubmit={addHook} className="grid gap-2 pt-2 sm:grid-cols-[8rem_1fr_auto]">
        <Input
          placeholder="Nome"
          aria-label="Nome do webhook"
          value={hook.label}
          maxLength={60}
          onChange={(e) => setHook({ ...hook, label: e.target.value })}
        />
        <Input
          placeholder="https://… para onde o BAIO responde (opcional)"
          aria-label="Endereço de resposta"
          value={hook.url}
          onChange={(e) => setHook({ ...hook, url: e.target.value })}
        />
        <Button type="submit" size="sm">
          Criar webhook
        </Button>
      </form>
      {inbound && (
        <p className="text-xs break-all">
          Envia <code>{'{"text": "…"}'}</code> por POST para <code>{inbound}</code> (guarda-o: não volta a aparecer). Com{" "}
          <code>?wait=1</code> a resposta vem logo na resposta; sem ele, vai para o teu endereço, assinada em{" "}
          <code>X-BAIO-Signature</code>.
        </p>
      )}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

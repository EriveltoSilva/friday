"use client";

/**
 * A project (laid out like Claude's): the path at the top, the name and
 * description, a composer that starts a conversation inside it, its recent
 * conversations, and beside them the instructions (the agent follows them
 * in every conversation of the project) and the memory.
 */

import { Brain, ChevronDown, FileText, Lock, Pencil, Pin, PinOff, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useApp } from "@/components/app-shell";
import { Composer } from "@/components/composer";
import { field } from "@/components/page-frame";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Modal } from "@/components/ui/modal";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { useArmed } from "@/components/ui/confirm";
import { api, ApiError, type Chat, patch, PENDING, post, type Project, remove } from "@/lib/api";
import { ago } from "@/lib/time";

export function ProjectPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { reloadProjects, reloadChats, models, model } = useApp();
  const [project, setProject] = useState<Project | null>(null);
  const [chats, setChats] = useState<Chat[] | null>(null);
  const [editing, setEditing] = useState<"details" | "instructions" | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    Promise.all([api<Project>(`/projects/${id}`), api<Chat[]>(`/chats?project_id=${id}`)]).then(
      ([p, c]) => {
        if (cancelled) return;
        setProject(p);
        setChats(c);
      },
      (e) => {
        if (!cancelled && e instanceof ApiError && e.status === 404) router.replace("/projetos");
      },
    );
    return () => {
      cancelled = true;
    };
  }, [id, router]);

  async function change(body: Partial<Pick<Project, "name" | "description" | "instructions" | "pinned">>) {
    const p = await patch<Project>(`/projects/${id}`, body);
    setProject(p);
    void reloadProjects();
  }

  const { armed, press } = useArmed();

  async function destroy() {
    await remove(`/projects/${id}`);
    await Promise.all([reloadProjects(), reloadChats()]);
    router.replace("/projetos");
  }

  async function start(question: string) {
    setBusy(true);
    setError("");
    try {
      const chosen = models.find((m) => m.id === model && !m.default)?.id ?? null;
      const chat = await post<Chat>("/chats", { project_id: id, model: chosen });
      sessionStorage.setItem(PENDING + chat.id, question);
      void reloadChats();
      router.push(`/chat/${chat.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  const longDescription = (project?.description.length ?? 0) > 280 || (project?.description.split("\n").length ?? 0) > 3;

  return (
    <div className="flex h-full flex-col">
      <header className="flex h-12 shrink-0 items-center gap-1 px-3 text-sm">
        <SidebarTrigger className="md:hidden" />
        <Link href="/projetos" className="text-muted-foreground hover:text-foreground">
          Projetos
        </Link>
        <span className="px-1 text-muted-foreground">/</span>
        {project && (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button className="flex min-w-0 items-center gap-1 rounded-md px-1.5 py-1 hover:bg-accent">
                <span className="truncate">{project.name}</span>
                <ChevronDown className="size-3.5 shrink-0 text-muted-foreground" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-48">
              <DropdownMenuItem onSelect={() => setEditing("details")}>
                <Pencil />
                Editar detalhes
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => void change({ pinned: !project.pinned })}>
                {project.pinned ? <PinOff /> : <Pin />}
                {project.pinned ? "Desafixar" : "Fixar"}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="destructive" onSelect={(e) => press("project", e) && void destroy()}>
                <Trash2 />
                {armed("project") ? "Confirmar? (as conversas ficam)" : "Apagar projeto"}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        )}
      </header>

      <div className="flex-1 overflow-y-auto px-4">
        {project && (
          <div className="mx-auto grid max-w-6xl gap-8 pt-6 pb-16 lg:grid-cols-[minmax(0,1fr)_320px]">
            <main className="min-w-0">
              <h1 className="font-serif text-3xl text-foreground/90">{project.name}</h1>
              {project.description && (
                <div className="mt-2">
                  <p
                    className={`text-sm leading-relaxed whitespace-pre-line text-muted-foreground ${expanded ? "" : "line-clamp-3"}`}
                  >
                    {project.description}
                  </p>
                  {longDescription && (
                    <button onClick={() => setExpanded((e) => !e)} className="mt-1 text-sm font-medium hover:underline">
                      {expanded ? "Mostrar menos" : "Mostrar mais"}
                    </button>
                  )}
                </div>
              )}

              <div className="mt-6">
                <Composer
                  onSend={(q) => void start(q)}
                  busy={busy}
                  placeholder={`Nova conversa em ${project.name}`}
                />
                {error && <p className="mt-2 text-sm text-destructive">{error}</p>}
              </div>

              <section className="mt-10">
                <h2 className="mb-1 text-sm text-muted-foreground">Recentes</h2>
                {chats?.length === 0 && (
                  <p className="py-3 text-sm text-muted-foreground">
                    Ainda sem conversas. Começa uma acima, ou move uma para aqui no menu da conversa.
                  </p>
                )}
                <ul className="divide-y divide-border">
                  {chats?.map((c) => (
                    <li key={c.id}>
                      <Link
                        href={`/chat/${c.id}`}
                        className="-mx-2 flex items-center gap-4 rounded-md px-2 py-3.5 text-[15px] transition-colors hover:bg-accent/40"
                      >
                        <span className="flex-1 truncate">{c.title}</span>
                        <span className="shrink-0 text-xs text-muted-foreground">{ago(c.updated_at)}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>
            </main>

            <aside className="space-y-1 lg:pt-14">
              <PanelRow
                icon={<FileText className="size-4" />}
                label="Instruções"
                detail={project.instructions ? project.instructions.split("\n")[0] : undefined}
                action={project.instructions ? "Editar" : "Adicionar"}
                onAction={() => setEditing("instructions")}
              />
              <PanelRow
                icon={<Brain className="size-4" />}
                label="Memória"
                action="Ver"
                href="/memoria"
              />
              <p className="flex items-center gap-1.5 px-1 pt-4 text-xs text-muted-foreground">
                <Lock className="size-3" />
                Privado: só tu vês este projeto
              </p>
            </aside>
          </div>
        )}
      </div>

      {project && editing === "details" && (
        <DetailsModal project={project} onClose={() => setEditing(null)} onSave={change} />
      )}
      {project && editing === "instructions" && (
        <InstructionsModal project={project} onClose={() => setEditing(null)} onSave={change} />
      )}
    </div>
  );
}

function PanelRow({
  icon,
  label,
  detail,
  action,
  onAction,
  href,
}: {
  icon: React.ReactNode;
  label: string;
  detail?: string;
  action: string;
  onAction?: () => void;
  href?: string;
}) {
  const button = "rounded-md px-2 py-1 text-sm hover:bg-accent";
  return (
    <div className="flex items-center gap-3 border-b border-border px-1 py-3">
      <span className="text-muted-foreground">{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="text-sm">{label}</div>
        {detail && <div className="truncate text-xs text-muted-foreground">{detail}</div>}
      </div>
      {href ? (
        <Link href={href} className={button}>
          {action}
        </Link>
      ) : (
        <button onClick={onAction} className={button}>
          {action}
        </button>
      )}
    </div>
  );
}

type Save = (body: Partial<Pick<Project, "name" | "description" | "instructions">>) => Promise<void>;

function DetailsModal({ project, onClose, onSave }: { project: Project; onClose: () => void; onSave: Save }) {
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description);
  const [error, setError] = useState("");
  return (
    <Modal title="Editar detalhes" onClose={onClose}>
      <SaveForm
        error={error}
        disabled={!name.trim()}
        onCancel={onClose}
        onSubmit={async () => {
          try {
            await onSave({ name: name.trim(), description });
            onClose();
          } catch (e) {
            setError(e instanceof Error ? e.message : String(e));
          }
        }}
      >
        <label className="block space-y-1.5">
          <span className="text-sm text-muted-foreground">Nome</span>
          <input autoFocus className={field} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-sm text-muted-foreground">Descrição</span>
          <textarea
            className={`${field} min-h-32 resize-y`}
            value={description}
            maxLength={2000}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
      </SaveForm>
    </Modal>
  );
}

function InstructionsModal({ project, onClose, onSave }: { project: Project; onClose: () => void; onSave: Save }) {
  const [instructions, setInstructions] = useState(project.instructions);
  const [error, setError] = useState("");
  return (
    <Modal title="Instruções do projeto" onClose={onClose}>
      <SaveForm
        error={error}
        onCancel={onClose}
        onSubmit={async () => {
          try {
            await onSave({ instructions });
            onClose();
          } catch (e) {
            setError(e instanceof Error ? e.message : String(e));
          }
        }}
      >
        <p className="text-sm text-muted-foreground">
          O BAIO segue estas instruções em todas as conversas deste projeto.
        </p>
        <textarea
          autoFocus
          className={`${field} min-h-56 resize-y`}
          value={instructions}
          maxLength={20000}
          placeholder="Ex.: responde sempre com uma tabela; o público são os gestores de agência; cita a norma aplicável..."
          onChange={(e) => setInstructions(e.target.value)}
        />
      </SaveForm>
    </Modal>
  );
}

function SaveForm({
  children,
  error,
  disabled,
  onCancel,
  onSubmit,
}: {
  children: React.ReactNode;
  error: string;
  disabled?: boolean;
  onCancel: () => void;
  onSubmit: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="space-y-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        await onSubmit();
        setBusy(false);
      }}
    >
      {children}
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="submit" disabled={disabled || busy}>
          Guardar
        </Button>
      </div>
    </form>
  );
}

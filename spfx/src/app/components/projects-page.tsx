/**
 * The projects (#/projetos), as cards: the latest activity first (or by name), a search,
 * and on each card a pin and a menu (pin, delete: the conversations stay).
 */

import { ArrowUpDown, FolderOpen, MoreHorizontal, Pin, PinOff, Search, Trash2 } from "lucide-react";
import { useState } from "react";

import type { Project } from "../../api/types";
import { Link } from "../lib/router";
import { ago } from "../lib/time";
import { cn } from "../lib/utils";
import { useApp } from "./app-shell";
import { NewProjectDialog } from "./new-project-dialog";
import { Button } from "./ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import { SidebarTrigger } from "./ui/sidebar";
import { useArmed } from "./ui/confirm";

export function ProjectsPage() {
  const { api, projects, reloadProjects, reloadChats } = useApp();
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  const [byName, setByName] = useState(false);
  const [creating, setCreating] = useState(false);

  const q = query.trim().toLowerCase();
  const shown = projects
    .filter((p) => !q || p.name.toLowerCase().includes(q) || p.description.toLowerCase().includes(q))
    .sort((a, b) => (byName ? a.name.localeCompare(b.name, "pt") : b.last_activity.localeCompare(a.last_activity)));

  async function pin(p: Project) {
    await api.patchProject(p.id, { pinned: !p.pinned });
    await reloadProjects();
  }

  const { armed, press } = useArmed();

  async function destroy(p: Project) {
    await api.deleteProject(p.id);
    await Promise.all([reloadProjects(), reloadChats()]);
  }

  return (
    <div className="h-full overflow-y-auto px-4">
      <SidebarTrigger className="mt-3 md:hidden" />
      <div className="mx-auto max-w-4xl pt-10 pb-16">
        <div className="mb-6 flex flex-wrap items-center gap-3">
          <h1 className="font-serif text-3xl text-foreground/90">Projetos</h1>
          <div className="ml-auto flex items-center gap-1">
            <Button
              variant="ghost"
              size="icon"
              title="Procurar"
              onClick={() => {
                setSearching((s) => !s);
                setQuery("");
              }}
              className="text-muted-foreground"
            >
              <Search className="size-4" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              title={byName ? "Ordenar por atividade" : "Ordenar por nome"}
              onClick={() => setByName((b) => !b)}
              className="text-muted-foreground"
            >
              <ArrowUpDown className="size-4" />
            </Button>
            <Button
              size="sm"
              onClick={() => setCreating(true)}
              className="ml-1 bg-foreground text-background hover:bg-foreground/85"
            >
              Novo projeto
            </Button>
          </div>
        </div>

        {searching && (
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && (setSearching(false), setQuery(""))}
            placeholder="Procurar projetos..."
            className="mb-5 w-full rounded-lg border border-input bg-transparent px-3 py-2 text-sm outline-none focus:border-brand/50"
          />
        )}

        {!projects.length && (
          <div className="rounded-2xl border border-dashed border-border px-6 py-12 text-center">
            <p className="text-sm text-muted-foreground">
              Um projeto junta conversas sobre o mesmo assunto, com instruções que o BAIO segue em todas.
            </p>
            <Button size="sm" className="mt-4" onClick={() => setCreating(true)}>
              Criar o primeiro projeto
            </Button>
          </div>
        )}
        {!!projects.length && !shown.length && <p className="text-sm text-muted-foreground">Nada encontrado.</p>}

        <div className="grid gap-3 sm:grid-cols-2">
          {shown.map((p) => (
            <div
              key={p.id}
              className="group relative flex items-center gap-3 rounded-xl bg-card px-4 py-3.5 transition-colors hover:bg-accent/60"
            >
              <Link href={`/projeto/${p.id}`} className="absolute inset-0 rounded-xl" aria-label={p.name} />
              <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
                <FolderOpen className="size-4" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="truncate text-[15px] font-medium">{p.name}</div>
                <div className="text-xs text-muted-foreground">{ago(p.last_activity)}</div>
              </div>
              <div className="relative flex items-center gap-1">
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <button
                      title="Mais"
                      className="rounded-md p-1.5 text-muted-foreground opacity-0 group-hover:opacity-100 hover:bg-background/60 hover:text-foreground data-[state=open]:opacity-100"
                    >
                      <MoreHorizontal className="size-4" />
                    </button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" className="w-40">
                    <DropdownMenuItem onSelect={() => void pin(p)}>
                      {p.pinned ? <PinOff /> : <Pin />}
                      {p.pinned ? "Desafixar" : "Fixar"}
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem variant="destructive" onSelect={(e) => press(p.id, e) && void destroy(p)}>
                      <Trash2 />
                      {armed(p.id) ? "Confirmar? (as conversas ficam)" : "Apagar"}
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
                <button
                  title={p.pinned ? "Desafixar" : "Fixar"}
                  onClick={() => void pin(p)}
                  className={cn(
                    "rounded-md p-1.5 transition-opacity hover:bg-background/60",
                    p.pinned ? "bg-background/40 text-foreground" : "text-muted-foreground opacity-0 group-hover:opacity-100",
                  )}
                >
                  <Pin className={cn("size-4", p.pinned && "fill-current")} />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
      {creating && <NewProjectDialog onClose={() => setCreating(false)} />}
    </div>
  );
}

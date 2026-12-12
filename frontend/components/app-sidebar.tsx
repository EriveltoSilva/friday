"use client";

/**
 * The sidebar (from the wey frontend's, laid out like Claude's): new chat,
 * search, the projects, pinned and recent conversations, and the user at
 * the bottom (with what the BAIO knows about them and, for administrators,
 * the administration).
 */

import {
  Brain,
  ChevronsUpDown,
  Folder,
  FolderInput,
  FolderOpen,
  GraduationCap,
  LogOut,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Plus,
  Search,
  Settings,
  Shield,
  Sun,
  Trash2,
  Plug,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { useApp } from "@/components/app-shell";
import { NotificationsItem } from "@/components/notifications-menu";
import { SidebarHeaderExtra } from "@/components/sidebar-header-extra";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { useArmed } from "@/components/ui/confirm";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuAction,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
  SidebarTrigger,
} from "@/components/ui/sidebar";
import { useSidebar } from "@/hooks/use-sidebar";
import { api, type Chat, type Project } from "@/lib/api";
import { initials } from "@/lib/auth";

export function AppSidebar() {
  const { chats, projects } = useApp();
  const pathname = usePathname();
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  const { setOpen, isMobile, setOpenMobile } = useSidebar();

  const q = query.trim().toLowerCase();
  const shown = (chats ?? []).filter((c) => !q || c.title.toLowerCase().includes(q));
  const pinned = shown.filter((c) => c.pinned);
  const recent = shown.filter((c) => !c.pinned);
  const pinnedProjects = projects.filter((p) => p.pinned && (!q || p.name.toLowerCase().includes(q)));
  const closeOnMobile = () => isMobile && setOpenMobile(false);

  return (
    <Sidebar side="left" variant="sidebar" collapsible="icon">
      <SidebarHeader>
        <div className="flex items-center justify-between gap-2 px-1 pt-1">
          <Link
            href="/"
            className="truncate pl-1 text-lg font-semibold tracking-wide group-data-[collapsible=icon]:hidden"
          >
            Jarvis
          </Link>
          <div className="flex items-center gap-1">
            <SidebarHeaderExtra />
            <SidebarTrigger />
          </div>
        </div>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton asChild tooltip="Nova conversa">
              <Link href="/" onClick={closeOnMobile}>
                <span className="flex size-5 items-center justify-center rounded-full bg-brand text-sidebar-primary-foreground">
                  <Plus className="size-3.5" />
                </span>
                <span>Nova conversa</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton
              tooltip="Pesquisar"
              onClick={() => {
                setOpen(true);
                setSearching((s) => !s);
                setQuery("");
              }}
            >
              <Search />
              <span>Pesquisar</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton asChild tooltip="O meu dia" isActive={pathname === "/hoje"}>
              <Link href="/hoje" onClick={closeOnMobile}>
                <Sun />
                <span>O meu dia</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton asChild tooltip="O meu agente" isActive={pathname === "/meu-agente"}>
              <Link href="/meu-agente" onClick={closeOnMobile}>
                <Plug />
                <span>O meu agente</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton
              asChild
              tooltip="Projetos"
              isActive={pathname.startsWith("/projeto")}
            >
              <Link href="/projetos" onClick={closeOnMobile}>
                <FolderOpen />
                <span>Projetos</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <NotificationsItem />
        </SidebarMenu>
        {searching && (
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && (setSearching(false), setQuery(""))}
            placeholder="Procurar nas conversas..."
            className="mx-1 rounded-md border border-sidebar-border bg-sidebar-accent px-2 py-1.5 text-sm outline-none focus:border-brand/50 group-data-[collapsible=icon]:hidden"
          />
        )}
      </SidebarHeader>

      <SidebarContent className="scrollbar-hide">
        {(pinned.length > 0 || pinnedProjects.length > 0) && (
          <ChatGroup label="Fixadas" chats={pinned} projects={pinnedProjects} onPick={closeOnMobile} />
        )}
        <ChatGroup
          label="Recentes"
          chats={recent}
          onPick={closeOnMobile}
          empty={chats === null ? "A carregar..." : q ? "Nada encontrado" : "Ainda sem conversas"}
        />
      </SidebarContent>

      <SidebarFooter>
        <NavUser />
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}

function ChatGroup({
  label,
  chats,
  projects: shownProjects = [],
  onPick,
  empty,
}: {
  label: string;
  chats: Chat[];
  projects?: Project[];
  onPick: () => void;
  empty?: string;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { isMobile } = useSidebar();
  const { reloadChats, touchChat, projects } = useApp();

  async function change(chat: Chat, body: Partial<Chat>) {
    await api(`/chats/${chat.id}`, { method: "PATCH", body: JSON.stringify(body) });
    await reloadChats();
  }

  async function rename(chat: Chat) {
    const title = window.prompt("Novo nome da conversa", chat.title)?.trim();
    if (title && title !== chat.title) {
      touchChat({ id: chat.id, title });
      await change(chat, { title });
    }
  }

  const { armed, press } = useArmed();

  async function remove(chat: Chat) {
    await api(`/chats/${chat.id}`, { method: "DELETE" });
    if (pathname === `/chat/${chat.id}`) router.replace("/");
    await reloadChats();
  }

  return (
    <SidebarGroup className="group-data-[collapsible=icon]:hidden">
      <SidebarGroupLabel>{label}</SidebarGroupLabel>
      <SidebarMenu>
        {shownProjects.map((p) => (
          <SidebarMenuItem key={p.id}>
            <SidebarMenuButton asChild isActive={pathname === `/projeto/${p.id}`}>
              <Link href={`/projeto/${p.id}`} onClick={onPick} title={p.name}>
                <FolderOpen />
                <span>{p.name}</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        ))}
        {!chats.length && empty && <p className="px-2 py-1 text-xs text-muted-foreground">{empty}</p>}
        {chats.map((chat) => (
          <SidebarMenuItem key={chat.id}>
            <SidebarMenuButton asChild isActive={pathname === `/chat/${chat.id}`}>
              <Link href={`/chat/${chat.id}`} onClick={onPick} title={chat.title}>
                <span>{chat.title}</span>
              </Link>
            </SidebarMenuButton>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <SidebarMenuAction showOnHover>
                  <MoreHorizontal />
                  <span className="sr-only">Mais</span>
                </SidebarMenuAction>
              </DropdownMenuTrigger>
              <DropdownMenuContent
                className="w-44 rounded-lg"
                side={isMobile ? "bottom" : "right"}
                align={isMobile ? "end" : "start"}
              >
                <DropdownMenuItem onSelect={() => change(chat, { pinned: !chat.pinned })}>
                  {chat.pinned ? <PinOff /> : <Pin />}
                  {chat.pinned ? "Desafixar" : "Fixar"}
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => rename(chat)}>
                  <Pencil />
                  Mudar o nome
                </DropdownMenuItem>
                <DropdownMenuSub>
                  <DropdownMenuSubTrigger className="gap-2">
                    <FolderInput className="size-4 text-muted-foreground" />
                    Mover para projeto
                  </DropdownMenuSubTrigger>
                  <DropdownMenuSubContent className="w-48">
                    {projects.map((p) => (
                      <DropdownMenuItem
                        key={p.id}
                        disabled={chat.project_id === p.id}
                        onSelect={() => change(chat, { project_id: p.id })}
                      >
                        <Folder />
                        <span className="truncate">{p.name}</span>
                      </DropdownMenuItem>
                    ))}
                    {!projects.length && (
                      <p className="px-2 py-1.5 text-xs text-muted-foreground">Ainda sem projetos</p>
                    )}
                    {chat.project_id && (
                      <>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem onSelect={() => change(chat, { project_id: null })}>
                          Tirar do projeto
                        </DropdownMenuItem>
                      </>
                    )}
                  </DropdownMenuSubContent>
                </DropdownMenuSub>
                <DropdownMenuSeparator />
                <DropdownMenuItem variant="destructive" onSelect={(e) => press(chat.id, e) && void remove(chat)}>
                  <Trash2 />
                  {armed(chat.id) ? "Confirmar?" : "Apagar"}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </SidebarMenuItem>
        ))}
      </SidebarMenu>
    </SidebarGroup>
  );
}

function NavUser() {
  const { session, logout } = useApp();
  const { isMobile } = useSidebar();
  const who = (
    <>
      <Avatar className="h-8 w-8 rounded-full">
        <AvatarFallback className="rounded-full bg-brand/20 text-xs font-semibold text-brand">
          {initials(session.fullName)}
        </AvatarFallback>
      </Avatar>
      <div className="grid flex-1 text-left text-sm leading-tight">
        <span className="truncate font-medium">{session.fullName}</span>
        <span className="truncate text-xs text-muted-foreground">{session.username}</span>
      </div>
    </>
  );
  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <SidebarMenuButton
              size="lg"
              className="data-[state=open]:bg-sidebar-accent data-[state=open]:text-sidebar-accent-foreground"
            >
              {who}
              <ChevronsUpDown className="ml-auto size-4" />
            </SidebarMenuButton>
          </DropdownMenuTrigger>
          <DropdownMenuContent
            className="w-(--radix-dropdown-menu-trigger-width) min-w-56 rounded-lg"
            side={isMobile ? "bottom" : "right"}
            align="end"
            sideOffset={4}
          >
            <DropdownMenuLabel className="p-0 font-normal">
              <div className="flex items-center gap-2 px-1 py-1.5">{who}</div>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild>
              <Link href="/memoria">
                <Brain />O que o BAIO sabe sobre mim
              </Link>
            </DropdownMenuItem>
            <DropdownMenuItem asChild>
              <Link href="/procedimentos">
                <GraduationCap />
                Os meus procedimentos
              </Link>
            </DropdownMenuItem>
            <DropdownMenuItem asChild>
              <Link href="/definicoes">
                <Settings />
                Definições
              </Link>
            </DropdownMenuItem>
            {session.role === "admin" && (
              <DropdownMenuItem asChild>
                <Link href="/admin">
                  <Shield />
                  Administração
                </Link>
              </DropdownMenuItem>
            )}
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={logout}>
              <LogOut />
              Terminar sessão
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}

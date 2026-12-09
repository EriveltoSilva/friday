/**
 * The sidebar (the web app's, laid out like Claude's): new chat, search, O meu dia, Projetos,
 * O meu agente, pinned and recent conversations, and the user at the bottom (their menu: the
 * memory, the procedures, Definições and, for administrators, Administração).
 */

import {
  Brain,
  ChevronsUpDown,
  Folder,
  FolderInput,
  FolderOpen,
  GraduationCap,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Plug,
  Plus,
  Search,
  Settings,
  Shield,
  Sun,
  Trash2,
} from "lucide-react";
import { useState } from "react";

import type { Chat } from "../../api/types";
import { useSidebar } from "../hooks/use-sidebar";
import { Link, navigate, useRoute } from "../lib/router";
import { initials } from "../lib/utils";
import { useApp } from "./app-shell";
import { Avatar, AvatarFallback } from "./ui/avatar";
import { useArmed } from "./ui/confirm";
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
} from "./ui/dropdown-menu";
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
} from "./ui/sidebar";

export function AppSidebar() {
  const { chats } = useApp();
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  const { setOpen, isMobile, setOpenMobile } = useSidebar();
  const { path } = useRoute();

  const q = query.trim().toLowerCase();
  const shown = (chats ?? []).filter((c) => !q || c.title.toLowerCase().includes(q));
  const pinned = shown.filter((c) => c.pinned);
  const recent = shown.filter((c) => !c.pinned);
  const closeOnMobile = () => isMobile && setOpenMobile(false);

  return (
    <Sidebar side="left" variant="sidebar" collapsible="icon">
      <SidebarHeader>
        <div className="flex items-center justify-between gap-2 px-1 pt-1">
          <Link href="/" className="truncate pl-1 text-lg font-semibold tracking-wide group-data-[collapsible=icon]:hidden">
            Jarvis
          </Link>
          <SidebarTrigger />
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
            <SidebarMenuButton asChild tooltip="O meu dia" isActive={path === "/hoje"}>
              <Link href="/hoje" onClick={closeOnMobile}>
                <Sun />
                <span>O meu dia</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton asChild tooltip="Projetos" isActive={path.startsWith("/projeto")}>
              <Link href="/projetos" onClick={closeOnMobile}>
                <FolderOpen />
                <span>Projetos</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton asChild tooltip="O meu agente" isActive={path === "/meu-agente"}>
              <Link href="/meu-agente" onClick={closeOnMobile}>
                <Plug />
                <span>O meu agente</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
        {searching && (
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && (setSearching(false), setQuery(""))}
            placeholder="Procurar nas conversas..."
            aria-label="Procurar nas conversas"
            className="mx-1 rounded-md border border-sidebar-border bg-sidebar-accent px-2 py-1.5 text-sm outline-none focus:border-brand/50 group-data-[collapsible=icon]:hidden"
          />
        )}
      </SidebarHeader>

      <SidebarContent className="scrollbar-hide">
        {pinned.length > 0 && <ChatGroup label="Fixadas" chats={pinned} onPick={closeOnMobile} />}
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

function ChatGroup({ label, chats, onPick, empty }: { label: string; chats: Chat[]; onPick: () => void; empty?: string }) {
  const { path } = useRoute();
  const { isMobile } = useSidebar();
  const { api, reloadChats, touchChat, projects } = useApp();
  const { armed, press } = useArmed();

  async function change(chat: Chat, body: Parameters<typeof api.patchChat>[1]) {
    await api.patchChat(chat.id, body);
    await reloadChats();
  }

  async function rename(chat: Chat) {
    const title = window.prompt("Novo nome da conversa", chat.title)?.trim();
    if (title && title !== chat.title) {
      touchChat({ id: chat.id, title });
      await change(chat, { title });
    }
  }

  async function remove(chat: Chat) {
    await api.deleteChat(chat.id);
    if (path === `/chat/${chat.id}`) navigate("/", { replace: true });
    await reloadChats();
  }

  return (
    <SidebarGroup className="group-data-[collapsible=icon]:hidden">
      <SidebarGroupLabel>{label}</SidebarGroupLabel>
      <SidebarMenu>
        {!chats.length && empty && <p className="px-2 py-1 text-xs text-muted-foreground">{empty}</p>}
        {chats.map((chat) => (
          <SidebarMenuItem key={chat.id}>
            <SidebarMenuButton asChild isActive={path === `/chat/${chat.id}`}>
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
              <DropdownMenuContent className="w-44 rounded-lg" side={isMobile ? "bottom" : "right"} align={isMobile ? "end" : "start"}>
                <DropdownMenuItem onSelect={() => void change(chat, { pinned: !chat.pinned })}>
                  {chat.pinned ? <PinOff /> : <Pin />}
                  {chat.pinned ? "Desafixar" : "Fixar"}
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => void rename(chat)}>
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
                      <DropdownMenuItem key={p.id} disabled={chat.project_id === p.id} onSelect={() => void change(chat, { project_id: p.id })}>
                        <Folder />
                        <span className="truncate">{p.name}</span>
                      </DropdownMenuItem>
                    ))}
                    {!projects.length && <p className="px-2 py-1.5 text-xs text-muted-foreground">Ainda sem projetos</p>}
                    {chat.project_id && (
                      <>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem onSelect={() => void change(chat, { project_id: null })}>Tirar do projeto</DropdownMenuItem>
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

/** Who is signed in (Entra: no logout here), and their pages. */
function NavUser() {
  const { api } = useApp();
  const { isMobile } = useSidebar();
  const { name, email } = api.user;
  const who = (
    <>
      <Avatar className="h-8 w-8 rounded-full">
        <AvatarFallback className="rounded-full bg-brand/20 text-xs font-semibold text-brand">{initials(name)}</AvatarFallback>
      </Avatar>
      <div className="grid flex-1 text-left text-sm leading-tight">
        <span className="truncate font-medium">{name}</span>
        <span className="truncate text-xs text-muted-foreground">{email}</span>
      </div>
    </>
  );
  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <SidebarMenuButton size="lg" className="data-[state=open]:bg-sidebar-accent data-[state=open]:text-sidebar-accent-foreground">
              {who}
              <ChevronsUpDown className="ml-auto size-4" />
            </SidebarMenuButton>
          </DropdownMenuTrigger>
          <DropdownMenuContent className="w-(--radix-dropdown-menu-trigger-width) min-w-56 rounded-lg" side={isMobile ? "bottom" : "right"} align="end" sideOffset={4}>
            <DropdownMenuLabel className="p-0 font-normal">
              <div className="flex items-center gap-2 px-1 py-1.5">{who}</div>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => navigate("/memoria")}>
              <Brain />O que o BAIO sabe sobre mim
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => navigate("/procedimentos")}>
              <GraduationCap />
              Os meus procedimentos
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => navigate("/definicoes")}>
              <Settings />
              Definições
            </DropdownMenuItem>
            {api.user.isAdmin && (
              <DropdownMenuItem onSelect={() => navigate("/admin")}>
                <Shield />
                Administração
              </DropdownMenuItem>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}

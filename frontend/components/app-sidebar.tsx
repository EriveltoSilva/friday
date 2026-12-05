"use client";

/**
 * The sidebar (from the wey frontend's, laid out like Claude's): new chat,
 * search, pinned and recent conversations, and the user at the bottom.
 */

import { ChevronsUpDown, LogOut, MoreHorizontal, Pencil, Pin, PinOff, Plus, Search, Trash2 } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { useApp } from "@/components/app-shell";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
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
import { api, type Chat } from "@/lib/api";
import { initials } from "@/lib/auth";

export function AppSidebar() {
  const { chats } = useApp();
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  const { setOpen, isMobile, setOpenMobile } = useSidebar();

  const q = query.trim().toLowerCase();
  const shown = (chats ?? []).filter((c) => !q || c.title.toLowerCase().includes(q));
  const pinned = shown.filter((c) => c.pinned);
  const recent = shown.filter((c) => !c.pinned);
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

function ChatGroup({
  label,
  chats,
  onPick,
  empty,
}: {
  label: string;
  chats: Chat[];
  onPick: () => void;
  empty?: string;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { isMobile } = useSidebar();
  const { reloadChats, touchChat } = useApp();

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

  async function remove(chat: Chat) {
    if (!window.confirm(`Apagar "${chat.title}"? Não dá para desfazer.`)) return;
    await api(`/chats/${chat.id}`, { method: "DELETE" });
    if (pathname === `/chat/${chat.id}`) router.replace("/");
    await reloadChats();
  }

  return (
    <SidebarGroup className="group-data-[collapsible=icon]:hidden">
      <SidebarGroupLabel>{label}</SidebarGroupLabel>
      <SidebarMenu>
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
                <DropdownMenuSeparator />
                <DropdownMenuItem variant="destructive" onSelect={() => remove(chat)}>
                  <Trash2 />
                  Apagar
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

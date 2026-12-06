"use client";

/**
 * What the BAIO did while I was away (background agents, scheduled jobs): a bell in the
 * sidebar with the count of unread ones; open, the list, each going to its conversation.
 */

import { Bell } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { SidebarMenuButton, SidebarMenuItem } from "@/components/ui/sidebar";
import { api, type Notice, post } from "@/lib/api";
import { ago } from "@/lib/time";

export function NotificationsItem() {
  const router = useRouter();
  const [notices, setNotices] = useState<Notice[]>([]);
  const load = useCallback(() => api<Notice[]>("/notifications").then(setNotices, () => {}), []);
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 30_000);
    return () => window.clearInterval(timer);
  }, [load]);
  const unread = notices.filter((n) => !n.read_at).length;

  async function open(n: Notice) {
    if (!n.read_at) await post(`/notifications/${n.id}/read`, {}).catch(() => {});
    void load();
    if (n.chat_id) router.push(`/chat/${n.chat_id}`);
  }

  return (
    <SidebarMenuItem>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <SidebarMenuButton tooltip="Notificações">
            <Bell />
            <span>Notificações</span>
            {unread > 0 && (
              <span className="ml-auto rounded-full bg-brand px-1.5 text-xs text-sidebar-primary-foreground">{unread}</span>
            )}
          </SidebarMenuButton>
        </DropdownMenuTrigger>
        <DropdownMenuContent side="right" align="start" className="w-80">
          <DropdownMenuLabel className="flex items-center justify-between">
            Notificações
            {unread > 0 && (
              <button
                className="text-xs font-normal text-muted-foreground hover:text-foreground"
                onClick={() => void post("/notifications/read", {}).then(load)}
              >
                Marcar como lidas
              </button>
            )}
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          {!notices.length && <p className="px-2 py-3 text-xs text-muted-foreground">Nada de novo.</p>}
          {notices.slice(0, 12).map((n) => (
            <DropdownMenuItem key={n.id} onSelect={() => void open(n)} className="flex-col items-start gap-0.5">
              <span className={n.read_at ? "text-muted-foreground" : "font-medium"}>{n.title}</span>
              {n.body && <span className="line-clamp-2 text-xs text-muted-foreground">{n.body}</span>}
              <span className="text-[11px] text-muted-foreground">{ago(n.created_at)}</span>
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
    </SidebarMenuItem>
  );
}

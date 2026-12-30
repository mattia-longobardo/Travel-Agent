"use client";
import { useRouter } from "next/navigation";
import { BarChart3, ChevronDown, LogOut, Settings, Users } from "lucide-react";
import { logout } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import type { Me } from "@/lib/types";

function initials(name?: string) {
  if (!name) return "·";
  return name.trim().slice(0, 2).toUpperCase();
}

export function AccountMenu({ user }: { user: Me | null }) {
  const router = useRouter();

  async function doLogout() {
    await logout();
    router.push("/login");
  }

  return (
    <div className="mt-2 flex items-center gap-3 border-t px-2 pt-3">
      <span className="grid size-8 place-items-center rounded-[3px] bg-accent text-xs font-bold">
        {initials(user?.username)}
      </span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-semibold">{user?.username ?? "—"}</div>
        <div className="truncate text-xs text-muted-foreground">{user?.email ?? ""}</div>
      </div>
      <DropdownMenu>
        <DropdownMenuTrigger render={<Button type="button" variant="ghost" size="icon-sm" aria-label="Account" />}>
          <ChevronDown aria-hidden="true" />
        </DropdownMenuTrigger>
        <DropdownMenuContent side="top" sideOffset={8} className="w-48 rounded-lg">
          <div className="px-2 py-1.5 text-xs text-muted-foreground">{user?.email ?? ""}</div>
          <DropdownMenuItem className="py-2" onClick={() => router.push("/settings")}>
            <Settings aria-hidden="true" />
            Impostazioni
          </DropdownMenuItem>
          {user?.is_admin && (
            <DropdownMenuItem className="py-2" onClick={() => router.push("/admin/users")}>
              <Users aria-hidden="true" />
              Gestione utenti
            </DropdownMenuItem>
          )}
          {user?.is_admin && (
            <DropdownMenuItem className="py-2" onClick={() => router.push("/admin/costs")}>
              <BarChart3 aria-hidden="true" />
              Costi
            </DropdownMenuItem>
          )}
          <DropdownMenuItem className="py-2" onClick={doLogout}>
            <LogOut aria-hidden="true" />
            Esci
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

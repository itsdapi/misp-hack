import type { ReactNode } from "react"
import { DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Button, LoadingIcon } from "@/components/ui/button"

export function ToolbarMenuTrigger({ children, busy = false }: { children: ReactNode; busy?: boolean }) {
  return (
    <DropdownMenuTrigger asChild>
      <Button type="button" variant="ghost" size="sm" aria-busy={busy} className="h-8 rounded-none px-2 text-xs font-medium text-foreground">
        {busy && <LoadingIcon className="size-3.5" />}
        {children}
      </Button>
    </DropdownMenuTrigger>
  )
}

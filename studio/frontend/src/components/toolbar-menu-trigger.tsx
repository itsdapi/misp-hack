import type { ReactNode } from "react"
import { DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Button } from "@/components/ui/button"

export function ToolbarMenuTrigger({ children }: { children: ReactNode }) {
  return <DropdownMenuTrigger asChild><Button type="button" variant="ghost" size="sm" className="h-8 rounded-none px-2 text-xs font-medium text-foreground">{children}</Button></DropdownMenuTrigger>
}

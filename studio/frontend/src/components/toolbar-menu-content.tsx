import type { ReactNode } from "react"
import { DropdownMenuContent } from "@/components/ui/dropdown-menu"

export function ToolbarMenuContent({ children }: { children: ReactNode }) {
  return <DropdownMenuContent align="start" className="w-64 p-1">{children}</DropdownMenuContent>
}

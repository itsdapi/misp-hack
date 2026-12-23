import { CheckIcon, LanguagesIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { LOCALES, useI18n } from "@/i18n"
import { cn } from "@/lib/utils"

export function LanguageSwitcher({ compact = false }: { compact?: boolean }) {
  const { locale, setLocale, t } = useI18n()
  const current = LOCALES.find((item) => item.value === locale) ?? LOCALES[0]

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size={compact ? "icon-sm" : "sm"}
          className="shrink-0 text-muted-foreground hover:text-foreground"
          aria-label={t("language.switch")}
          title={t("language.switch")}
        >
          <LanguagesIcon className="size-3.5" />
          {compact ? (
            <span className="sr-only">{current.label}</span>
          ) : (
            <span className="text-[11px] font-medium">{current.short}</span>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-40">
        <DropdownMenuLabel>{t("language.label")}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {LOCALES.map((item) => (
          <DropdownMenuItem
            key={item.value}
            onSelect={() => setLocale(item.value)}
            className={cn("justify-between", item.value === locale && "text-primary")}
          >
            <span>{item.label}</span>
            {item.value === locale ? <CheckIcon className="size-3" /> : null}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

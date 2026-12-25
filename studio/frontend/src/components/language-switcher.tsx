import { LanguagesIcon } from "lucide-react"
import {
  DropdownMenu,
  DropdownMenuSub,
  DropdownMenuSubTrigger,
  DropdownMenuSubContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
} from "@/components/ui/dropdown-menu"
import { LOCALES, useI18n } from "@/i18n"
import { ToolbarMenuTrigger } from "@/components/toolbar-menu-trigger"
import { ToolbarMenuContent } from "@/components/toolbar-menu-content"

export function SettingsMenu({ labelText }: { labelText: string }) {
  const { locale, setLocale, t } = useI18n()

  return (
    <DropdownMenu>
      <ToolbarMenuTrigger>{labelText}</ToolbarMenuTrigger>
      <ToolbarMenuContent>
        <DropdownMenuSub>
          <DropdownMenuSubTrigger><LanguagesIcon />{t("language.label")}</DropdownMenuSubTrigger>
          <DropdownMenuSubContent>
            <DropdownMenuRadioGroup value={locale} onValueChange={(value) => setLocale(value as typeof locale)}>
              {LOCALES.map((item) => <DropdownMenuRadioItem key={item.value} value={item.value}>{item.label}</DropdownMenuRadioItem>)}
            </DropdownMenuRadioGroup>
          </DropdownMenuSubContent>
        </DropdownMenuSub>
      </ToolbarMenuContent>
    </DropdownMenu>
  )
}

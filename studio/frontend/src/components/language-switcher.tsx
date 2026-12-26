import { LanguagesIcon } from "lucide-react"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuItem,
  DropdownMenuSub,
  DropdownMenuSubTrigger,
  DropdownMenuSubContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
} from "@/components/ui/dropdown-menu"
import { LOCALES, useI18n } from "@/i18n"
import { ToolbarMenuTrigger } from "@/components/toolbar-menu-trigger"
import { ToolbarMenuContent } from "@/components/toolbar-menu-content"
import { copyError } from "@/lib/toast-error"
import { useStudioStore } from "@/store/studio"

export function SettingsMenu({ labelText }: { labelText: string }) {
  const { locale, setLocale, t } = useI18n()
  const autoUsbRefresh = useStudioStore((state) => state.autoUsbRefresh)
  const setAutoUsbRefresh = useStudioStore((state) => state.setAutoUsbRefresh)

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
        <DropdownMenuCheckboxItem checked={autoUsbRefresh} onCheckedChange={setAutoUsbRefresh}>
          {t("settings.autoUsbRefresh")}
        </DropdownMenuCheckboxItem>
        <DropdownMenuItem
          onSelect={() => void copyError(t("settings.testErrorTitle"), t("settings.testErrorDescription"))}
        >
          {t("settings.testErrorCopy")}
        </DropdownMenuItem>
      </ToolbarMenuContent>
    </DropdownMenu>
  )
}

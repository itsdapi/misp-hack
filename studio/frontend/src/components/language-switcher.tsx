import { BookOpenIcon, DownloadIcon, LanguagesIcon } from "lucide-react"
import { toast } from "sonner"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubTrigger,
  DropdownMenuSubContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
} from "@/components/ui/dropdown-menu"
import { LOCALES, useI18n } from "@/i18n"
import { ToolbarMenuTrigger } from "@/components/toolbar-menu-trigger"
import { ToolbarMenuContent } from "@/components/toolbar-menu-content"
import { getBackend } from "@/lib/backend"
import { toastError } from "@/lib/toast-error"
import { useStudioStore } from "@/store/studio"

function logArchiveName() {
  const now = new Date()
  const pad = (value: number) => String(value).padStart(2, "0")
  return `misp-studio-logs-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}.zip`
}

export function SettingsMenu({ labelText }: { labelText: string }) {
  const { locale, setLocale, t } = useI18n()
  const autoUsbRefresh = useStudioStore((state) => state.autoUsbRefresh)
  const setAutoUsbRefresh = useStudioStore((state) => state.setAutoUsbRefresh)
  const previewConfirmRequired = useStudioStore((state) => state.previewConfirmRequired)
  const setPreviewConfirmRequired = useStudioStore((state) => state.setPreviewConfirmRequired)
  const unverifiedModules = useStudioStore(state => state.unverifiedModules)
  const setUnverifiedModules = useStudioStore(state => state.setUnverifiedModules)
  const showEqBandLabel = useStudioStore((state) => state.showEqBandLabel)
  const setShowEqBandLabel = useStudioStore((state) => state.setShowEqBandLabel)
  const openUserGuide = useStudioStore((state) => state.openUserGuide)

  const exportLogs = async () => {
    const backend = getBackend()
    if (backend.runtime !== "tauri") {
      toastError(t("settings.exportLogsFailed"), {
        description: t("settings.exportLogsDesktopOnly"),
        duration: 8000,
      })
      return
    }
    const picked = await backend.pickSave({
      title: t("settings.exportLogsDialogTitle"),
      defaultPath: logArchiveName(),
      filters: [{ name: t("settings.exportLogsFilterName"), extensions: ["zip"] }],
    })
    if (picked.cancelled) return
    if ("error" in picked) {
      toastError(t("settings.exportLogsFailed"), { description: picked.error, duration: 9000 })
      return
    }
    const path = /\.zip$/i.test(picked.path) ? picked.path : `${picked.path}.zip`
    const response = await backend.request<{ path: string; fileCount: number; size: number }>(
      "export_logs",
      { path }
    )
    if (!response.ok || !response.data) {
      toastError(t("settings.exportLogsFailed"), {
        description: response.error ?? t("project.error.unknownCore"),
        duration: 9000,
      })
      return
    }
    toast.success(t("settings.exportLogsSuccess"), {
      description: t("settings.exportLogsSuccessDesc", {
        path: response.data.path,
        count: response.data.fileCount,
      }),
    })
  }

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
        <DropdownMenuCheckboxItem checked={previewConfirmRequired} onCheckedChange={setPreviewConfirmRequired}>
          {t("settings.previewConfirm")}
        </DropdownMenuCheckboxItem>
        <DropdownMenuCheckboxItem checked={showEqBandLabel} onCheckedChange={setShowEqBandLabel}>
          {t("settings.eqBandLabel")}
        </DropdownMenuCheckboxItem>
        <DropdownMenuCheckboxItem checked={unverifiedModules} onCheckedChange={setUnverifiedModules}>
          {t("settings.unverifiedModules")}
        </DropdownMenuCheckboxItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => void exportLogs()}>
          <DownloadIcon />
          {t("settings.exportLogs")}
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={openUserGuide}>
          <BookOpenIcon />
          {t("userGuide.reopen")}
        </DropdownMenuItem>
      </ToolbarMenuContent>
    </DropdownMenu>
  )
}

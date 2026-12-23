import { useState } from "react"
import { RefreshCwIcon, UsbIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { useI18n } from "@/i18n"
import { getBackend } from "@/lib/backend"
import { cn } from "@/lib/utils"

type DeviceCheckPhase = "idle" | "checking" | "connected" | "error"

type DeviceCheckResponse = {
  ok: boolean
  state: "uboot" | "normal-shared"
  busid?: string
}

export function MaintenanceDeviceCheck({ disabled = false }: { disabled?: boolean }) {
  const { t } = useI18n()
  const [phase, setPhase] = useState<DeviceCheckPhase>("idle")
  const [detail, setDetail] = useState<string | null>(null)
  const desktop = getBackend().runtime === "tauri"
  const checking = phase === "checking"

  const check = async () => {
    if (checking) return
    const backend = getBackend()
    if (backend.runtime !== "tauri") {
      setPhase("error")
      setDetail(t("backend.desktopOnly"))
      return
    }
    setPhase("checking")
    setDetail(null)
    const response = await backend.request<DeviceCheckResponse>("check_device", {})
    if (!response.ok || !response.data) {
      setPhase("error")
      setDetail(response.error ?? t("hw.check.hint"))
      return
    }
    setPhase("connected")
    setDetail(
      response.data.state === "uboot"
        ? t("hw.check.stateUboot")
        : t("hw.check.stateNormal", { busid: response.data.busid ?? "—" })
    )
  }

  const title =
    phase === "connected"
      ? t("hw.check.connected")
      : phase === "error"
        ? t("hw.check.failed")
        : checking
          ? t("hw.check.checking")
          : t("hw.check.idle")

  return (
    <div className="flex w-full max-w-[460px] items-center gap-2 rounded-lg border border-border/70 bg-card/50 px-3 py-2 text-left">
      <span
        className={cn(
          "size-1.5 shrink-0 rounded-full",
          phase === "connected"
            ? "bg-success"
            : phase === "error"
              ? "bg-destructive"
              : checking
                ? "bg-primary animate-pulse"
                : "bg-muted-foreground/60"
        )}
      />
      <UsbIcon className="size-3.5 shrink-0 text-muted-foreground" />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="text-[11px] font-medium text-foreground">{title}</span>
        <span className="truncate text-[9.5px] text-muted-foreground" title={detail ?? undefined}>
          {detail ?? t("hw.check.hint")}
        </span>
      </div>
      <Button
        type="button"
        variant="outline"
        size="xs"
        className="shrink-0"
        disabled={checking || disabled || !desktop}
        onClick={() => void check()}
        title={desktop ? undefined : t("hw.check.desktopTitle")}
      >
        <RefreshCwIcon className={cn("size-3", checking && "animate-spin")} />
        {checking ? t("hw.check.checkingAction") : t("hw.check.recheck")}
      </Button>
    </div>
  )
}

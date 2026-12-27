import { useEffect, useRef, useState } from "react"
import { RefreshCwIcon, UsbIcon } from "lucide-react"

import { HardwareErrorDialog } from "@/components/hardware-error-dialog"
import { Button } from "@/components/ui/button"
import { TooltipHint } from "@/components/ui/tooltip"
import { useI18n } from "@/i18n"
import { getBackend } from "@/lib/backend"
import { usbDeviceCheckDetail } from "@/lib/hardware"
import { cn } from "@/lib/utils"
import { useStudioStore } from "@/store/studio"

export function MaintenanceDeviceCheck({
  disabled = false,
  checkOnOpen = false,
  forFlash = false,
}: {
  disabled?: boolean
  checkOnOpen?: boolean
  forFlash?: boolean
}) {
  const { t } = useI18n()
  const result = useStudioStore((state) => state.usbDeviceCheck)
  const checkMode = useStudioStore((state) => state.usbCheckMode)
  const checking = checkMode === "foreground"
  const check = useStudioStore((state) => state.checkUsbDevice)
  const autoUsbRefresh = useStudioStore((state) => state.autoUsbRefresh)
  const [error, setError] = useState<string | null>(null)
  const desktop = getBackend().runtime === "tauri"
  const autoChecked = useRef(false)
  const phase = result ? (result.state === "error" ? "error" : "connected") : checking ? "checking" : "idle"

  useEffect(() => {
    if (!autoUsbRefresh || !checkOnOpen || !desktop || disabled || autoChecked.current) return
    autoChecked.current = true
    void check()
  }, [autoUsbRefresh, check, checkOnOpen, desktop, disabled])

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
        {phase === "error" ? (
          <>
            {forFlash && !disabled && checkMode === null ? (
              <p className="text-[9.5px] leading-relaxed text-muted-foreground">
                {t("hw.check.flashTroubleshooting")}
              </p>
            ) : null}
            <button
              type="button"
              className="w-fit text-[9.5px] text-destructive underline"
              onClick={() => setError(usbDeviceCheckDetail(result))}
            >
              {t("hw.dialog.errorDetails")}
            </button>
          </>
        ) : !forFlash || phase === "connected" ? (
          <span className="truncate text-[9.5px] text-muted-foreground">
            {usbDeviceCheckDetail(result)}
          </span>
        ) : null}
      </div>
      <TooltipHint content={desktop ? undefined : t("hw.check.desktopTitle")}>
        <Button
          type="button"
          variant="outline"
          size="xs"
          className={cn("w-[94px]", checkMode === "background" && !disabled && "disabled:opacity-100")}
          disabled={checkMode !== null || disabled || !desktop}
          loading={checking}
          onClick={async () => {
            const updated = await check()
            if (updated?.state === "error") setError(updated.error)
          }}
        >
          {!checking && <RefreshCwIcon className="size-3" />}
          {checking ? t("hw.check.checkingAction") : t("hw.check.recheck")}
        </Button>
      </TooltipHint>
      <HardwareErrorDialog
        title={t("hw.check.failed")}
        error={error}
        onClose={() => setError(null)}
      />
    </div>
  )
}

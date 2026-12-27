import { LoaderCircleIcon, RefreshCwIcon, UsbIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { TooltipHint } from "@/components/ui/tooltip"
import { useI18n } from "@/i18n"
import { getBackend } from "@/lib/backend"
import {
  connectionBadgeVariant,
  connectionHint,
  connectionLabel,
  usbDeviceCheckDetail,
  type HardwareConnection,
} from "@/lib/hardware"
import { cn } from "@/lib/utils"
import { useStudioStore } from "@/store/studio"

function dotClass(connection: HardwareConnection) {
  switch (connection.phase) {
    case "ready":
      return "bg-success"
    case "probing":
      return "bg-primary animate-pulse"
    case "multiple":
    case "busy":
    case "silent":
      return "bg-warning"
    case "error":
      return "bg-destructive"
    default:
      return "bg-muted-foreground/60"
  }
}

export function HardwareConnectionControl() {
  const { t } = useI18n()
  const check = useStudioStore((state) => state.checkUsbDevice)
  const result = useStudioStore((state) => state.usbDeviceCheck)
  const checkMode = useStudioStore((state) => state.usbCheckMode)
  const isProbing = checkMode === "foreground"
  const isBrowser = getBackend().runtime === "browser"
  const phase = isBrowser ? "browser"
    : result?.state === "error" ? "error"
    : result ? "ready"
    : isProbing ? "probing" : "idle"
  const label = phase === "error" ? t("hw.check.failed") : connectionLabel(phase)
  const hint = isBrowser ? t("hw.connHint.browser") : usbDeviceCheckDetail(result)

  return (
    <div className="flex shrink-0 items-center gap-1">
      <TooltipHint content={hint}>
        <Badge
          variant={connectionBadgeVariant(phase)}
          className="gap-1.5 border-transparent bg-transparent px-2 py-1 text-[10.5px] font-normal"
        >
          <span>{label}</span>
        </Badge>
      </TooltipHint>
      <TooltipHint content={isBrowser ? t("hw.connection.browserTitle") : t("hw.connection.probeTitle")}>
        <Button
          type="button"
          variant="ghost"
          size="xs"
          className={cn("w-[84px]", checkMode === "background" && "disabled:opacity-100")}
          disabled={checkMode !== null || isBrowser}
          aria-busy={isProbing}
          onClick={() => void check()}
          aria-label={isProbing ? t("hw.connection.probingAria") : t("hw.connection.detectAria")}
        >
          {isProbing ? (
            <LoaderCircleIcon className="size-3 animate-spin" />
          ) : (
            <RefreshCwIcon className="size-3" />
          )}
          <span>
            {isProbing
              ? t("hw.connection.probingAction")
              : phase === "idle"
                ? t("hw.connection.detectAction")
                : t("hw.connection.retryAction")}
          </span>
        </Button>
      </TooltipHint>
    </div>
  )
}

export function HardwareConnectionPanel() {
  const { t, formatList } = useI18n()
  const connection = useStudioStore((state) => state.connection)
  const probeConnection = useStudioStore((state) => state.probeConnection)
  const isProbing = connection.phase === "probing"
  const isBrowser = connection.phase === "browser"
  const info = connection.info

  return (
    <section
      aria-label={t("hw.connection.panelAria")}
      className="w-full max-w-[480px] rounded-lg border border-border/80 bg-card/60 px-3 py-2.5 text-left"
    >
      <div className="flex items-center justify-between gap-2">
        <Badge
          variant={connectionBadgeVariant(connection.phase)}
          className="gap-1.5 px-2 py-0.5 text-[10.5px]"
        >
          <span className={cn("size-1.5 rounded-full", dotClass(connection))} />
          <UsbIcon className="size-3" />
          <span>{connectionLabel(connection.phase)}</span>
        </Badge>
        <TooltipHint content={isBrowser ? t("hw.connection.browserTitle") : t("hw.connection.probeTitle")}>
          <Button
            type="button"
            variant="outline"
            size="xs"
            disabled={isProbing || isBrowser}
            aria-busy={isProbing}
            onClick={() => void probeConnection()}
          >
            {isProbing ? (
              <LoaderCircleIcon className="size-3 animate-spin" />
            ) : (
              <RefreshCwIcon className="size-3" />
            )}
            {isProbing
              ? t("hw.connection.probingAction")
              : connection.phase === "idle"
                ? t("hw.connection.detectButton")
                : t("hw.connection.retryButton")}
          </Button>
        </TooltipHint>
      </div>
      <p className="mt-2 text-[11px] leading-relaxed text-muted-foreground" role="status">
        {connectionHint(connection)}
      </p>
      {connection.phase === "ready" && info ? (
        <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 border-t border-border/70 pt-2 text-[10.5px] text-muted-foreground">
          <div>
            <dt className="inline">{t("hw.connection.port")}</dt>
            <dd className="inline text-foreground/90">{formatList(connection.ports) || "—"}</dd>
          </div>
          <div>
            <dt className="inline">{t("hw.connection.protocolVer")}</dt>
            <dd className="inline text-foreground/90">{info.protocolVer}</dd>
          </div>
          <div>
            <dt className="inline">{t("hw.connection.sdk")}</dt>
            <dd className="inline text-foreground/90">{info.sdkName || "—"}</dd>
          </div>
          <div>
            <dt className="inline">{t("hw.connection.comm")}</dt>
            <dd className="inline text-foreground/90">{info.comm_type}</dd>
          </div>
          <div>
            <dt className="inline">{t("hw.connection.pid")}</dt>
            <dd className="inline text-foreground/90">{info.pid || "—"}</dd>
          </div>
          <div>
            <dt className="inline">{t("hw.connection.vid")}</dt>
            <dd className="inline text-foreground/90">{info.vid || "—"}</dd>
          </div>
        </dl>
      ) : null}
    </section>
  )
}

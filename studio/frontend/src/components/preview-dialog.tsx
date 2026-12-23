import { AlertTriangleIcon, InfoIcon, LoaderCircleIcon, PlayIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { useI18n } from "@/i18n"
import { modeLabel, type PreviewStatus } from "@/lib/types"
import { useStudioStore } from "@/store/studio"

const STATUS_KEYS = {
  sending: "preview.status.sending",
  applied: "preview.status.applied",
  partial: "preview.status.partial",
  failed: "preview.status.failed",
  noop: "preview.status.noop",
} as const satisfies Record<PreviewStatus | "sending", string>

function statusBadgeVariant(status: PreviewStatus | "sending") {
  if (status === "applied") return "success" as const
  if (status === "partial") return "warning" as const
  if (status === "failed") return "destructive" as const
  return "amber" as const
}

export function PreviewDialog() {
  const { t, formatList } = useI18n()
  const open = useStudioStore((state) => state.ui.previewNoticeOpen)
  const running = useStudioStore((state) => state.previewRunning)
  const pending = useStudioStore((state) => state.previewPending)
  const preview = useStudioStore((state) => state.lastPreview)
  const closePreviewNotice = useStudioStore((state) => state.closePreviewNotice)

  const meta = running ? pending : preview
  const status = running ? "sending" : preview?.status ?? "failed"

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && !running) closePreviewNotice()
      }}
    >
      <DialogContent
        className="flex max-h-[90vh] flex-col gap-0 overflow-hidden p-0 sm:max-w-[560px]"
        onEscapeKeyDown={(event) => {
          if (running) event.preventDefault()
        }}
        onInteractOutside={(event) => {
          if (running) event.preventDefault()
        }}
      >
        <DialogHeader className="shrink-0 px-5 pb-2 pt-4 pr-12">
          <div className="flex items-center gap-2.5">
            <span className="flex size-8 shrink-0 items-center justify-center rounded-lg border border-primary/30 bg-primary/10 text-primary">
              {running ? (
                <LoaderCircleIcon className="size-4 animate-spin" />
              ) : (
                <PlayIcon className="size-4" />
              )}
            </span>
            <DialogTitle>{t("preview.title")}</DialogTitle>
            <Badge variant={statusBadgeVariant(status)} className="ml-auto">
              {t(STATUS_KEYS[status])}
            </Badge>
          </div>
          <DialogDescription>
            {running ? t("preview.desc.running") : t("preview.desc.idle")}
          </DialogDescription>
        </DialogHeader>

        <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-5 pb-3 text-[11px]">
          {meta ? (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-border/80 bg-card/60 px-3 py-2 text-muted-foreground">
              <span>
                {t("preview.modeLabel")}<span className="font-medium text-foreground">{modeLabel(meta.mode)}</span>
              </span>
              <span>
                {t("preview.targetLabel")}
                <span className="font-medium text-foreground">
                  {meta.side === "A" ? t("preview.targetA") : t("preview.targetB")}
                </span>
              </span>
            </div>
          ) : null}

          {running ? (
            <div className="space-y-1.5 rounded-lg border border-border/80 bg-card/60 px-3 py-3 text-muted-foreground">
              <p className="flex items-center gap-2">
                <LoaderCircleIcon className="size-4 shrink-0 animate-spin text-primary" />
                <span>{t("preview.runningNotice")}</span>
              </p>
              <p className="text-[10px] leading-relaxed">{t("preview.runningScope")}</p>
            </div>
          ) : null}

          {!running && preview ? (
            <>
              {preview.stale ? (
                <div className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-warning" role="status">
                  <AlertTriangleIcon className="mt-0.5 size-3.5 shrink-0" />
                  <span>{t("preview.staleReason")}</span>
                </div>
              ) : null}

              {preview.error ? (
                <div
                  className={`flex items-start gap-2 rounded-lg border px-3 py-2 ${
                    preview.status === "partial"
                      ? "border-warning/40 bg-warning/10 text-warning"
                      : "border-destructive/40 bg-destructive/10 text-destructive"
                  }`}
                  role="alert"
                >
                  <AlertTriangleIcon className="mt-0.5 size-3.5 shrink-0" />
                  <div className="min-w-0 space-y-1">
                    <p className="break-all">{preview.error}</p>
                    {preview.status === "partial" ? (
                      <p className="text-[10.5px] opacity-90">{t("preview.partialWarning")}</p>
                    ) : null}
                  </div>
                </div>
              ) : null}

              <dl className="grid grid-cols-3 gap-2">
                <div className="rounded-lg border border-border/80 bg-card/50 px-2.5 py-2">
                  <dt className="text-[10px] text-muted-foreground">{t("preview.nodes")}</dt>
                  <dd className="mt-0.5 font-mono text-[13px] font-semibold text-foreground">
                    {preview.nodes.length}
                  </dd>
                </div>
                <div className="rounded-lg border border-border/80 bg-card/50 px-2.5 py-2">
                  <dt className="text-[10px] text-muted-foreground">{t("preview.recordCount")}</dt>
                  <dd className="mt-0.5 font-mono text-[13px] font-semibold text-foreground">
                    {preview.recordCount}
                  </dd>
                </div>
                <div className="rounded-lg border border-border/80 bg-card/50 px-2.5 py-2">
                  <dt className="text-[10px] text-muted-foreground">{t("preview.batches")}</dt>
                  <dd className="mt-0.5 font-mono text-[13px] font-semibold text-foreground">
                    {preview.batches.applied}/{preview.batches.total}
                  </dd>
                </div>
              </dl>

              {preview.nodes.length > 0 ? (
                <section aria-label={t("preview.scopeAria")} className="space-y-1">
                  <h3 className="text-[10.5px] font-medium text-foreground">{t("preview.scopeTitle")}</h3>
                  <ul className="space-y-1 rounded-lg border border-border/80 bg-card/50 p-2.5">
                    {preview.nodes.map((node) => (
                      <li key={node.id} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                        <span className="font-medium text-foreground" title={node.id}>{node.name || node.id}</span>
                        <span className="font-mono text-[10px] text-muted-foreground">{node.configId}</span>
                        <span className="w-full text-[10px] text-muted-foreground">
                          {formatList(node.fields)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </section>
              ) : null}

              {preview.skipped.length > 0 ? (
                <section aria-label={t("preview.skippedAria")} className="space-y-1">
                  <h3 className="text-[10.5px] font-medium text-foreground">{t("preview.skippedTitle")}</h3>
                  <ul className="space-y-1.5 rounded-lg border border-border/80 bg-card/50 p-2.5">
                    {preview.skipped.map((item, index) => (
                      <li key={`${item.node}-${index}`}>
                        <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                          <span className="font-medium text-foreground">{item.node}</span>
                          <span className="font-mono text-[10px] text-muted-foreground">
                            {item.fields.join(", ")}
                          </span>
                        </div>
                        <p className="mt-0.5 text-[10px] leading-relaxed text-muted-foreground">
                          {item.reason}
                        </p>
                      </li>
                    ))}
                  </ul>
                </section>
              ) : null}

              {preview.readonlyNodeCount > 0 ? (
                <p className="text-[10px] leading-relaxed text-muted-foreground">
                  {t("preview.readonlyNotice", { count: preview.readonlyNodeCount })}
                </p>
              ) : null}

              {preview.warnings.length > 0 ? (
                <ul className="list-disc space-y-1 rounded-lg border border-warning/40 bg-warning/10 px-5 py-2 text-warning">
                  {preview.warnings.map((warning, index) => (
                    <li key={index}>{warning}</li>
                  ))}
                </ul>
              ) : null}

              {preview.device ? (
                <p className="text-[10px] text-muted-foreground">
                  {t("preview.device", {
                    sdk: preview.device.sdkName || "—",
                    protocol: preview.device.protocolVer ?? "—",
                    merge: preview.device.support_node_merge
                      ? t("preview.mergeSupported")
                      : t("preview.mergeUnsupported"),
                  })}
                </p>
              ) : null}

              <div className="flex items-start gap-2 rounded-lg border border-border/70 bg-background/60 px-3 py-2 text-[10.5px] leading-relaxed text-muted-foreground">
                <InfoIcon className="mt-0.5 size-3 shrink-0" />
                <span>{t("preview.ramNote")}</span>
              </div>
            </>
          ) : null}
        </div>

        <DialogFooter className="shrink-0 items-center justify-end border-t border-border px-5 py-3">
          <Button type="button" size="sm" disabled={running} onClick={closePreviewNotice}>
            {running ? t("preview.closeRunning") : t("preview.close")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

import { useMemo } from "react"

import { HardwareConnectionControl } from "@/components/hardware-connection"
import { TooltipHint } from "@/components/ui/tooltip"
import { useI18n } from "@/i18n"
import { APP_COMMIT, APP_VERSION } from "@/lib/app-info"
import { diffDocuments, totalChangeRows } from "@/lib/diff"
import { modeLabel } from "@/lib/types"
import { selectIsDirty, useStudioStore } from "@/store/studio"

function baseName(path: string) {
  return path.split(/[\\/]/).pop() ?? path
}

function VersionLabel() {
  const { t } = useI18n()
  return (
    <TooltipHint content={t("status.versionCommit", { commit: APP_COMMIT })}>
      <span className="shrink-0 border-l border-border pl-2 tabular-nums">v{APP_VERSION}</span>
    </TooltipHint>
  )
}

export function StatusBar() {
  const { t } = useI18n()
  const doc = useStudioStore((state) => state.document)
  const baseline = useStudioStore((state) => state.baseline)
  const mode = useStudioStore((state) => state.ui.mode)
  const task = useStudioStore((state) => state.task)
  const error = useStudioStore((state) => state.error)
  const projectPath = useStudioStore((state) => state.projectPath)
  const sourcePath = useStudioStore((state) => state.sourcePath)
  const lastPreview = useStudioStore((state) => state.lastPreview)
  const isDirty = useStudioStore(selectIsDirty)

  const changeCount = useMemo(() => {
    if (!doc || !baseline) return 0
    return totalChangeRows(diffDocuments(baseline, doc))
  }, [doc, baseline])

  if (!doc) {
    return (
      <footer className="flex h-[27px] shrink-0 items-center border-t border-border bg-[#101212] px-3 text-[9px] text-muted-foreground">
        <div className="flex-1" />
        <HardwareConnectionControl />
        <VersionLabel />
      </footer>
    )
  }

  const firmwarePath = sourcePath
  const fileLabel = projectPath
    ? baseName(projectPath)
    : firmwarePath
      ? t("status.fileFirmware", { name: baseName(firmwarePath) })
      : t("status.unsavedFile")
  const fileTitle =
    projectPath ??
    (firmwarePath ? t("status.sourceFirmwareTitle", { path: firmwarePath }) : t("status.unsavedFile"))
  const taskText = task && task.key !== "status.ready" && task.key !== "preview.task.failed" ? t(task.key, task.params) : null

  return (
    <footer className="flex h-[27px] shrink-0 items-center gap-2 border-t border-border bg-[#101212] px-3 text-[9px] text-muted-foreground">
      <TooltipHint content={doc.device.model}>
        <span className="min-w-0 max-w-[150px] truncate">{doc.device.model}</span>
      </TooltipHint>
      <TooltipHint content={isDirty ? `${t("status.unsaved")} · ${fileTitle}` : fileTitle}>
        <span className="hidden min-w-0 max-w-[280px] items-center gap-1.5 border-l border-border pl-2 sm:flex">
          {isDirty && <span role="img" aria-label={t("status.unsaved")} className="size-1.5 shrink-0 rounded-full bg-primary" />}
          <span className="truncate">{fileLabel}</span>
        </span>
      </TooltipHint>
      <span className="hidden shrink-0 border-l border-border pl-2 md:inline">{modeLabel(mode)}</span>
      <span className="shrink-0 border-l border-border pl-2 tabular-nums">
        {t("status.modifiedCount", { count: changeCount })}
      </span>
      {lastPreview ? (
        <TooltipHint
          content={
            lastPreview.error
              ? t("status.previewTitle", {
                  mode: modeLabel(lastPreview.mode),
                  side: lastPreview.side === "A" ? t("status.sideA") : t("status.sideB"),
                  error: lastPreview.error,
                })
              : t("status.previewTitleBatches", {
                  mode: modeLabel(lastPreview.mode),
                  side: lastPreview.side === "A" ? t("status.sideA") : t("status.sideB"),
                  applied: lastPreview.batches.applied,
                  total: lastPreview.batches.total,
                  stale: lastPreview.stale ? t("status.previewStaleTitleSuffix") : "",
                })
          }
        >
          <span
            className={`hidden shrink-0 border-l border-border pl-2 md:inline ${
              lastPreview.stale
                ? "text-warning"
                : lastPreview.status === "failed"
                  ? "text-destructive"
                  : lastPreview.status === "partial"
                    ? "text-warning"
                    : "text-success"
            }`}
          >
            {t("status.previewPrefix")}
            {lastPreview.status === "applied"
              ? t("status.previewApplied")
              : lastPreview.status === "partial"
                ? t("status.previewPartial")
                : lastPreview.status === "noop"
                  ? t("status.previewNoop")
                  : t("status.previewFailed")}
            {lastPreview.stale ? t("status.previewStaleSuffix") : ""}
          </span>
        </TooltipHint>
      ) : null}
      {projectPath && !isDirty ? <span className="shrink-0 border-l border-border pl-2">{t("status.saved")}</span> : null}
      {error ? (
        <TooltipHint content={error}>
          <span
            className="min-w-0 flex-1 truncate border-l border-border pl-2 text-destructive"
            role="alert"
          >
            {t("status.error", { error })}
          </span>
        </TooltipHint>
      ) : (
        <span className="min-w-0 flex-1" />
      )}
      {taskText ? (
        <TooltipHint content={taskText}>
          <span className="min-w-0 max-w-[180px] truncate text-right">
            {taskText}
          </span>
        </TooltipHint>
      ) : null}
      <HardwareConnectionControl />
      <VersionLabel />
    </footer>
  )
}

import { useEffect, useMemo, useRef, useState } from "react"
import { CheckCircle2Icon, LoaderCircleIcon, ShieldAlertIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { TooltipHint } from "@/components/ui/tooltip"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { ConnectionStepsStepper } from "@/components/connection-steps-stepper"
import { HardwareErrorDialog } from "@/components/hardware-error-dialog"
import { MaintenanceDeviceCheck } from "@/components/maintenance-device-check"
import { SpeakerConnectionIllustration } from "@/components/speaker-connection-illustration"
import { useI18n } from "@/i18n"
import { isTauriRuntime } from "@/lib/backend/tauri"
import { diffDocuments, totalChangeRows } from "@/lib/diff"
import { useHardwareActions } from "@/hooks/use-hardware-actions"
import { useStudioTasks } from "@/hooks/use-studio-tasks"
import { useStudioStore } from "@/store/studio"

type TFunction = ReturnType<typeof useI18n>["t"]

function isRunning(stage: string | undefined) {
  return stage === "preparing" || stage === "elevating" || stage === "running" || stage === "finishing"
}

function stageLabel(t: TFunction, stage: string | undefined) {
  switch (stage) {
    case "preparing":
      return t("hw.stage.preparing")
    case "elevating":
      return t("hw.stage.elevating")
    case "running":
      return t("hw.stage.running")
    case "finishing":
      return t("hw.stage.finishing")
    case "done":
      return t("hw.stage.done")
    case "error":
      return t("hw.stage.error")
    default:
      return t("hw.stage.pending")
  }
}

export function HardwareDialog() {
  const { t } = useI18n()
  const mode = useStudioStore((state) => state.ui.hardwareDialog)
  const soundFlashBuild = useStudioStore((state) => state.soundFlashBuild)
  const task = useStudioStore((state) => state.hardwareTask)
  const closeHardwareDialog = useStudioStore((state) => state.closeHardwareDialog)
  const setHardwareTask = useStudioStore((state) => state.setHardwareTask)
  const setSoundFlashBuild = useStudioStore((state) => state.setSoundFlashBuild)
  const actions = useHardwareActions()
  const submitting = useStudioTasks((state) => Boolean(mode === "extract" ? state.extract : state.confirmFlash))
  const logRef = useRef<HTMLDivElement>(null)
  const bodyRef = useRef<HTMLDivElement>(null)
  const [errorDismissed, setErrorDismissed] = useState(false)

  const isExtract = mode === "extract"
  const kind = isExtract ? "extract" : "flash"
  const taskKind = task?.kind ?? null
  const activeTask = task && taskKind === kind ? task : null
  const showFlashProgress = mode === "flash" && activeTask !== null
  const running = isRunning(activeTask?.stage) || submitting
  const desktop = isTauriRuntime()

  const summary = useMemo(() => {
    const build = soundFlashBuild
    if (!build) return null
    const base = build.baselineDocument
    if (!base) return { changes: build.changedStreamBytes, nodes: 0 }
    const diffs = diffDocuments(base, build.document)
    return { changes: totalChangeRows(diffs), nodes: new Set(diffs.map((d) => d.nodeId)).size }
  }, [soundFlashBuild])

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [activeTask?.lines.length])

  useEffect(() => {
    if (showFlashProgress && bodyRef.current) bodyRef.current.scrollTop = 0
  }, [showFlashProgress])

  const close = () => {
    if (running) return
    setErrorDismissed(false)
    setHardwareTask(null)
    closeHardwareDialog()
    if (!isExtract) setSoundFlashBuild(null)
  }

  const isOpen = mode !== null
  if (!isOpen) return null

  const finished = activeTask?.stage === "done"
  const failed = activeTask?.stage === "error"
  const canStartExtract = desktop && !running && !finished && !failed
  const canConfirmFlash = desktop && !running && !finished && !failed && Boolean(soundFlashBuild)
  const primaryDisabled = running || (isExtract ? !canStartExtract : !canConfirmFlash)
  const primaryLabel = isExtract
    ? running
      ? t("hw.stage.runningEllipsis", { stage: stageLabel(t, activeTask?.stage) })
      : finished || failed
        ? t("hw.dialog.close")
        : t("hw.dialog.startExtract")
    : running
      ? t("hw.stage.runningEllipsis", { stage: stageLabel(t, activeTask?.stage) })
      : finished || failed
        ? t("hw.dialog.close")
        : t("hw.dialog.confirmFlash")

  const onPrimary = () => {
    if (running) return
    if (finished || failed) {
      close()
      return
    }
    if (isExtract) void actions.startExtract()
    else void actions.confirmFlash()
  }

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(open) => {
        if (!open) close()
      }}
    >
      <DialogContent className="flex max-h-[92vh] flex-col gap-0 overflow-hidden p-0 sm:max-w-[560px]">
        <DialogHeader className="shrink-0 px-5 pb-2 pt-4 pr-12">
          <DialogTitle>
            {isExtract
              ? t("hw.dialog.title.extract")
              : soundFlashBuild?.kind === "snapshot"
                ? t("hw.dialog.titleSnapshotTarget", { name: soundFlashBuild.label })
                : t("hw.dialog.titleWorkspaceTarget")}
          </DialogTitle>
        </DialogHeader>
        <div ref={bodyRef} className="flex min-h-0 flex-1 flex-col items-center gap-2.5 overflow-y-auto px-5 pb-3">
          <SpeakerConnectionIllustration />
          {isExtract ? (
            <ConnectionStepsStepper />
          ) : (
            <p className="max-w-[460px] text-center text-xs leading-relaxed text-muted-foreground">
              {t("hw.dialog.flashConnection")}
            </p>
          )}
          <MaintenanceDeviceCheck key={mode} checkOnOpen={isExtract} forFlash={!isExtract} disabled={running} />

          {!isExtract ? (
            <div className="w-full rounded-lg border border-border/80 bg-card/60 px-3 py-2.5 text-left text-[11px]">
              {soundFlashBuild ? (
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-foreground">{t("hw.dialog.soundTargetVerified")}</span>
                    <span className="inline-flex shrink-0 items-center gap-1 text-success">
                      <CheckCircle2Icon className="size-3" />
                      {t("hw.dialog.pass")}
                    </span>
                  </div>
                  {summary ? (
                    <p className="text-muted-foreground">
                      {t("hw.dialog.changesSummary", { changes: summary.changes, nodes: summary.nodes })}
                    </p>
                  ) : null}
                  <p className="text-muted-foreground">
                    {t("hw.dialog.targetHashShort", { sha: `${soundFlashBuild.targetSha256.slice(0, 16)}…` })}
                  </p>
                  <div className="mt-2 space-y-1 rounded-md border border-warning/40 bg-warning/10 px-2.5 py-2 text-[10.5px] leading-relaxed">
                    <p className="font-semibold text-warning">{t("hw.flashScope.title")}</p>
                    <p className="font-mono text-foreground/95">
                      {t("hw.flashScope.changed", {
                        count: soundFlashBuild.offsets.length,
                        offsets: soundFlashBuild.offsets.map((off) => `0x${off.toString(16).toUpperCase()}`).join("、 "),
                      })}
                    </p>
                    <p className="text-foreground/85">{t("hw.flashScope.unsupported")}</p>
                  </div>
                </div>
              ) : (
                <p className="text-muted-foreground">{t("hw.dialog.noFlashBuild")}</p>
              )}
            </div>
          ) : null}

          {activeTask ? (
            <div className={`w-full shrink-0 rounded-lg border border-border/80 bg-card/50 px-3 py-2.5 text-left text-[11px] ${showFlashProgress ? "order-first" : ""}`}>
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 font-medium text-foreground">
                  {running ? (
                    <LoaderCircleIcon className="size-3.5 animate-spin text-primary" />
                  ) : finished ? (
                    <CheckCircle2Icon className="size-3.5 text-success" />
                  ) : failed ? (
                    <ShieldAlertIcon className="size-3.5 text-destructive" />
                  ) : null}
                  {stageLabel(t, activeTask.stage)}
                </span>
                {activeTask.jobPath ? (
                  <TooltipHint content={activeTask.jobPath}>
                    <span className="max-w-[260px] truncate font-mono text-[9.5px] text-muted-foreground">
                      {activeTask.jobPath}
                    </span>
                  </TooltipHint>
                ) : null}
              </div>
              {activeTask.message ? (
                <p className="mt-1.5 break-all text-muted-foreground">{activeTask.message}</p>
              ) : null}
              {activeTask.error ? (
                <Button type="button" variant="outline" size="xs" className="mt-1.5" onClick={() => setErrorDismissed(false)}>
                  {t("hw.dialog.errorDetails")}
                </Button>
              ) : null}
              {activeTask.warnings.length > 0 ? (
                <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-warning">
                  {activeTask.warnings.map((warning, index) => (
                    <li key={index} className="whitespace-pre-wrap wrap-anywhere">{warning}</li>
                  ))}
                </ul>
              ) : null}
              {running || activeTask.lines.length > 0 ? (
                <div
                  ref={logRef}
                  className="mt-2 max-h-36 select-text overflow-y-auto rounded border border-border/70 bg-background/70 p-2 font-mono text-[10px] leading-relaxed text-muted-foreground"
                  aria-label={t("hw.dialog.taskProgressAria")}
                  tabIndex={0}
                >
                  {activeTask.lines.length === 0 ? t("hw.dialog.waitingForOutput") : null}
                  {activeTask.lines.map((line, index) => (
                    <div key={index} className="break-all whitespace-pre-wrap">
                      {line}
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          ) : null}

          {isExtract ? (
            <p className="max-w-[460px] text-center text-[10px] leading-relaxed text-muted-foreground/80">
              {t("hw.dialog.toolbarDetectNotice")}
            </p>
          ) : null}
          <p className="text-center text-[10.5px] leading-relaxed text-muted-foreground">
            {t(isExtract ? "hw.dialog.uacNotice" : "hw.dialog.flashUacNotice")}
          </p>
        </div>
        <DialogFooter className="shrink-0 items-center justify-between border-t border-border px-5 py-3 sm:flex-row">
          {(!isExtract || activeTask) ? (
            <span className="text-[11px] text-muted-foreground">{stageLabel(t, activeTask?.stage)}</span>
          ) : null}
          <div className="ml-auto flex items-center gap-2">
            <DialogClose asChild>
              <Button type="button" variant="outline" size="sm" disabled={running}>
                {running ? t("hw.dialog.runningButton") : finished || failed ? t("hw.dialog.close") : t("ui.cancel")}
              </Button>
            </DialogClose>
            <TooltipHint
              content={
                !desktop
                  ? t("hw.dialog.primaryTitleDesktop")
                  : running
                    ? t("hw.dialog.primaryTitleRunning")
                    : isExtract
                      ? t("hw.dialog.primaryTitleExtract")
                      : !soundFlashBuild
                        ? t("hw.dialog.primaryTitleNoBuild")
                        : t("hw.dialog.primaryTitleFlash")
              }
              disabled={primaryDisabled}
            >
              <Button
                type="button"
                size="sm"
                disabled={primaryDisabled}
                loading={running}
                onClick={onPrimary}
              >
                {primaryLabel}
              </Button>
            </TooltipHint>
          </div>
        </DialogFooter>
        <HardwareErrorDialog
          title={t(isExtract ? "hw.error.extractFailed" : "hw.error.flashFailed")}
          error={errorDismissed ? null : activeTask?.error ?? null}
          onClose={() => setErrorDismissed(true)}
        />
      </DialogContent>
    </Dialog>
  )
}

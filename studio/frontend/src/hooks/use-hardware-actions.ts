import { enabledModules, projectModules } from "@/lib/module-access"
import { useMemo } from "react"
import { toast } from "sonner"

import { toastError } from "@/lib/toast-error"

import { t } from "@/i18n"
import { getBackend } from "@/lib/backend"
import { releaseDeviceFlow, tryAcquireDeviceFlow } from "@/lib/device-guard"
import {
  type ExtractFinishResponse,
  type HardwareJobDescriptor,
  type HardwareTask,
  type SoundFlashFinishResponse,
} from "@/lib/types"
import { validateDocument } from "@/lib/validate"
import { refreshSnapshots } from "@/hooks/use-snapshot-actions"
import { recentHistoryStore } from "@/lib/recent-history"
import { runStudioTask } from "@/hooks/use-studio-tasks"
import { selectIsDirty, useStudioStore } from "@/store/studio"

function sleep(ms: number) {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

function messageOf(error: unknown) {
  return error instanceof Error ? error.message : String(error)
}

function refreshAndRecordHardwareSnapshot(snapshotId?: string | null) {
  void refreshSnapshots()
    .then((items) => {
      const saved = snapshotId ? items.find((item) => item.id === snapshotId) : undefined
      if (saved) recentHistoryStore.recordSnapshot(saved, "create")
    })
    .catch(() => toastError(t("snap.actionFailed")))
}

function isRunning(task: HardwareTask | null) {
  return Boolean(task && ["preparing", "elevating", "running", "finishing"].includes(task.stage))
}

function classifyError(raw: string) {
  const text = raw.trim() || t("hw.error.generic")
  const lower = text.toLowerCase()
  // Match backend error text.
  if (lower.includes("access denied") || lower.includes("access is denied") || lower.includes("permission")) {
    return t("hw.error.permission", { text })
  }
  if (lower.includes("not shared") || lower.includes("usbipd") || lower.includes("3654:4655")) {
    return t("hw.error.deviceConnection", { text })
  }
  if (
    lower.includes("differs") ||
    lower.includes("mismatch") ||
    lower.includes("pss") ||
    lower.includes("does not match") ||
    lower.includes("do not match") ||
    lower.includes("changed")
  ) {
    return t("hw.error.verification", { text })
  }
  return text
}

function failTask(message: string, title = t("hw.error.generic")) {
  const store = useStudioStore.getState()
  const current = store.hardwareTask
  const task: HardwareTask = {
    kind: current?.kind ?? "extract",
    stage: "error",
    jobPath: current?.jobPath ?? null,
    lines: current?.lines ?? [],
    message: "",
    error: message,
    warnings: current?.warnings ?? [],
  }
  store.setHardwareTask(task)
  store.setError(message)
  store.setTask({ key: "status.ready" })
  toastError(title, { description: message, duration: 9000 })
}

async function finishProgress(jobPath: string, onLines: (lines: string[]) => void) {
  const backend = getBackend()
  let stopped = false
  const loop = (async () => {
    while (!stopped) {
      const response = await backend.readJobProgress(jobPath)
      if (response.ok && response.data) onLines(response.data.lines)
      await sleep(400)
    }
  })()
  const run = await backend.runHardwareJob(jobPath)
  stopped = true
  await loop
  const final = await backend.readJobProgress(jobPath)
  if (final.ok && final.data) onLines(final.data.lines)
  if (!run.ok) {
    if (run.code === "elevation_cancelled") {
      throw new Error(t("hw.error.uacCancelled"))
    }
    throw new Error(run.error ?? t("hw.error.launchElevated"))
  }
}

async function runDeviceJob(kind: "extract" | "flash", jobPath: string) {
  const store = useStudioStore.getState()
  store.patchHardwareTask({
    stage: "elevating",
    jobPath,
    lines: [],
    message: kind === "extract" ? t("hw.task.requestingExtract") : t("hw.task.requestingFlash"),
  })
  await finishProgress(jobPath, (lines) => {
    useStudioStore.getState().patchHardwareTask(lines.length > 0 ? { stage: "running", lines } : { lines })
  })
}

export function useHardwareActions() {
  return useMemo(() => {
    const startExtract = async () => {
      const store = useStudioStore.getState()
      if (isRunning(store.hardwareTask)) return
      const busy = tryAcquireDeviceFlow("extract", {
        previewRunning: store.previewRunning,
        hardwareTask: store.hardwareTask,
        connectionPhase: store.connection.phase,
      })
      if (busy) {
        toastError(t("hw.error.deviceBusy"), {
          description: t("hw.error.deviceBusyDesc"),
          duration: 8000,
        })
        return
      }
      try {
        const backend = getBackend()
        if (backend.runtime !== "tauri") {
          toastError(t("hw.error.extractDesktop"), {
            description: t("hw.error.desktopDescBrowser"),
            duration: 8000,
          })
          return
        }
        const picked = await backend.pickDirectory({ title: t("hw.dialog.extractDirTitle") })
        if (picked.cancelled) return
        if ("error" in picked) {
          toastError(t("hw.error.chooseSaveLocation"), { description: picked.error, duration: 8000 })
          return
        }
        useStudioStore.getState().setHardwareTask({
          kind: "extract",
          stage: "preparing",
          jobPath: null,
          lines: [],
          message: t("hw.task.checkingPrepareExtract"),
          error: null,
          warnings: [],
        })
        useStudioStore.getState().setTask({ key: "hw.task.preparingExtract" })
        const prepared = await backend.request<HardwareJobDescriptor>("extract_prepare", {
          outputDir: picked.path,
        })
        if (!prepared.ok || !prepared.data) {
          failTask(classifyError(prepared.error ?? t("hw.error.prepareExtractUnavailable")))
          return
        }
        try {
          await runDeviceJob("extract", prepared.data.jobPath)
          useStudioStore.getState().patchHardwareTask({
            stage: "finishing",
            message: t("hw.task.verifyingBackups"),
          })
          useStudioStore.getState().setTask({ key: "hw.task.verifyingExtract" })
          const finished = await backend.request<ExtractFinishResponse>("extract_finish", {
            jobPath: prepared.data.jobPath,
          })
          if (!finished.ok || !finished.data) {
            throw new Error(finished.error ?? t("hw.error.extractVerifyFailed"))
          }
          const data = finished.data
          const validation = data.document ? validateDocument(data.document) : null
          const importError = data.importError ?? (validation && !validation.ok
            ? t("hw.error.extractedInvalid", { error: validation.error })
            : null)
          const current = useStudioStore.getState()
          const keepUnsaved = selectIsDirty(current)
          const completedExtraction = {
            kind: "extract",
            stage: "done",
            jobPath: prepared.data.jobPath,
            lines: current.hardwareTask?.lines ?? [],
            message: t("hw.extractDoneMessage", { path: data.baseline.path }),
            error: null,
            warnings: importError === null
              ? data.warnings
              : [...data.warnings, t("hw.extractImportWarning", { error: importError })],
          } as const satisfies HardwareTask
          if (data.snapshotSaved) refreshAndRecordHardwareSnapshot(data.snapshotId)
          if (validation?.ok && data.streamPath && !keepUnsaved) {
            current.loadDocument(validation.document, {
              baselineKind: "firmware",
              baseline: validation.document,
              sourcePath: data.streamPath,
              projectPath: null,
              completedExtraction,
            })
          } else {
            current.setHardwareTask(completedExtraction)
          }
          useStudioStore.getState().setTask({ key: "hw.task.extractDone" })
          toast.success(t("hw.toast.extracted"), {
            description: validation?.ok
              ? keepUnsaved
                ? t("hw.toast.extractedKeptProjectDesc", { path: data.baseline.path })
                : t("hw.toast.extractedDesc", { nodes: validation.document.topology.nodes.length })
              : t("hw.toast.extractedWithoutImportDesc", { path: data.baseline.path }),
          })
        } catch (error) {
          failTask(classifyError(messageOf(error)), t("hw.error.extractFailed"))
        }
      } finally {
        releaseDeviceFlow("extract")
      }
    }

    const prepareFlash = async () => {
      const store = useStudioStore.getState()
      const busy = tryAcquireDeviceFlow("flash", {
        previewRunning: store.previewRunning,
        hardwareTask: store.hardwareTask,
        connectionPhase: store.connection.phase,
      })
      if (busy) {
        toastError(t("hw.error.deviceBusy"), {
          description: t("hw.error.deviceBusyDesc"),
          duration: 8000,
        })
        return
      }
      try {
        await runStudioTask("prepareFlash", runPrepareFlash)
      } finally {
        releaseDeviceFlow("flash")
      }
    }

    const runPrepareFlash = async () => {
      const store = useStudioStore.getState()
      if (!store.document) return
      const backend = getBackend()
      if (backend.runtime !== "tauri") {
        toastError(t("hw.error.flashDesktop"), {
          description: t("hw.error.desktopDescBrowser"),
          duration: 8000,
        })
        return
      }

      if (store.isDemo) return
      const history = store.viewingSnapshot
      if (history && !history.meta.valid) {
        toastError(t("snap.actionFailed"), { description: t("snap.invalidBadge") })
        return
      }
      const doc = history?.document ?? store.document
      const validation = validateDocument(doc)
      if (!validation.ok) {
        toastError(t("hw.error.cannotBuildFlash"), { description: validation.error, duration: 8000 })
        return
      }
      store.setFlashSelection({
        snapshotId: history?.meta.id ?? null,
        label: history ? history.meta.note.trim() || new Date(history.meta.createdAt).toLocaleString() : doc.name,
        document: doc,
      })
      store.setHardwareTask(null)
      store.setTask({ key: "hw.task.flashVerified" })
      store.openHardwareDialog("flash")
    }

    const confirmFlash = async () => {
      const store = useStudioStore.getState()
      if (store.ui.hardwareDialog !== "flash") return
      const busy = tryAcquireDeviceFlow("flash", {
        previewRunning: store.previewRunning,
        hardwareTask: store.hardwareTask,
        connectionPhase: store.connection.phase,
      })
      if (busy) {
        toastError(t("hw.error.deviceBusy"), {
          description: t("hw.error.deviceBusyDesc"),
          duration: 8000,
        })
        return
      }
      try {
        await runConfirmFlash()
      } finally {
        releaseDeviceFlow("flash")
      }
    }

    const runConfirmFlash = async () => {
      const store = useStudioStore.getState()
      const selection = store.flashSelection
      if (!selection || store.isDemo) {
        failTask(t("hw.error.missingFlashBuild"), t("hw.error.cannotFlash"))
        return
      }
      if ((store.viewingSnapshot?.meta.id ?? null) !== selection.snapshotId ||
          (store.viewingSnapshot?.document ?? store.document) !== selection.document) {
        failTask(t("hw.error.configChanged"), t("hw.error.cannotFlash"))
        return
      }
      const backend = getBackend()
      if (backend.runtime !== "tauri") {
        failTask(t("hw.error.flashDesktopSentence"), t("hw.error.cannotFlash"))
        return
      }
      store.setHardwareTask({
        kind: "flash",
        stage: "preparing",
        jobPath: null,
        lines: [],
        message: t("hw.task.checkingPrepareFlash"),
        error: null,
        warnings: [],
      })
      useStudioStore.getState().setTask({ key: "hw.task.preparingFlash" })
      const prepared = await backend.request<HardwareJobDescriptor>("sound_flash_prepare", {
        document: enabledModules(projectModules(selection.document), store.unverifiedModules),
      })
      if (!prepared.ok || !prepared.data) {
        failTask(classifyError(prepared.error ?? t("hw.error.prepareFlash")), t("hw.error.cannotFlash"))
        return
      }
      try {
        await runDeviceJob("flash", prepared.data.jobPath)
        useStudioStore.getState().patchHardwareTask({
          stage: "finishing",
          message: t("hw.task.verifyingFlash"),
        })
        useStudioStore.getState().setTask({ key: "hw.task.verifyingFlash" })
        const finished = await backend.request<SoundFlashFinishResponse>("sound_flash_finish", {
          jobPath: prepared.data.jobPath,
        })
        if (!finished.ok || !finished.data) {
          throw new Error(finished.error ?? t("hw.error.flashVerifyFailed"))
        }
        const data = finished.data
        const lines = useStudioStore.getState().hardwareTask?.lines ?? []
        const changed = data.status === "written"
        const restored = data.normalModeRestored === true
        const outcome = changed
          ? t("hw.dialog.soundDoneMsg", { count: data.sectorCount })
          : t("hw.dialog.tuningAlreadyMatches")
        useStudioStore.getState().setHardwareTask({
          kind: "flash",
          stage: "done",
          jobPath: prepared.data.jobPath,
          lines,
          message: outcome,
          error: null,
          warnings: restored ? data.warnings : [t("hw.dialog.bootUnknown"), ...data.warnings],
        })
        const key = !restored ? "hw.dialog.bootUnknown" : changed ? "hw.task.flashDone" : "hw.dialog.tuningAlreadyMatches"
        useStudioStore.getState().setTask({ key })
        if (!restored) toast.warning(t(key), { description: outcome, duration: Infinity })
        else if (changed) toast.success(t("hw.toast.flashDone"), { description: outcome })
        else toast.info(outcome)

        if (data.snapshotSaved) refreshAndRecordHardwareSnapshot(data.snapshotId)
      } catch (error) {
        failTask(classifyError(messageOf(error)), t("hw.error.flashFailed"))
      }
    }

    return {
      startExtract: () => runStudioTask("extract", startExtract),
      prepareFlash,
      confirmFlash: () => runStudioTask("confirmFlash", confirmFlash),
    }
  }, [])
}

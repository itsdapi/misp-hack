import { useMemo } from "react"
import { toast } from "sonner"

import { toastError } from "@/lib/toast-error"

import { t } from "@/i18n"
import { getBackend } from "@/lib/backend"
import { releaseDeviceFlow, tryAcquireDeviceFlow } from "@/lib/device-guard"
import type { SnapshotSummary } from "@/lib/snapshots"
import {
  SOUND_FLASH_SECTORS,
  type ExtractFinishResponse,
  type HardwareJobDescriptor,
  type HardwareTask,
  type SoundFlashFinishResponse,
} from "@/lib/types"
import { validateDocument } from "@/lib/validate"
import { ensureInitialSnapshotSeed, ensureWorkspaceBaseline2MiB } from "@/hooks/use-snapshot-actions"
import { runStudioTask } from "@/hooks/use-studio-tasks"
import { selectIsDirty, useStudioStore } from "@/store/studio"

function sleep(ms: number) {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

function messageOf(error: unknown) {
  return error instanceof Error ? error.message : String(error)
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

async function runExtractJob(kind: "extract" | "flash", jobPath: string) {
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
          await runExtractJob("extract", prepared.data.jobPath)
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
          if (validation?.ok && data.streamPath) {
            ensureInitialSnapshotSeed(data.baseline.path, validation.document)
          }
          if (validation?.ok && data.streamPath && !keepUnsaved) {
            current.loadDocument(validation.document, {
              baselineKind: "firmware",
              baseline: validation.document,
              sourcePath: data.streamPath,
              baselinePath: data.baseline.path,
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
        if (store.viewingSnapshot) await runPrepareFlash()
        else await runStudioTask("prepareFlash", runPrepareFlash)
      } finally {
        releaseDeviceFlow("flash")
      }
    }

    interface SoundTargetBuildResponse {
      targetImagePath: string
      targetSha256: string
      baselinePath: string
      changedStreamBytes: number
      offsets: number[]
      sectorSize: number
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

      // Viewing a historical snapshot -> top-right Flash targets THAT snapshot.
      if (store.viewingSnapshot) {
        const v = store.viewingSnapshot
        if (!v.meta.valid) {
          toastError(t("snap.actionFailed"), { description: t("snap.invalidBadge") })
          return
        }
        const name = v.meta.note.trim() || new Date(v.meta.createdAt).toLocaleString()
        useStudioStore.getState().setSoundFlashBuild({
          kind: "snapshot",
          snapshotId: v.meta.id,
          label: name,
          targetImagePath: v.targetImagePath,
          targetSha256: v.meta.targetSha256,
          baselineImagePath: v.baselinePath,
          document: v.document,
          baselineDocument: v.baselineDocument,
          changedStreamBytes: 0,
          offsets: [...SOUND_FLASH_SECTORS],
          sectorSize: 4096,
        })
        useStudioStore.getState().setHardwareTask(null)
        useStudioStore.getState().openHardwareDialog("flash")
        return
      }

      // Viewing current workspace -> build full target offline from current Document.
      if (store.isDemo) {
        toastError(t("hw.error.demoCannotFlash"), {
          description: t("hw.error.demoCannotFlashDesc"),
          duration: 9000,
        })
        return
      }
      const doc = store.document
      const baselinePath = await ensureWorkspaceBaseline2MiB()
      if (!baselinePath) {
        toastError(t("hw.error.missingBaseline"), {
          description: t("hw.error.missingBaselineDesc"),
          duration: 8000,
        })
        return
      }
      const validation = validateDocument(doc)
      if (!validation.ok) {
        toastError(t("hw.error.cannotBuildFlash"), { description: validation.error, duration: 8000 })
        return
      }
      useStudioStore.getState().setTask({ key: "hw.task.buildingFlash" })
      const response = await backend.request<SoundTargetBuildResponse>("build_sound_target", {
        baselinePath,
        document: validation.document,
      })
      if (!response.ok || !response.data) {
        useStudioStore.getState().setTask({ key: "status.ready" })
        toastError(t("hw.error.cannotBuildFlash"), {
          description: response.error ?? t("project.error.unknownCore"),
          duration: 9000,
        })
        return
      }
      if (useStudioStore.getState().document !== doc) {
        toastError(t("hw.dialog.buildStale"), { duration: 8000 })
        useStudioStore.getState().setTask({ key: "status.ready" })
        return
      }
      const data = response.data
      useStudioStore.getState().setSoundFlashBuild({
        kind: "workspace",
        snapshotId: null,
        label: doc.name,
        targetImagePath: data.targetImagePath,
        targetSha256: data.targetSha256,
        baselineImagePath: data.baselinePath,
        document: doc,
        baselineDocument: useStudioStore.getState().baseline,
        changedStreamBytes: data.changedStreamBytes,
        offsets: data.offsets,
        sectorSize: data.sectorSize,
      })
      useStudioStore.getState().setHardwareTask(null)
      useStudioStore.getState().setTask({ key: "hw.task.flashVerified" })
      useStudioStore.getState().openHardwareDialog("flash")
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
      const build = store.soundFlashBuild
      if (!build) {
        failTask(t("hw.error.missingFlashBuild"), t("hw.error.cannotFlash"))
        return
      }
      if (build.kind === "workspace" && (store.viewingSnapshot !== null || store.document !== build.document)) {
        failTask(t("hw.error.configChanged"), t("hw.error.rebuildRequired"))
        return
      }
      if (build.kind === "snapshot" && store.viewingSnapshot?.meta.id !== build.snapshotId) {
        failTask(t("hw.dialog.viewTargetChanged"), t("hw.error.rebuildRequired"))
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
      // Confirmation-time single target hash check happens inside sound_flash_prepare.
      const prepared = await backend.request<HardwareJobDescriptor>("sound_flash_prepare", {
        targetImagePath: build.targetImagePath,
        targetSha256: build.targetSha256,
        baselineImagePath: build.baselineImagePath,
        document: build.document,
      })
      if (!prepared.ok || !prepared.data) {
        failTask(classifyError(prepared.error ?? t("hw.error.prepareFlash")), t("hw.error.cannotFlash"))
        return
      }
      try {
        await runExtractJob("flash", prepared.data.jobPath)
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
        useStudioStore.getState().setHardwareTask({
          kind: "flash",
          stage: "done",
          jobPath: prepared.data.jobPath,
          lines,
          message: t("hw.dialog.soundDoneMsg", { count: data.sectorCount }),
          error: null,
          warnings: data.warnings ?? [],
        })
        useStudioStore.getState().setTask({ key: "hw.task.flashDone" })
        // Refresh snapshot list (backend auto-saved a snapshot on verified flash).
        const list = await backend.request<SnapshotSummary[]>("list_snapshots", {})
        if (list.ok && Array.isArray(list.data)) {
          useStudioStore.getState().setSnapshots(list.data)
        }
        // Flashing current workspace succeeded and saved its snapshot -> workspace is clean.
        if (build.kind === "workspace" && useStudioStore.getState().document === build.document) {
          useStudioStore.getState().markSaved(build.document)
        }
        toast.success(t("hw.toast.flashDone"), {
          description: t("hw.dialog.soundToastDesc", { count: data.sectorCount }),
        })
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

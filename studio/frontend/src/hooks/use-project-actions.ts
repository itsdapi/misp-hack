import { enabledModules, projectModules } from "@/lib/module-access"
import { useMemo } from "react"
import { toast } from "sonner"

import { toastError } from "@/lib/toast-error"

import { t } from "@/i18n"
import factoryTuning from "@/lib/demo-stock.json"
import { FIRMWARE_FILTER, JSON_FILTER, getBackend } from "@/lib/backend"
import { releaseDeviceFlow, tryAcquireDeviceFlow } from "@/lib/device-guard"
import { sanitizeFilename } from "@/lib/format"
import { openJsonPicker as triggerJsonPicker } from "@/lib/json-picker"
import { isTauriRuntime } from "@/lib/backend/tauri"
import type { PreviewResponse, StudioDocument, UnsavedIntent } from "@/lib/types"
import { parseDocumentText, validateDocument } from "@/lib/validate"
import { recentHistoryStore } from "@/lib/recent-history"
import { runStudioTask, useStudioTasks } from "@/hooks/use-studio-tasks"
import { selectIsDirty, useStudioStore } from "@/store/studio"

let pendingProceed: (() => unknown) | null = null
let allowNativeClose = false

export function isNativeCloseAllowed() {
  return allowNativeClose
}

export function resetNativeCloseAllowed() {
  allowNativeClose = false
}

function triggerDownload(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement("a")
  anchor.href = url
  anchor.download = filename
  anchor.rel = "noopener"
  anchor.style.display = "none"
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1500)
}

async function closeNativeWindow() {
  try {
    const { getCurrentWindow } = await import("@tauri-apps/api/window")
    allowNativeClose = true
    await getCurrentWindow().close()
  } catch (error) {
    allowNativeClose = false
    const message = error instanceof Error ? error.message : String(error)
    useStudioStore.getState().setError(message)
    toastError(t("project.error.closeWindow"), { description: message, duration: 8000 })
  }
}

function reportError(title: string, description: string) {
  const store = useStudioStore.getState()
  store.setError(description)
  store.setTask({ key: "status.ready" })
  toastError(title, { description, duration: 9000 })
}

function extOf(path: string) {
  const name = path.split(/[\\/]/).pop() ?? path
  const dot = name.lastIndexOf(".")
  return dot >= 0 ? name.slice(dot + 1).toLowerCase() : ""
}

function baseName(path: string) {
  return path.split(/[\\/]/).pop() ?? path
}

export function useProjectActions() {
  return useMemo(() => {
    const runGuarded = (intent: UnsavedIntent, proceed: () => unknown) => {
      if (selectIsDirty(useStudioStore.getState())) {
        pendingProceed = proceed
        useStudioStore.getState().openUnsaved(intent)
        return
      }
      void proceed()
    }

    const loadDemoNow = () => {
      useStudioStore.getState().loadDemo()
      toast(t("project.loadDemoSuccess"))
    }

    const loadDemo = () => {
      runGuarded({ type: "load-demo" }, loadDemoNow)
    }

    const loadParsedText = (text: string, label: string, projectPath: string | null) => {
      const result = parseDocumentText(text)
      if (!result.ok) {
        reportError(t("project.error.openConfig"), result.error)
        return false
      }
      useStudioStore.getState().loadDocument(result.document, {
        baselineKind: "snapshot",
        baseline: result.document,
        projectPath,
        sourcePath: null,
      })
      toast.success(t("project.openedNamed", { name: result.document.name || label }), {
        description: t("project.openedSnapshotDesc"),
      })
      return true
    }

    const loadFactoryTuning = () => {
      runGuarded({ type: "open-project", label: factoryTuning.name }, () =>
        loadParsedText(JSON.stringify(factoryTuning), factoryTuning.name, null)
      )
    }

    const openJsonFile = async (file: File) => {
      runGuarded({ type: "open-project", label: file.name }, () => runStudioTask("openProject", async () => {
        useStudioStore.getState().setTask({ key: "project.task.readingFile", params: { name: file.name } })
        useStudioStore.getState().clearError()
        try {
          const text = await file.text()
          loadParsedText(text, file.name, null)
        } catch (error) {
          reportError(t("project.error.readFile"), error instanceof Error ? error.message : String(error))
        }
      }))
    }

    const readProject = async (path: string): Promise<boolean> => {
      const store = useStudioStore.getState()
      store.setTask({ key: "project.task.readingFile", params: { name: baseName(path) } })
      store.clearError()
      const response = await getBackend().request<unknown>("read_project", { path })
      if (!response.ok) {
        reportError(t("project.error.readProject"), response.error ?? t("project.error.unknownCore"))
        return false
      }
      const validation = validateDocument(response.data)
      if (!validation.ok) {
        reportError(t("project.error.invalidDocumentStructure"), validation.error)
        return false
      }
      useStudioStore.getState().loadDocument(validation.document, {
        baselineKind: "snapshot",
        baseline: validation.document,
        projectPath: path,
        sourcePath: null,
      })
      recentHistoryStore.recordJson({ path, action: "open" })
      toast.success(t("project.openedNamed", { name: validation.document.name || baseName(path) }), {
        description: t("project.openedCurrentFileDesc", { path }),
      })
      return true
    }

    const openProjectPath = async (path: string) =>
      (await runStudioTask("openProject", () => readProject(path))) ?? false

    const openProjectPathGuarded = (path: string) => {
      runGuarded({ type: "open-project", label: baseName(path) }, () => openProjectPath(path))
    }

    const openProjectDialog = async () => {
      const backend = getBackend()
      const picked = await backend.pickOpen({
        title: t("project.dialog.openTitle"),
        filters: [JSON_FILTER],
      })
      if (picked.cancelled) return
      if ("error" in picked) {
        reportError(t("project.error.chooseProject"), picked.error)
        return
      }
      await openProjectPath(picked.path)
    }

    const openJsonPicker = () => {
      runGuarded({ type: "open-project" }, () => {
        if (isTauriRuntime()) return openProjectDialog()
        else triggerJsonPicker()
      })
    }

    const unsupportedFileToast = () => {
      toastError(t("project.error.unsupportedFile"), {
        description: t("project.unsupportedFileDesc"),
      })
    }

    const openDroppedFiles = (files: File[]) => {
      const st = useStudioStore.getState()
      if (st.ui.hardwareDialog || st.previewRunning || st.unsavedIntent) return
      const file = files[0]
      if (!file) return
      const ext = extOf(file.name)
      if (ext === "json") {
        void openJsonFile(file)
        return
      }
      if (ext === "bin" || ext === "img" || ext === "fw") {
        toastError(t("project.error.importFirmwareDesktop"), {
          description: t("project.importFirmwareBrowserDescDrop"),
          duration: 8000,
        })
        return
      }
      unsupportedFileToast()
    }

    const readFirmware = async (path: string) => {
      const store = useStudioStore.getState()
      store.setTask({ key: "project.task.parsing", params: { name: baseName(path) } })
      store.clearError()
      const response = await getBackend().request<{
        document: unknown
        source: { path: string; kind: "image" | "stream"; size: number; sha256: string }
        streamPath: string
      }>("load_firmware", { path })
      if (!response.ok) {
        reportError(t("project.error.parseFirmware"), response.error ?? t("project.error.unknownCore"))
        return false
      }
      const payload = response.data
      if (!payload || typeof payload !== "object" || !payload.document) {
        reportError(t("project.error.parseFirmware"), t("project.error.parseFirmwareUnrecognized"))
        return false
      }
      const validation = validateDocument(payload.document)
      if (!validation.ok) {
        reportError(t("project.error.parsedStructure"), validation.error)
        return false
      }
      const doc = validation.document
      useStudioStore.getState().loadDocument(doc, {
        baselineKind: "firmware",
        baseline: doc,
        sourcePath: payload.streamPath ?? path,
        projectPath: null,
      })
      toast.success(t("project.firmwareParsed"), {
        description: t("project.firmwareParsedDesc", {
          model: doc.device.model,
          nodes: doc.topology.nodes.length,
          source:
            payload.source?.kind === "image"
              ? t("project.sourceImage")
              : t("project.sourceStream"),
        }),
      })
      return true
    }

    const importFirmwarePath = (path: string) => runStudioTask("importFirmware", () => readFirmware(path))

    const importFirmwarePathGuarded = (path: string) => {
      runGuarded({ type: "import-firmware" }, () => importFirmwarePath(path))
    }

    const importFirmware = async () => {
      if (!isTauriRuntime()) {
        toastError(t("project.error.importFirmwareDesktop"), {
          description: t("project.importFirmwareBrowserDesc"),
          duration: 8000,
        })
        return
      }
      runGuarded({ type: "import-firmware" }, async () => {
        const picked = await getBackend().pickOpen({
          title: t("project.dialog.importTitle"),
          filters: [FIRMWARE_FILTER],
        })
        if (picked.cancelled) return
        if ("error" in picked) {
          reportError(t("project.error.chooseFirmware"), picked.error)
          return
        }
        await importFirmwarePath(picked.path)
      })
    }

    const handleDroppedPaths = (paths: string[]) => {
      const st = useStudioStore.getState()
      if (st.ui.hardwareDialog || st.previewRunning || st.unsavedIntent) return
      const path = paths[0]
      if (!path) return
      const ext = extOf(path)
      if (ext === "json") openProjectPathGuarded(path)
      else if (ext === "bin" || ext === "img" || ext === "fw") importFirmwarePathGuarded(path)
      else unsupportedFileToast()
    }

    const validateForSave = (): StudioDocument | null => {
      const doc = useStudioStore.getState().document
      if (!doc) return null
      const check = validateDocument(doc)
      if (!check.ok) {
        reportError(t("project.error.saveValidation"), check.error)
        return null
      }
      return check.document
    }

    const writeProject = async (path: string, doc: StudioDocument): Promise<boolean> => {
      const store = useStudioStore.getState()
      store.setTask({ key: "project.task.saving" })
      store.clearError()
      const response = await getBackend().request<{ path?: string }>("write_project", {
        path,
        document: projectModules(doc),
      })
      if (!response.ok) {
        reportError(t("project.error.save"), response.error ?? t("project.error.unknownCore"))
        return false
      }
      const savedPath = response.data?.path ?? path
      useStudioStore.getState().markSaved(doc, savedPath)
      recentHistoryStore.recordJson({ path: savedPath, action: "save" })
      toast.success(t("project.savedNamed", { name: baseName(savedPath) }), { description: savedPath })
      return true
    }

    const exportBrowserJson = (doc: StudioDocument): boolean => {
      const filename = `${sanitizeFilename(doc.name)}.json`
      const text = `${JSON.stringify(projectModules(doc), null, 2)}\n`
      triggerDownload(filename, new Blob([text], { type: "application/json;charset=utf-8" }))
      useStudioStore.getState().markSaved(doc, null)
      toast.success(t("project.exportedNamed", { name: filename }), {
        description: t("project.exportedDesc"),
      })
      return true
    }

    const pickSaveProject = async (): Promise<boolean> => {
      const doc = validateForSave()
      if (!doc) return false
      const backend = getBackend()
      if (backend.runtime === "browser") return exportBrowserJson(doc)
      const state = useStudioStore.getState()
      const picked = await backend.pickSave({
        title: t("project.dialog.saveAsTitle"),
        defaultPath: state.projectPath ?? `${sanitizeFilename(doc.name)}.json`,
        filters: [JSON_FILTER],
      })
      if (picked.cancelled) return false
      if ("error" in picked) {
        reportError(t("project.error.chooseSaveLocation"), picked.error)
        return false
      }
      const path = /\.json$/i.test(picked.path) ? picked.path : `${picked.path}.json`
      return writeProject(path, doc)
    }

    const saveCurrentProject = async (): Promise<boolean> => {
      const state = useStudioStore.getState()
      const doc = validateForSave()
      if (!doc) return false
      const backend = getBackend()
      if (backend.runtime === "browser") return exportBrowserJson(doc)
      const path = state.projectPath
      if (!path) return pickSaveProject()
      return writeProject(path, doc)
    }

    const saveProject = async (): Promise<boolean> =>
      (await runStudioTask("saveProject", saveCurrentProject, "save")) ?? false

    const saveProjectAs = async (): Promise<boolean> =>
      (await runStudioTask("saveProject", pickSaveProject, "saveAs")) ?? false

    const buildFirmwareCopy = async () => {
      if (useStudioTasks.getState().buildCopy) return
      const state = useStudioStore.getState()
      const doc = state.document
      if (!doc) return
      if (!isTauriRuntime()) {
        toastError(t("project.error.buildFirmwareDesktop"), {
          description: t("project.buildFirmwareBrowserDesc"),
        })
        return
      }
      if (!state.sourcePath) {
        toastError(t("project.error.missingSource"), {
          description: t("project.missingSourceDesc"),
        })
        return
      }
      const check = validateDocument(doc)
      if (!check.ok) {
        reportError(t("project.error.buildValidation"), check.error)
        return
      }
      const picked = await getBackend().pickSave({
        title: t("project.dialog.saveCopyTitle"),
        defaultPath: `${sanitizeFilename(doc.name)}_stream.bin`,
        filters: [{ name: t("dialog.filter.firmwareStream"), extensions: ["bin"] }],
      })
      if (picked.cancelled) return
      if ("error" in picked) {
        reportError(t("project.error.chooseSaveLocation"), picked.error)
        return
      }
      await runStudioTask("buildCopy", async () => {
        useStudioStore.getState().setTask({ key: "project.task.buildingCopy" })
        useStudioStore.getState().clearError()
        const response = await getBackend().request<unknown>("save_stream", {
          path: state.sourcePath,
          output: picked.path,
          document: enabledModules(projectModules(check.document), state.unverifiedModules),
        })
        if (!response.ok) {
          reportError(t("project.error.buildCopy"), response.error ?? t("project.error.unknownCore"))
          return
        }
        const after = useStudioStore.getState()
        after.clearError()
        after.setTask({ key: "project.copyReady" })
        toast.success(t("project.copyBuilt"), {
          description: t("project.copyBuiltDesc"),
        })
      })
    }

    const preview = async () => {
      const state = useStudioStore.getState()
      if (!state.document || state.previewRunning) return
      if (state.isDemo) return
      const busy = tryAcquireDeviceFlow("preview", {
        previewRunning: state.previewRunning,
        hardwareTask: state.hardwareTask,
        connectionPhase: state.connection.phase,
      })
      if (busy) {
        toastError(t("project.error.hardwareBusy"), {
          description: t("project.hardwareBusyDesc"),
          duration: 8000,
        })
        return
      }
      try {
        const mode = state.ui.mode
        const side: "A" | "B" = state.ui.compare === "A" ? "A" : "B"
        // Immutable snapshot at click time: later edits only affect the next Preview.
        const snapshot = state.viewingSnapshot?.document ?? (side === "A" && state.baseline ? state.baseline : state.document)
        const validation = validateDocument(snapshot)
        state.startPreview({ mode, side })
        const finishFailed = (message: string) => {
          useStudioStore.getState().finishPreview({
            status: "failed",
            mode,
            recordCount: 0,
            nodes: [],
            skipped: [],
            readonlyNodeCount: 0,
            batches: { total: 0, attempted: 0, applied: 0 },
            error: message,
            warnings: [],
            device: null,
            at: Date.now(),
            side,
            stale: false,
            staleReason: null,
          })
        }
        if (!validation.ok) {
          finishFailed(t("project.error.previewValidation", { error: validation.error }))
          return
        }
        const project = projectModules(validation.document)
        const document = enabledModules(project, state.unverifiedModules)
        const response = await getBackend().request<PreviewResponse>("preview", {
          document,
          project: project === document ? undefined : project,
          side,
          source: state.viewingSnapshot ? "snapshot" : side === "A" && state.baseline ? "baseline" : "editor",
          mode,
        })
        // Always finish so previewRunning is cleared even if the document was edited meanwhile;
        // edits made during Preview only affect the next submission.
        if (!response.ok || !response.data) {
          finishFailed(response.error ?? t("project.error.unknownCore"))
          return
        }
        useStudioStore.getState().finishPreview({
          ...response.data,
          at: Date.now(),
          side,
          stale: false,
          staleReason: null,
        })
        if (response.data.logError) {
          toastError(t("project.error.previewLog"), { description: response.data.logError })
        }
      } finally {
        releaseDeviceFlow("preview")
      }
    }

    const requestCloseProject = () => {
      runGuarded({ type: "close-project" }, () => {
        useStudioStore.getState().closeProject()
      })
    }

    const requestCloseWindow = () => {
      runGuarded({ type: "close-window" }, closeNativeWindow)
    }

    const saveAndContinue = async (): Promise<boolean> => {
      const ok = await saveProject()
      if (!ok) return false
      const proceed = pendingProceed
      pendingProceed = null
      useStudioStore.getState().closeUnsaved()
      if (proceed) await proceed()
      return true
    }

    const discardAndContinue = async () => {
      const proceed = pendingProceed
      pendingProceed = null
      useStudioStore.getState().closeUnsaved()
      if (proceed) await proceed()
    }

    const cancelUnsaved = () => {
      pendingProceed = null
      useStudioStore.getState().closeUnsaved()
    }

    return {
      loadDemo,
      loadFactoryTuning,
      openJsonPicker,
      openJsonFile,
      openProjectDialog,
      openProjectPath,
      openDroppedFiles,
      handleDroppedPaths,
      exportJson: saveProject,
      saveProject,
      saveProjectAs,
      importFirmware,
      buildFirmwareCopy,
      preview,
      requestCloseProject,
      requestCloseWindow,
      saveAndContinue,
      discardAndContinue,
      cancelUnsaved,
    }
  }, [])
}

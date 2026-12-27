import { useMemo } from "react"
import { toast } from "sonner"

import { toastError } from "@/lib/toast-error"

import { t } from "@/i18n"
import { FIRMWARE_FILTER, getBackend } from "@/lib/backend"
import { WORKSPACE_ROW_ID, type SnapshotSummary } from "@/lib/snapshots"
import type { SnapshotLoadResponse } from "@/lib/types"
import { validateDocument } from "@/lib/validate"
import { useStudioStore } from "@/store/studio"

function messageOf(error: unknown) {
  return error instanceof Error ? error.message : String(error)
}

/** Fire-and-forget local seed of the original 2 MiB backup into the snapshot list. */
export function ensureInitialSnapshotSeed(baselinePath: string, document: unknown) {
  void getBackend()
    .request("ensure_initial_snapshot", { baselinePath, document })
    .then(async (res) => {
      if (res.ok) {
        const list = await getBackend().request<SnapshotSummary[]>("list_snapshots", {})
        if (list.ok && Array.isArray(list.data)) useStudioStore.getState().setSnapshots(list.data)
      }
    })
    .catch(() => {
      // Never block editing/import on local snapshot seeding.
    })
}

/**
 * Ensure a matching 2 MiB source baseline image exists locally for offline target
 * building (pure local file IO — never touches hardware). Prompts for a file only
 * when `baselinePath` is missing.
 */
export async function ensureWorkspaceBaseline2MiB(): Promise<string | null> {
  const store = useStudioStore.getState()
  const doc = store.document
  if (!doc) return null
  if (store.baselinePath) return store.baselinePath
  const backend = getBackend()
  if (backend.runtime !== "tauri") return null
  const picked = await backend.pickOpen({
    title: t("hw.dialog.pickBaselineTitle"),
    filters: [FIRMWARE_FILTER],
  })
  if (picked.cancelled) return null
  if ("error" in picked) {
    toastError(t("hw.error.chooseBackup"), { description: picked.error, duration: 8000 })
    return null
  }
  const loaded = await backend.request<{
    document: { device: { sourceSha256: string } }
    source: { kind: "image" | "stream" }
    baseline: { path: string } | null
    streamPath: string
  }>("load_firmware", { path: picked.path })
  if (!loaded.ok || !loaded.data) {
    toastError(t("hw.error.readBackup"), { description: loaded.error, duration: 9000 })
    return null
  }
  if (loaded.data.source.kind !== "image" || !loaded.data.baseline) {
    toastError(t("hw.error.needFullBackup"), { description: t("hw.error.needFullBackupDesc"), duration: 9000 })
    return null
  }
  if (loaded.data.document.device.sourceSha256 !== doc.device.sourceSha256) {
    toastError(t("hw.error.backupMismatch"), { description: t("hw.error.backupMismatchDesc"), duration: 9000 })
    return null
  }
  useStudioStore.getState().setFirmwareBaseline(loaded.data.baseline.path, loaded.data.streamPath)
  ensureInitialSnapshotSeed(loaded.data.baseline.path, loaded.data.document)
  return loaded.data.baseline.path
}

export function useSnapshotActions() {
  return useMemo(() => {
    const refreshSnapshots = async (): Promise<SnapshotSummary[]> => {
      const backend = getBackend()
      if (backend.runtime !== "tauri") return []
      const res = await backend.request<SnapshotSummary[]>("list_snapshots", {})
      if (res.ok && Array.isArray(res.data)) {
        useStudioStore.getState().setSnapshots(res.data)
        return res.data
      }
      return []
    }

    const loadValidatedSnapshot = async (snapshotId: string) => {
      const res = await getBackend().request<SnapshotLoadResponse>("load_snapshot", { snapshotId })
      if (!res.ok || !res.data) {
        throw new Error(res.error || t("snap.actionFailed"))
      }
      const docCheck = validateDocument(res.data.document)
      if (!docCheck.ok) throw new Error(docCheck.error)
      const baseCheck = validateDocument(res.data.baselineDocument)
      if (!baseCheck.ok) throw new Error(baseCheck.error)
      return {
        meta: res.data.meta,
        document: docCheck.document,
        baselineDocument: baseCheck.document,
        baselinePath: res.data.baselinePath,
        sourcePath: res.data.sourcePath,
        targetImagePath: res.data.targetImagePath,
      }
    }

    const openSnapshotForView = async (snapshotId: string): Promise<boolean> => {
      const store = useStudioStore.getState()
      if (store.viewingSnapshot?.meta.id === snapshotId) return true
      try {
        const loaded = await loadValidatedSnapshot(snapshotId)
        useStudioStore.getState().setViewingSnapshot(loaded)
        return true
      } catch (error) {
        toastError(t("snap.actionFailed"), { description: messageOf(error), duration: 8000 })
        return false
      }
    }

    const selectDrawerRow = (rowId: string) => {
      if (rowId === WORKSPACE_ROW_ID) {
        useStudioStore.getState().clearViewingSnapshot()
        return
      }
      return openSnapshotForView(rowId)
    }

    const replaceWorkspaceFromSnapshot = async (snapshotId: string): Promise<boolean> => {
      try {
        const hadWorkspace = useStudioStore.getState().document !== null
        const loaded = await loadValidatedSnapshot(snapshotId)
        useStudioStore.getState().replaceWorkspaceWithLoaded({
          document: loaded.document,
          baselineDocument: loaded.baselineDocument,
          sourcePath: loaded.sourcePath,
          baselinePath: loaded.baselinePath,
        })
        if (hadWorkspace) {
          toast.success(t("snap.replacedToast"), { description: t("snap.replacedDesc") })
        } else {
          toast.success(t("snap.startedToast"), { description: t("snap.startedDesc") })
        }
        return true
      } catch (error) {
        toastError(t("snap.actionFailed"), { description: messageOf(error), duration: 8000 })
        return false
      }
    }

    const saveWorkspaceAsSnapshot = async (): Promise<boolean> => {
      const store = useStudioStore.getState()
      const doc = store.document
      if (!doc) return false
      if (getBackend().runtime !== "tauri") {
        toast.info(t("snap.browserOnly"))
        return false
      }
      const baselinePath = await ensureWorkspaceBaseline2MiB()
      if (!baselinePath) return false
      const check = validateDocument(useStudioStore.getState().document ?? doc)
      if (!check.ok) {
        toastError(t("snap.actionFailed"), { description: check.error, duration: 8000 })
        return false
      }
      const res = await getBackend().request<SnapshotSummary>("save_workspace_snapshot", {
        baselinePath,
        document: check.document,
        note: "",
      })
      if (!res.ok || !res.data) {
        toastError(t("snap.actionFailed"), { description: res.error, duration: 8000 })
        return false
      }
      // Changes are now saved as a snapshot — workspace no longer counts as unsaved.
      useStudioStore.getState().markSaved(check.document)
      await refreshSnapshots()
      toast.success(t("snap.savedToast"), { description: t("snap.savedDesc") })
      return true
    }

    const updateNote = async (snapshotId: string, note: string): Promise<void> => {
      const res = await getBackend().request<SnapshotSummary>("update_snapshot_note", { snapshotId, note })
      if (res.ok && res.data) {
        const current = useStudioStore.getState().snapshots
        useStudioStore.getState().setSnapshots(current.map((s) => (s.id === snapshotId ? { ...s, note: res.data!.note } : s)))
      }
    }

    const deleteSnapshot = async (snapshotId: string): Promise<boolean> => {
      const store = useStudioStore.getState()
      const protectedPaths = [store.baselinePath, store.sourcePath, store.viewingSnapshot?.baselinePath]
        .filter((p): p is string => Boolean(p))
      const res = await getBackend().request("delete_snapshot", { snapshotId, protectedPaths })
      if (!res.ok) {
        toastError(t("snap.actionFailed"), { description: res.error, duration: 8000 })
        return false
      }
      if (useStudioStore.getState().viewingSnapshot?.meta.id === snapshotId) {
        useStudioStore.getState().clearViewingSnapshot()
      }
      await refreshSnapshots()
      return true
    }

    const clearSnapshots = async (): Promise<boolean> => {
      const store = useStudioStore.getState()
      const protectedPaths = [store.baselinePath, store.sourcePath, store.viewingSnapshot?.baselinePath]
        .filter((p): p is string => Boolean(p))
      const res = await getBackend().request<{ deleted: string[]; skipped: string[] }>(
        "clear_snapshots",
        { protectedPaths }
      )
      if (!res.ok || !res.data) {
        toastError(t("snap.actionFailed"), { description: res.error, duration: 8000 })
        return false
      }
      const deleted = res.data.deleted ?? []
      const skipped = res.data.skipped ?? []
      await refreshSnapshots()
      toast.success(t("snap.clearedToast"), {
        description:
          skipped.length > 0
            ? t("snap.clearedDescSkipped", { count: deleted.length, skipped: skipped.length })
            : t("snap.clearedDesc", { count: deleted.length }),
      })
      return true
    }

    return {
      refreshSnapshots,
      openSnapshotForView,
      selectDrawerRow,
      replaceWorkspaceFromSnapshot,
      saveWorkspaceAsSnapshot,
      updateNote,
      deleteSnapshot,
      clearSnapshots,
    }
  }, [])
}

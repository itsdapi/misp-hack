import { useMemo } from "react"
import { toast } from "sonner"

import { toastError } from "@/lib/toast-error"

import { t } from "@/i18n"
import { getBackend } from "@/lib/backend"
import { projectModules } from "@/lib/module-access"
import { recentHistoryStore } from "@/lib/recent-history"
import {
  formatSnapshotTime,
  MAX_SNAPSHOT_NAME_LENGTH,
  WORKSPACE_ROW_ID,
  type SnapshotSummary,
} from "@/lib/snapshots"
import type { SnapshotLoadResponse } from "@/lib/types"
import { validateDocument } from "@/lib/validate"
import { useStudioStore } from "@/store/studio"

function messageOf(error: unknown) {
  return error instanceof Error ? error.message : String(error)
}

export async function refreshSnapshots(): Promise<SnapshotSummary[]> {
  const backend = getBackend()
  if (backend.runtime !== "tauri") return []
  const res = await backend.request<SnapshotSummary[]>("list_snapshots", {})
  if (res.ok && Array.isArray(res.data)) {
    useStudioStore.getState().setSnapshots(res.data)
    return res.data
  }
  return []
}

export function useSnapshotActions() {
  return useMemo(() => {
    const loadValidatedSnapshot = async (snapshotId: string) => {
      const res = await getBackend().request<SnapshotLoadResponse>("load_snapshot", { snapshotId })
      if (!res.ok || !res.data) {
        throw new Error(res.error || t("snap.actionFailed"))
      }
      const docCheck = validateDocument(res.data.document)
      if (!docCheck.ok) throw new Error(docCheck.error)
      return { meta: res.data.meta, document: docCheck.document }
    }

    const openSnapshotForView = async (snapshotId: string): Promise<boolean> => {
      const store = useStudioStore.getState()
      if (store.viewingSnapshot?.meta.id === snapshotId) return true
      try {
        const loaded = await loadValidatedSnapshot(snapshotId)
        useStudioStore.getState().setViewingSnapshot(loaded)
        recentHistoryStore.recordSnapshot(loaded.meta, "view")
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
        useStudioStore.getState().replaceWorkspaceWithLoaded(loaded.document)
        recentHistoryStore.recordSnapshot(loaded.meta, "open")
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

    const createSnapshot = async (name: string): Promise<boolean> => {
      const backend = getBackend()
      if (backend.runtime !== "tauri") {
        toast.info(t("snap.browserOnly"))
        return false
      }
      const state = useStudioStore.getState()
      const source = state.viewingSnapshot?.document ?? state.document
      if (!source) return false
      const check = validateDocument(source)
      if (!check.ok) {
        toastError(t("snap.actionFailed"), { description: check.error, duration: 8000 })
        return false
      }
      // Software snapshot only: save current tuning JSON locally without any
      // preview, firmware build, device probe or flash operation.
      const res = await backend.request<SnapshotSummary>("create_snapshot", {
        document: projectModules(check.document),
        name: name.trim().slice(0, MAX_SNAPSHOT_NAME_LENGTH),
      })
      if (!res.ok || !res.data) {
        toastError(t("snap.actionFailed"), { description: res.error || t("snap.actionFailed"), duration: 8000 })
        return false
      }
      recentHistoryStore.recordSnapshot(res.data, "create")
      await refreshSnapshots()
      toast.success(t("snap.createdToast"), {
        description: t("snap.createdDesc", {
          name: res.data.note || formatSnapshotTime(res.data.createdAt) || res.data.id,
        }),
      })
      return true
    }

    const updateNote = async (snapshotId: string, note: string): Promise<void> => {
      const res = await getBackend().request<SnapshotSummary>("update_snapshot_note", { snapshotId, note })
      if (res.ok && res.data) {
        const current = useStudioStore.getState().snapshots
        useStudioStore.getState().setSnapshots(current.map((s) => (s.id === snapshotId ? { ...s, note: res.data!.note } : s)))
        recentHistoryStore.recordSnapshot(res.data, "rename")
      } else if (!res.ok) {
        toastError(t("snap.actionFailed"), { description: res.error, duration: 8000 })
      }
    }

    const deleteSnapshot = async (snapshotId: string): Promise<boolean> => {
      const res = await getBackend().request("delete_snapshot", { snapshotId })
      if (!res.ok) {
        toastError(t("snap.actionFailed"), { description: res.error, duration: 8000 })
        return false
      }
      if (useStudioStore.getState().viewingSnapshot?.meta.id === snapshotId) {
        useStudioStore.getState().clearViewingSnapshot()
      }
      recentHistoryStore.removeSnapshots([snapshotId])
      await refreshSnapshots()
      return true
    }

    const clearSnapshots = async (): Promise<boolean> => {
      const res = await getBackend().request<{ deleted: string[]; skipped: string[] }>(
        "clear_snapshots",
        {}
      )
      if (!res.ok || !res.data) {
        toastError(t("snap.actionFailed"), { description: res.error, duration: 8000 })
        return false
      }
      const deleted = res.data.deleted ?? []
      const skipped = res.data.skipped ?? []
      recentHistoryStore.removeSnapshots(deleted)
      const store = useStudioStore.getState()
      if (store.viewingSnapshot && deleted.includes(store.viewingSnapshot.meta.id)) store.clearViewingSnapshot()
      await refreshSnapshots()
      const notify = skipped.length ? toast.warning : toast.success
      notify(t("snap.clearedToast"), {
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
      createSnapshot,
      updateNote,
      deleteSnapshot,
      clearSnapshots,
    }
  }, [])
}

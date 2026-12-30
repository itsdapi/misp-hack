import { useEffect, useMemo } from "react"

import { SnapshotDrawer } from "@/components/snapshot-drawer"
import { useSnapshotActions } from "@/hooks/use-snapshot-actions"
import { runStudioTask, useStudioTasks } from "@/hooks/use-studio-tasks"
import { useI18n } from "@/i18n"
import { getBackend } from "@/lib/backend"
import { diffDocuments, totalChangeRows } from "@/lib/diff"
import { WORKSPACE_ROW_ID, type SnapshotLabels } from "@/lib/snapshots"
import { selectIsDirty, useStudioStore } from "@/store/studio"

/**
 * Store/IPC/i18n adapter around the pure presentational `SnapshotDrawer`.
 * Never performs hardware writes itself; all flash initiation stays on the
 * top-right Flash button.
 */
export function SnapshotDrawerHost() {
  const { t } = useI18n()
  const open = useStudioStore((s) => s.ui.snapshotDrawerOpen)
  const setOpen = useStudioStore((s) => s.setSnapshotDrawerOpen)
  const snapshots = useStudioStore((s) => s.snapshots)
  const viewingSnapshot = useStudioStore((s) => s.viewingSnapshot)
  const doc = useStudioStore((s) => s.document)
  const baseline = useStudioStore((s) => s.baseline)
  const workspaceDirty = useStudioStore(selectIsDirty)
  const actions = useSnapshotActions()
  const loadingList = useStudioTasks((s) => Boolean(s.snapshotList))
  const pendingAction = useStudioTasks((s) => s.snapshotAction)

  const workspaceChangeCount = useMemo(
    () => (doc && baseline ? totalChangeRows(diffDocuments(baseline, doc)) : 0),
    [doc, baseline]
  )

  useEffect(() => {
    if (open) void runStudioTask("snapshotList", actions.refreshSnapshots)
  }, [open, actions])

  const labels: SnapshotLabels = useMemo(
    () => ({
      drawerTitle: t("snap.drawerTitle"),
      drawerDescription: t("snap.drawerDescription"),
      workspaceLabel: t("snap.workspaceLabel"),
      workspaceClean: t("snap.workspaceClean"),
      workspaceChanges: (count: number) => t("snap.workspaceChanges", { count }),
      workspaceDirtySuffix: t("snap.workspaceDirtySuffix"),
      extractBadge: t("snap.extractBadge"),
      flashBadge: t("snap.flashBadge"),
      manualBadge: t("snap.manualBadge"),
      createSnapshot: t("snap.createSnapshot"),
      createNamePlaceholder: t("snap.createNamePlaceholder"),
      snapshotNameLabel: t("snap.snapshotNameLabel"),
      saveSnapshot: t("snap.saveSnapshot"),
      browserOnly: t("snap.browserOnly"),
      invalidBadge: t("snap.invalidBadge"),
      emptyHint: t("snap.emptyHint"),
      noteLabel: t("snap.noteLabel"),
      notePlaceholder: t("snap.notePlaceholder"),
      createdAtLabel: t("snap.createdAtLabel"),
      selectHint: t("snap.selectHint"),
      editThisVersion: t("snap.editThisVersion"),
      backToWorkspace: t("snap.backToWorkspace"),
      deleteSnapshot: t("snap.deleteSnapshot"),
      deleteConfirmTitle: t("snap.deleteConfirmTitle"),
      deleteConfirmDesc: (name: string) => t("snap.deleteConfirmDesc", { name }),
      clearSnapshots: t("snap.clearSnapshots"),
      clearConfirmTitle: t("snap.clearConfirmTitle"),
      clearConfirmDesc: (count: number) => t("snap.clearConfirmDesc", { count }),
      clearConfirm: t("snap.clearConfirm"),
      overwriteTitle: t("snap.overwriteTitle"),
      overwriteDesc: t("snap.overwriteDesc"),
      cancel: t("snap.cancel"),
      overwriteConfirm: t("snap.overwriteConfirm"),
      confirmDelete: t("snap.confirmDelete"),
      currentViewingBadge: t("snap.currentViewingBadge"),
    }),
    [t]
  )

  return (
    <SnapshotDrawer
      open={open}
      onOpenChange={setOpen}
      snapshots={snapshots}
      selectedRowId={viewingSnapshot?.meta.id ?? WORKSPACE_ROW_ID}
      loadingList={loadingList}
      pendingAction={pendingAction}
      onSelectRow={(id) => {
        if (id === WORKSPACE_ROW_ID) actions.selectDrawerRow(id)
        else void runStudioTask("snapshotAction", async () => actions.selectDrawerRow(id), `view:${id}`)
      }}
      workspaceDirty={workspaceDirty}
      workspaceChangeCount={workspaceChangeCount}
      onReplaceWorkspaceWith={async (snapshotId) => {
        const ok = await runStudioTask("snapshotAction", () => actions.replaceWorkspaceFromSnapshot(snapshotId), "replace")
        if (ok) setOpen(false)
        return Boolean(ok)
      }}
      canCreateSnapshot={getBackend().runtime === "tauri"}
      onCreateSnapshot={async (name) =>
        Boolean(await runStudioTask("snapshotAction", () => actions.createSnapshot(name), "create"))
      }
      onUpdateNote={(id, note) => void actions.updateNote(id, note)}
      onDeleteSnapshot={async (id) =>
        Boolean(await runStudioTask("snapshotAction", () => actions.deleteSnapshot(id), "delete"))
      }
      onClearSnapshots={async () =>
        Boolean(await runStudioTask("snapshotAction", () => actions.clearSnapshots(), "clear"))
      }
      labels={labels}
    />
  )
}

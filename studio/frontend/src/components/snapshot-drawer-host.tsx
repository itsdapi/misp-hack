import { useEffect, useMemo } from "react"

import { SnapshotDrawer } from "@/components/snapshot-drawer"
import { useSnapshotActions } from "@/hooks/use-snapshot-actions"
import { useI18n } from "@/i18n"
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

  const workspaceChangeCount = useMemo(
    () => (doc && baseline ? totalChangeRows(diffDocuments(baseline, doc)) : 0),
    [doc, baseline]
  )

  useEffect(() => {
    if (open) void actions.refreshSnapshots()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const labels: SnapshotLabels = useMemo(
    () => ({
      drawerTitle: t("snap.drawerTitle"),
      drawerDescription: t("snap.drawerDescription"),
      workspaceLabel: t("snap.workspaceLabel"),
      workspaceClean: t("snap.workspaceClean"),
      workspaceChanges: (count: number) => t("snap.workspaceChanges", { count }),
      workspaceDirtySuffix: t("snap.workspaceDirtySuffix"),
      initialBadge: t("snap.initialBadge"),
      flashBadge: t("snap.flashBadge"),
      invalidBadge: t("snap.invalidBadge"),
      emptyHint: t("snap.emptyHint"),
      saveWorkspaceAsSnapshot: t("snap.saveWorkspaceAsSnapshot"),
      saveWorkspaceHint: t("snap.saveWorkspaceHint"),
      noteLabel: t("snap.noteLabel"),
      notePlaceholder: t("snap.notePlaceholder"),
      createdAtLabel: t("snap.createdAtLabel"),
      targetShaLabel: t("snap.targetShaLabel"),
      baselineShaLabel: t("snap.baselineShaLabel"),
      selectHint: t("snap.selectHint"),
      editThisVersion: t("snap.editThisVersion"),
      backToWorkspace: t("snap.backToWorkspace"),
      deleteSnapshot: t("snap.deleteSnapshot"),
      deleteConfirmTitle: t("snap.deleteConfirmTitle"),
      deleteConfirmDesc: (name: string) => t("snap.deleteConfirmDesc", { name }),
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
      onSelectRow={actions.selectDrawerRow}
      workspaceDirty={workspaceDirty}
      workspaceChangeCount={workspaceChangeCount}
      onSaveWorkspaceAsSnapshot={() => void actions.saveWorkspaceAsSnapshot()}
      onReplaceWorkspaceWith={(snapshotId) => {
        void actions.replaceWorkspaceFromSnapshot(snapshotId).then((ok) => {
          if (ok) setOpen(false)
        })
      }}
      onUpdateNote={(id, note) => void actions.updateNote(id, note)}
      onDeleteSnapshot={(id) => void actions.deleteSnapshot(id)}
      labels={labels}
    />
  )
}

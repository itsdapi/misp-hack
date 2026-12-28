/**
 * Pure view-model helpers for the snapshot drawer.
 *
 * This module deliberately has no React, i18n or store imports: every visible
 * string is injected through `SnapshotLabels`, so it can be unit tested with
 * plain node:test.
 */

/** Stable row id for the synthetic row that represents the live workspace document. */
export const WORKSPACE_ROW_ID = "__workspace__"

/** One saved snapshot as summarized by the backend. */
export interface SnapshotSummary {
  id: string
  kind: "extract" | "flash"
  createdAt: number
  note: string
  model: string
  valid: boolean
}

/** A row rendered by the drawer: either a saved snapshot or the live workspace. */
export interface SnapshotRow {
  /** For the workspace row this is always `WORKSPACE_ROW_ID`. */
  id: string
  kind: "extract" | "flash" | "workspace"
  isWorkspace: boolean
  /** The live workspace cannot be deleted. */
  canDelete: boolean
  /** Only non-workspace, valid snapshots can be used to replace the workspace. */
  canEdit: boolean
  valid: boolean
}

/** All user-visible strings used by the snapshot drawer. */
export interface SnapshotLabels {
  drawerTitle: string
  drawerDescription: string
  workspaceLabel: string
  workspaceClean: string
  workspaceChanges: (count: number) => string
  workspaceDirtySuffix: string
  extractBadge: string
  flashBadge: string
  invalidBadge: string
  emptyHint: string
  noteLabel: string
  notePlaceholder: string
  createdAtLabel: string
  selectHint: string
  editThisVersion: string
  backToWorkspace: string
  deleteSnapshot: string
  deleteConfirmTitle: string
  deleteConfirmDesc: (name: string) => string
  clearSnapshots: string
  clearConfirmTitle: string
  clearConfirmDesc: (count: number) => string
  clearConfirm: string
  overwriteTitle: string
  overwriteDesc: string
  cancel: string
  overwriteConfirm: string
  confirmDelete: string
  currentViewingBadge: string
}

/**
 * Sort snapshots by time and keep the live workspace last.
 * The input array is never modified and forged workspace ids are dropped.
 */
export function buildSnapshotRows(snapshots: SnapshotSummary[]): SnapshotRow[] {
  const rows: SnapshotRow[] = snapshots
    .filter((snapshot) => snapshot.id !== WORKSPACE_ROW_ID)
    .slice()
    .sort((a, b) => {
      if (a.createdAt !== b.createdAt) return a.createdAt - b.createdAt
      return a.id < b.id ? -1 : a.id > b.id ? 1 : 0
    })
    .map((snapshot) => ({
      id: snapshot.id,
      kind: snapshot.kind,
      isWorkspace: false,
      canDelete: true,
      canEdit: snapshot.valid,
      valid: snapshot.valid,
    }))

  rows.push({
    id: WORKSPACE_ROW_ID,
    kind: "workspace",
    isWorkspace: true,
    canDelete: false,
    canEdit: false,
    valid: true,
  })

  return rows
}

/** Replacing the workspace must be confirmed only when it has unsaved changes. */
export function needsOverwriteConfirm(workspaceDirty: boolean): boolean {
  return Boolean(workspaceDirty)
}

/** Formats a timestamp as local `YYYY-MM-DD HH:mm`; invalid input becomes "". */
export function formatSnapshotTime(ms: number): string {
  if (!Number.isFinite(ms)) return ""
  const date = new Date(ms)
  if (Number.isNaN(date.getTime())) return ""
  const pad = (value: number) => String(value).padStart(2, "0")
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`
}

export function snapshotDisplayName(
  kind: "extract" | "flash" | "workspace",
  createdAt: number | undefined,
  labels: SnapshotLabels
): string {
  if (kind === "workspace") return labels.workspaceLabel
  const badge = kind === "extract" ? labels.extractBadge : labels.flashBadge
  const time = createdAt === undefined ? "" : formatSnapshotTime(createdAt)
  return time.length > 0 ? `${time} · ${badge}` : badge
}

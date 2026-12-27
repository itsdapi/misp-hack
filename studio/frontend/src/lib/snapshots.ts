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
  kind: "initial" | "flash"
  createdAt: number
  note: string
  baselineSha256: string
  targetSha256: string
  sourceStreamSha256: string
  model: string
  dirPath: string
  valid: boolean
}

/** A row rendered by the drawer: either a saved snapshot or the live workspace. */
export interface SnapshotRow {
  /** For the workspace row this is always `WORKSPACE_ROW_ID`. */
  id: string
  kind: "initial" | "flash" | "workspace"
  isWorkspace: boolean
  /** Only flash snapshots can be deleted. */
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
  initialBadge: string
  flashBadge: string
  invalidBadge: string
  emptyHint: string
  saveWorkspaceAsSnapshot: string
  saveWorkspaceHint: string
  noteLabel: string
  notePlaceholder: string
  createdAtLabel: string
  targetShaLabel: string
  baselineShaLabel: string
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
 * Builds the drawer rows: the `initial` snapshot first, the remaining
 * snapshots by `(createdAt, id)` ascending, and exactly one workspace row last.
 * The input array is never modified and forged workspace ids are dropped.
 */
export function buildSnapshotRows(snapshots: SnapshotSummary[]): SnapshotRow[] {
  const rows: SnapshotRow[] = snapshots
    .filter((snapshot) => snapshot.id !== WORKSPACE_ROW_ID)
    .slice()
    .sort((a, b) => {
      const aInitial = a.kind === "initial" ? 0 : 1
      const bInitial = b.kind === "initial" ? 0 : 1
      if (aInitial !== bInitial) return aInitial - bInitial
      if (a.createdAt !== b.createdAt) return a.createdAt - b.createdAt
      return a.id < b.id ? -1 : a.id > b.id ? 1 : 0
    })
    .map((snapshot) => ({
      id: snapshot.id,
      kind: snapshot.kind,
      isWorkspace: false,
      canDelete: snapshot.kind === "flash",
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

/** First 8 lower-cased characters of a hash, or the value unchanged when shorter. */
export function shortSha(sha: string): string {
  return sha.length >= 8 ? sha.slice(0, 8).toLowerCase() : sha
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

/**
 * Readable name for a row kind. Flash snapshots show their local time plus the
 * flash badge; an unusable timestamp falls back to the badge alone.
 */
export function snapshotDisplayName(
  kind: "initial" | "flash" | "workspace",
  createdAt: number | undefined,
  labels: SnapshotLabels
): string {
  if (kind === "workspace") return labels.workspaceLabel
  if (kind === "initial") return labels.initialBadge
  const time = createdAt === undefined ? "" : formatSnapshotTime(createdAt)
  return time.length > 0 ? `${time} · ${labels.flashBadge}` : labels.flashBadge
}

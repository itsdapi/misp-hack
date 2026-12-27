import assert from "node:assert/strict"
import test from "node:test"

import {
  buildSnapshotRows,
  formatSnapshotTime,
  needsOverwriteConfirm,
  shortSha,
  snapshotDisplayName,
  WORKSPACE_ROW_ID,
  type SnapshotLabels,
  type SnapshotSummary,
} from "./snapshots.ts"

const labels: SnapshotLabels = {
  drawerTitle: "Snapshots",
  drawerDescription: "Saved snapshots of this workspace",
  workspaceLabel: "Current workspace",
  workspaceClean: "No unsaved changes",
  workspaceChanges: (count) => `${count} changes`,
  workspaceDirtySuffix: "(not saved as a snapshot)",
  initialBadge: "Initial backup",
  flashBadge: "Flashed",
  invalidBadge: "Invalid",
  emptyHint: "No snapshots yet",
  saveWorkspaceAsSnapshot: "Save workspace as snapshot",
  saveWorkspaceHint: "Stores the current document as a new snapshot",
  noteLabel: "Note",
  notePlaceholder: "Optional note…",
  createdAtLabel: "Created",
  targetShaLabel: "Target SHA",
  baselineShaLabel: "Baseline SHA",
  selectHint: "Select a row to inspect it",
  editThisVersion: "Edit from this version",
  backToWorkspace: "Back to workspace",
  deleteSnapshot: "Delete snapshot",
  deleteConfirmTitle: "Delete this snapshot?",
  deleteConfirmDesc: (name) => `This permanently removes ${name}.`,
  clearSnapshots: "Clear snapshots",
  clearConfirmTitle: "Clear all flash snapshots?",
  clearConfirmDesc: (count) => `This permanently removes ${count} flash snapshots.`,
  clearConfirm: "Clear",
  overwriteTitle: "Overwrite the current workspace?",
  overwriteDesc: "Unsaved changes in the workspace will be lost.",
  cancel: "Cancel",
  overwriteConfirm: "Overwrite workspace",
  confirmDelete: "Delete",
  currentViewingBadge: "Viewing",
}

function summary(
  overrides: Partial<SnapshotSummary> & { id: string; kind: "initial" | "flash" }
): SnapshotSummary {
  return {
    id: overrides.id,
    kind: overrides.kind,
    createdAt: overrides.createdAt ?? 0,
    note: overrides.note ?? "",
    baselineSha256: overrides.baselineSha256 ?? "b".repeat(64),
    targetSha256: overrides.targetSha256 ?? "a".repeat(64),
    sourceStreamSha256: overrides.sourceStreamSha256 ?? "c".repeat(64),
    model: overrides.model ?? "VBass",
    dirPath: overrides.dirPath ?? `C:/snapshots/${overrides.id}`,
    valid: overrides.valid ?? true,
  }
}

test("empty snapshot list still yields exactly one workspace row", () => {
  const rows = buildSnapshotRows([])
  assert.equal(rows.length, 1)
  assert.deepEqual(rows[0], {
    id: WORKSPACE_ROW_ID,
    kind: "workspace",
    isWorkspace: true,
    canDelete: false,
    canEdit: false,
    valid: true,
  })
})

test("sorts initial first, then by createdAt and id, workspace always last and unique", () => {
  const input = [
    summary({ id: "flash-b", kind: "flash", createdAt: 300 }),
    summary({ id: "flash-a", kind: "flash", createdAt: 100 }),
    summary({ id: "initial", kind: "initial", createdAt: 500 }),
    summary({ id: "flash-c", kind: "flash", createdAt: 100 }),
  ]
  const rows = buildSnapshotRows(input)
  assert.deepEqual(
    rows.map((row) => row.id),
    ["initial", "flash-a", "flash-c", "flash-b", WORKSPACE_ROW_ID]
  )
  assert.equal(rows.filter((row) => row.id === WORKSPACE_ROW_ID).length, 1)
  assert.equal(rows.at(-1)?.kind, "workspace")
})

test("does not mutate the input array and drops forged workspace ids", () => {
  const input = [
    summary({ id: "flash-a", kind: "flash", createdAt: 200 }),
    summary({ id: WORKSPACE_ROW_ID, kind: "flash", createdAt: 100 }),
    summary({ id: "initial", kind: "initial", createdAt: 100 }),
  ]
  const before = structuredClone(input)
  const rows = buildSnapshotRows(input)
  assert.deepEqual(input, before)
  assert.equal(rows.filter((row) => row.id === WORKSPACE_ROW_ID).length, 1)
  assert.equal(rows.at(-1)?.id, WORKSPACE_ROW_ID)
  assert.equal(rows.at(-1)?.kind, "workspace")
  assert.equal(rows[0]?.id, "initial")
})

test("row capabilities follow kind and validity", () => {
  const rows = buildSnapshotRows([
    summary({ id: "init", kind: "initial", valid: true }),
    summary({ id: "flash-ok", kind: "flash", valid: true }),
    summary({ id: "flash-bad", kind: "flash", valid: false }),
  ])
  const byId = new Map(rows.map((row) => [row.id, row]))
  assert.equal(byId.get("init")?.canDelete, false)
  assert.equal(byId.get("init")?.canEdit, true)
  assert.equal(byId.get("flash-ok")?.canDelete, true)
  assert.equal(byId.get("flash-ok")?.canEdit, true)
  assert.equal(byId.get("flash-bad")?.canDelete, true)
  assert.equal(byId.get("flash-bad")?.canEdit, false)
  assert.equal(byId.get(WORKSPACE_ROW_ID)?.canDelete, false)
  assert.equal(byId.get(WORKSPACE_ROW_ID)?.canEdit, false)
})

test("needsOverwriteConfirm only when the workspace is dirty", () => {
  assert.equal(needsOverwriteConfirm(true), true)
  assert.equal(needsOverwriteConfirm(false), false)
})

test("shortSha keeps short values and truncates long ones to 8 lower-case chars", () => {
  assert.equal(shortSha("ABCDEF0123456789"), "abcdef01")
  assert.equal(shortSha("12345678"), "12345678")
  assert.equal(shortSha("abc"), "abc")
  assert.equal(shortSha(""), "")
})

test("formatSnapshotTime renders local YYYY-MM-DD HH:mm and rejects invalid input", () => {
  const ms = new Date(2026, 11, 23, 9, 5).getTime()
  assert.equal(formatSnapshotTime(ms), "2026-12-23 09:05")
  assert.equal(formatSnapshotTime(Number.NaN), "")
  assert.equal(formatSnapshotTime(Number.POSITIVE_INFINITY), "")
})

test("snapshotDisplayName distinguishes workspace, initial and flash rows", () => {
  assert.equal(snapshotDisplayName("workspace", undefined, labels), labels.workspaceLabel)
  assert.equal(snapshotDisplayName("initial", 1234, labels), labels.initialBadge)

  const createdAt = new Date(2026, 0, 2, 3, 4).getTime()
  assert.equal(
    snapshotDisplayName("flash", createdAt, labels),
    `${formatSnapshotTime(createdAt)} · ${labels.flashBadge}`
  )
  assert.equal(snapshotDisplayName("flash", undefined, labels), labels.flashBadge)
  assert.equal(snapshotDisplayName("flash", Number.NaN, labels), labels.flashBadge)
})

import assert from "node:assert/strict"
import test from "node:test"

import {
  buildSnapshotRows,
  formatSnapshotTime,
  needsOverwriteConfirm,
  snapshotDetailTitle,
  snapshotDisplayName,
  snapshotKindBadge,
  snapshotPrimaryLabel,
  snapshotSecondaryLabel,
  WORKSPACE_ROW_ID,
  type SnapshotKind,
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
  extractBadge: "Extract",
  flashBadge: "Flashed",
  manualBadge: "Manual",
  createSnapshot: "Create snapshot",
  createNamePlaceholder: "Snapshot name…",
  snapshotNameLabel: "Snapshot name",
  saveSnapshot: "Save",
  browserOnly: "Desktop only",
  invalidBadge: "Invalid",
  emptyHint: "No snapshots yet",
  noteLabel: "Note",
  notePlaceholder: "Optional note…",
  createdAtLabel: "Created",
  selectHint: "Select a row to inspect it",
  editThisVersion: "Edit from this version",
  backToWorkspace: "Back to workspace",
  deleteSnapshot: "Delete snapshot",
  deleteConfirmTitle: "Delete this snapshot?",
  deleteConfirmDesc: (name) => `This permanently removes ${name}.`,
  clearSnapshots: "Clear snapshots",
  clearConfirmTitle: "Clear all snapshots?",
  clearConfirmDesc: (count) => `This permanently removes ${count} snapshots.`,
  clearConfirm: "Clear",
  overwriteTitle: "Overwrite the current workspace?",
  overwriteDesc: "Unsaved changes in the workspace will be lost.",
  cancel: "Cancel",
  overwriteConfirm: "Overwrite workspace",
  confirmDelete: "Delete",
  currentViewingBadge: "Viewing",
}

function summary(
  overrides: Partial<SnapshotSummary> & { id: string; kind: SnapshotKind }
): SnapshotSummary {
  return {
    id: overrides.id,
    kind: overrides.kind,
    createdAt: overrides.createdAt ?? 0,
    note: overrides.note ?? "",
    model: overrides.model ?? "VBass",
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

test("sorts both sources by createdAt and id, workspace always last and unique", () => {
  const input = [
    summary({ id: "flash-b", kind: "flash", createdAt: 300 }),
    summary({ id: "flash-a", kind: "flash", createdAt: 100 }),
    summary({ id: "extract", kind: "extract", createdAt: 500 }),
    summary({ id: "flash-c", kind: "flash", createdAt: 100 }),
  ]
  const rows = buildSnapshotRows(input)
  assert.deepEqual(
    rows.map((row) => row.id),
    ["flash-a", "flash-c", "flash-b", "extract", WORKSPACE_ROW_ID]
  )
  assert.equal(rows.filter((row) => row.id === WORKSPACE_ROW_ID).length, 1)
  assert.equal(rows.at(-1)?.kind, "workspace")
})

test("does not mutate the input array and drops forged workspace ids", () => {
  const input = [
    summary({ id: "flash-a", kind: "flash", createdAt: 200 }),
    summary({ id: WORKSPACE_ROW_ID, kind: "flash", createdAt: 100 }),
    summary({ id: "extract", kind: "extract", createdAt: 100 }),
  ]
  const before = structuredClone(input)
  const rows = buildSnapshotRows(input)
  assert.deepEqual(input, before)
  assert.equal(rows.filter((row) => row.id === WORKSPACE_ROW_ID).length, 1)
  assert.equal(rows.at(-1)?.id, WORKSPACE_ROW_ID)
  assert.equal(rows.at(-1)?.kind, "workspace")
  assert.equal(rows[0]?.id, "extract")
})

test("row capabilities follow kind and validity", () => {
  const rows = buildSnapshotRows([
    summary({ id: "init", kind: "extract", valid: true }),
    summary({ id: "flash-ok", kind: "flash", valid: true }),
    summary({ id: "flash-bad", kind: "flash", valid: false }),
  ])
  const byId = new Map(rows.map((row) => [row.id, row]))
  assert.equal(byId.get("init")?.canDelete, true)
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


test("formatSnapshotTime renders local YYYY-MM-DD HH:mm and rejects invalid input", () => {
  const ms = new Date(2026, 11, 23, 9, 5).getTime()
  assert.equal(formatSnapshotTime(ms), "2026-12-23 09:05")
  assert.equal(formatSnapshotTime(Number.NaN), "")
  assert.equal(formatSnapshotTime(Number.POSITIVE_INFINITY), "")
})

test("snapshotDisplayName distinguishes workspace, extract and flash rows", () => {
  assert.equal(snapshotDisplayName("workspace", undefined, labels), labels.workspaceLabel)
  assert.equal(snapshotDisplayName("extract", 1234, labels), `${formatSnapshotTime(1234)} · ${labels.extractBadge}`)

  const createdAt = new Date(2026, 0, 2, 3, 4).getTime()
  assert.equal(
    snapshotDisplayName("flash", createdAt, labels),
    `${formatSnapshotTime(createdAt)} · ${labels.flashBadge}`
  )
  assert.equal(snapshotDisplayName("flash", undefined, labels), labels.flashBadge)
  assert.equal(snapshotDisplayName("flash", Number.NaN, labels), labels.flashBadge)
})

test("manual software snapshots carry their own kind, badge and name labels", () => {
  const createdAt = new Date(2026, 11, 30, 10, 20).getTime()
  const manual = summary({ id: "s-manual", kind: "manual", createdAt, note: "  低音增强  " })
  const rows = buildSnapshotRows([manual, summary({ id: "s-flash", kind: "flash", createdAt })])
  const manualRow = rows.find((row) => row.id === "s-manual")
  assert.equal(manualRow?.kind, "manual")
  assert.equal(manualRow?.canDelete, true)
  assert.equal(manualRow?.canEdit, true)

  assert.equal(snapshotKindBadge("manual", labels), labels.manualBadge)
  assert.equal(snapshotKindBadge("extract", labels), labels.extractBadge)
  assert.equal(snapshotKindBadge("flash", labels), labels.flashBadge)
  assert.equal(
    snapshotDisplayName("manual", createdAt, labels),
    `${formatSnapshotTime(createdAt)} · ${labels.manualBadge}`
  )

  assert.equal(snapshotPrimaryLabel("manual", createdAt, manual.note, labels), "低音增强")
  assert.equal(snapshotSecondaryLabel("manual", createdAt, manual.note), formatSnapshotTime(createdAt))
  assert.equal(snapshotDetailTitle("manual", createdAt, manual.note, labels), "低音增强")

  // Fallback when a manual snapshot's name was cleared via rename.
  assert.equal(snapshotPrimaryLabel("manual", createdAt, "  ", labels), formatSnapshotTime(createdAt))
  assert.equal(snapshotSecondaryLabel("manual", createdAt, ""), "")
  assert.equal(snapshotDetailTitle("manual", createdAt, "", labels), snapshotDisplayName("manual", createdAt, labels))

  // Extract/flash rows keep time primary and note secondary.
  assert.equal(snapshotPrimaryLabel("flash", createdAt, "note", labels), formatSnapshotTime(createdAt))
  assert.equal(snapshotSecondaryLabel("flash", createdAt, "note"), "note")
  assert.equal(snapshotDetailTitle("flash", createdAt, "note", labels), snapshotDisplayName("flash", createdAt, labels))
})

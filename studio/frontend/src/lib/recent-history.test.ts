import assert from "node:assert/strict"
import test from "node:test"

import type { SnapshotSummary } from "./snapshots.ts"
import {
  createRecentHistoryStore,
  directoryOfPath,
  normalizePathIdentity,
  recentItemKey,
  RECENT_HISTORY_STORAGE_KEY,
  RECENT_HISTORY_STORAGE_LIMIT,
  type RecentHistoryStorage,
} from "./recent-history.ts"

function summary(overrides: Partial<SnapshotSummary> & { id: string }): SnapshotSummary {
  return {
    id: overrides.id,
    kind: overrides.kind ?? "manual",
    createdAt: overrides.createdAt ?? 100,
    note: overrides.note ?? "",
    model: overrides.model ?? "MDZ-39-DB",
    valid: overrides.valid ?? true,
  }
}

function memoryStorage(initial?: string): RecentHistoryStorage & { value: string | null } {
  return {
    value: initial ?? null,
    getItem(key) {
      assert.equal(key, RECENT_HISTORY_STORAGE_KEY)
      return this.value
    },
    setItem(key, value) {
      assert.equal(key, RECENT_HISTORY_STORAGE_KEY)
      this.value = value
    },
  }
}

test("sorts mixed JSON and snapshots by last operation, not creation time", () => {
  const store = createRecentHistoryStore(memoryStorage())
  store.recordSnapshot(summary({ id: "s-old", createdAt: 1000, note: "old" }), "create", 1000)
  store.recordJson({ path: "C:\\work\\a.json", action: "open" }, 2000)
  store.recordSnapshot(summary({ id: "s-mid", createdAt: 1500 }), "create", 1500)
  // Opening the old snapshot now makes its last operation newer than every other item.
  store.recordSnapshot(summary({ id: "s-old", createdAt: 1000, note: "old" }), "open", 3000)

  assert.deepEqual(
    store.getItems().map((item) => (item.kind === "json" ? item.path : item.snapshotId)),
    ["s-old", "C:\\work\\a.json", "s-mid"]
  )
  assert.equal(store.getItems()[0]?.lastOperatedAt, 3000)
})

test("last operation on JSON (open vs save) controls order and action label", () => {
  const store = createRecentHistoryStore(memoryStorage())
  store.recordJson({ path: "C:\\work\\a.json", action: "open" }, 1000)
  store.recordJson({ path: "C:\\work\\b.json", action: "open" }, 2000)
  const firstAfterOpen = store.getItems()[0]
  assert.equal(firstAfterOpen?.kind === "json" ? firstAfterOpen.path : null, "C:\\work\\b.json")

  // Saving A later moves A above B and records the save operation.
  store.recordJson({ path: "C:\\work\\a.json", action: "save" }, 3000)
  assert.deepEqual(store.getItems(), [
    { kind: "json", path: "C:\\work\\a.json", lastAction: "save", lastOperatedAt: 3000 },
    { kind: "json", path: "C:\\work\\b.json", lastAction: "open", lastOperatedAt: 2000 },
  ])

  // Save-as to a new file adds B-new without rewriting A's operation.
  store.recordJson({ path: "C:\\work\\c.json", action: "save" }, 4000)
  assert.equal(store.getItems().length, 3)
  const firstAfterSave = store.getItems()[0]
  assert.equal(firstAfterSave?.kind === "json" ? firstAfterSave.lastAction : null, "save")
})

test("normalizes Windows path casing and separators without folding POSIX case", () => {
  assert.equal(normalizePathIdentity("C:/Work/A.json"), "c:\\work\\a.json")
  assert.notEqual(normalizePathIdentity("/home/user/A.json"), normalizePathIdentity("/home/user/a.json"))

  const store = createRecentHistoryStore(memoryStorage())
  store.recordJson({ path: "C:/Work/A.json", action: "open" }, 1000)
  store.recordJson({ path: "c:\\work\\a.json", action: "save" }, 2000)
  store.recordJson({ path: "/home/user/A.json", action: "open" }, 3000)
  store.recordJson({ path: "/home/user/a.json", action: "open" }, 3500)

  assert.equal(store.getItems().length, 3)
  const deduped = store.getItems().find((item) => item.kind === "json" && item.lastAction === "save")
  assert.equal(deduped?.kind === "json" && deduped.lastOperatedAt, 2000)
  assert.equal(recentItemKey({ kind: "json", path: "C:/Work/A.json", lastAction: "open", lastOperatedAt: 1 }), "json:c:\\work\\a.json")
})

test("deduplicates snapshots, updates metadata from library and prunes deleted snapshots", () => {
  const store = createRecentHistoryStore(memoryStorage())
  store.recordSnapshot(summary({ id: "s-1", note: "first", createdAt: 100 }), "open", 500)
  store.recordSnapshot(summary({ id: "s-1", note: "renamed", createdAt: 100 }), "rename", 600)
  store.recordSnapshot(summary({ id: "s-2", note: "second", createdAt: 550 }), "view", 550)
  store.recordJson({ path: "C:\\keep.json", action: "open" }, 550)

  assert.equal(store.getItems().length, 3)
  // Rename is a later operation than viewing s-2.
  const renamedFirst = store.getItems()[0]
  assert.equal(renamedFirst?.kind === "snapshot" ? renamedFirst.lastAction : null, "rename")

  store.reconcileSnapshots([
    summary({ id: "s-1", note: "renamed", kind: "flash", createdAt: 100, valid: false }),
  ])

  const snap = store.getItems().find((item) => item.kind === "snapshot")
  assert.equal(snap?.kind === "snapshot" && snap.snapshotId, "s-1")
  assert.equal(snap?.kind === "snapshot" && snap.snapshotKind, "flash")
  assert.equal(snap?.kind === "snapshot" && snap.valid, false)
  assert.equal(snap?.lastOperatedAt, 600)
  assert.ok(store.getItems().some((item) => item.kind === "json"))
})

test("persists, reloads, tolerates corrupted storage and caps the stored history", () => {
  const storage = memoryStorage()
  const store = createRecentHistoryStore(storage)
  for (let i = 0; i < RECENT_HISTORY_STORAGE_LIMIT + 10; i++) {
    store.recordJson({ path: `C:\\files\\${i}.json`, action: "open" }, 1000 + i)
  }
  const reloaded = createRecentHistoryStore(storage)
  assert.equal(reloaded.getItems().length, RECENT_HISTORY_STORAGE_LIMIT)
  const newest = reloaded.getItems()[0]
  assert.equal(newest?.kind === "json" ? newest.path : null, `C:\\files\\${RECENT_HISTORY_STORAGE_LIMIT + 9}.json`)

  const corrupt = createRecentHistoryStore(memoryStorage("{broken json"))
  assert.deepEqual(corrupt.getItems(), [])

  const dirty = createRecentHistoryStore(
    memoryStorage(JSON.stringify([null, { kind: "json" }, { kind: "json", path: " ", lastOperatedAt: 10 }]))
  )
  assert.deepEqual(dirty.getItems(), [])

  reloaded.clear()
  assert.deepEqual(createRecentHistoryStore(storage).getItems(), [])
})

test("removes individual entries and batches of deleted snapshots", () => {
  const store = createRecentHistoryStore(memoryStorage())
  store.recordJson({ path: "C:\\a.json", action: "open" }, 100)
  store.recordSnapshot(summary({ id: "s-1" }), "open", 200)
  store.recordSnapshot(summary({ id: "s-2" }), "open", 300)

  const a = store.getItems().find((item) => item.kind === "json")
  assert.ok(a)
  store.remove(recentItemKey(a!))
  assert.equal(store.getItems().length, 2)

  store.removeSnapshots(["s-1", "s-2"])
  assert.deepEqual(store.getItems(), [])
})

test("directory labels handle Windows roots and POSIX paths", () => {
  assert.equal(directoryOfPath("C:\\work\\a.json"), "C:\\work")
  assert.equal(directoryOfPath("C:\\a.json"), "C:\\")
  assert.equal(directoryOfPath("/home/user/a.json"), "/home/user")
  assert.equal(directoryOfPath("/a.json"), "/")
})

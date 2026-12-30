import type { SnapshotKind, SnapshotSummary } from "./snapshots"

export const RECENT_HISTORY_STORAGE_KEY = "misp-studio.recent-history.v1"
/** Maximum number of entries kept in local storage. */
export const RECENT_HISTORY_STORAGE_LIMIT = 30

export type RecentJsonAction = "open" | "save"
export type RecentSnapshotAction = "open" | "view" | "create" | "rename"

export interface RecentJsonItem {
  kind: "json"
  path: string
  lastAction: RecentJsonAction
  lastOperatedAt: number
}

export interface RecentSnapshotItem {
  kind: "snapshot"
  snapshotId: string
  note: string
  snapshotKind: SnapshotKind
  model: string
  createdAt: number
  valid: boolean
  lastAction: RecentSnapshotAction
  lastOperatedAt: number
}

export type RecentItem = RecentJsonItem | RecentSnapshotItem

export interface RecentHistoryStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
}

export function baseNameOfPath(path: string): string {
  return path.split(/[\\/]/).pop() || path
}

export function directoryOfPath(path: string): string {
  const index = Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/"))
  if (index < 0) return ""
  if (index === 0) return path.slice(0, 1)
  // Keep a Windows drive root's trailing separator ("C:\").
  if (/^[A-Za-z]:$/.test(path.slice(0, index))) return path.slice(0, index + 1)
  return path.slice(0, index)
}

/** Case-insensitive canonical identity for Windows paths, case-sensitive elsewhere. */
export function normalizePathIdentity(path: string): string {
  const trimmed = path.trim()
  if (/^[A-Za-z]:[\\/]/.test(trimmed) || trimmed.startsWith("\\\\")) {
    return trimmed.replace(/\//g, "\\").replace(/\\+$/, "").toLowerCase()
  }
  return trimmed
}

export function recentItemKey(item: RecentItem): string {
  return item.kind === "json"
    ? `json:${normalizePathIdentity(item.path)}`
    : `snapshot:${item.snapshotId}`
}

const JSON_ACTIONS = new Set<RecentJsonAction>(["open", "save"])
const SNAPSHOT_ACTIONS = new Set<RecentSnapshotAction>(["open", "view", "create", "rename"])
const SNAPSHOT_KINDS = new Set<SnapshotKind>(["extract", "flash", "manual"])

function validTimestamp(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0
}

/** Sort by last operation (never creation time) and deduplicate by resource identity. */
export function normalizeRecentItems(input: unknown): RecentItem[] {
  if (!Array.isArray(input)) return []
  const byKey = new Map<string, RecentItem>()

  for (const raw of input) {
    if (!raw || typeof raw !== "object") continue
    const value = raw as Record<string, unknown>
    let item: RecentItem | null = null

    if (value.kind === "json" && typeof value.path === "string" && value.path.trim() && validTimestamp(value.lastOperatedAt)) {
      item = {
        kind: "json",
        path: value.path.trim(),
        lastAction: JSON_ACTIONS.has(value.lastAction as RecentJsonAction)
          ? (value.lastAction as RecentJsonAction)
          : "open",
        lastOperatedAt: value.lastOperatedAt,
      }
    } else if (
      value.kind === "snapshot" &&
      typeof value.snapshotId === "string" &&
      value.snapshotId.trim() &&
      validTimestamp(value.lastOperatedAt)
    ) {
      item = {
        kind: "snapshot",
        snapshotId: value.snapshotId,
        note: typeof value.note === "string" ? value.note : "",
        snapshotKind: SNAPSHOT_KINDS.has(value.snapshotKind as SnapshotKind)
          ? (value.snapshotKind as SnapshotKind)
          : "manual",
        model: typeof value.model === "string" ? value.model : "",
        createdAt: validTimestamp(value.createdAt) ? value.createdAt : value.lastOperatedAt,
        valid: typeof value.valid === "boolean" ? value.valid : true,
        lastAction: SNAPSHOT_ACTIONS.has(value.lastAction as RecentSnapshotAction)
          ? (value.lastAction as RecentSnapshotAction)
          : "open",
        lastOperatedAt: value.lastOperatedAt,
      }
    }

    if (!item) continue
    const key = recentItemKey(item)
    const previous = byKey.get(key)
    if (!previous || item.lastOperatedAt >= previous.lastOperatedAt) byKey.set(key, item)
  }

  return [...byKey.values()]
    .sort((a, b) => {
      if (a.lastOperatedAt !== b.lastOperatedAt) return b.lastOperatedAt - a.lastOperatedAt
      const keyA = recentItemKey(a)
      const keyB = recentItemKey(b)
      return keyA < keyB ? -1 : keyA > keyB ? 1 : 0
    })
    .slice(0, RECENT_HISTORY_STORAGE_LIMIT)
}

export function parseRecentItems(raw: string | null): RecentItem[] {
  if (!raw) return []
  try {
    return normalizeRecentItems(JSON.parse(raw))
  } catch {
    return []
  }
}

export interface RecentJsonOperation {
  path: string
  action: RecentJsonAction
}

export function upsertRecentJson(items: RecentItem[], op: RecentJsonOperation, at: number): RecentItem[] {
  const path = op.path.trim()
  if (!path || !Number.isFinite(at)) return items
  const next: RecentJsonItem = {
    kind: "json",
    path,
    lastAction: op.action,
    lastOperatedAt: at,
  }
  const key = recentItemKey(next)
  return normalizeRecentItems([next, ...items.filter((item) => recentItemKey(item) !== key)])
}

export function upsertRecentSnapshot(
  items: RecentItem[],
  snapshot: SnapshotSummary,
  action: RecentSnapshotAction,
  at: number
): RecentItem[] {
  if (!snapshot.id || !Number.isFinite(at)) return items
  const next: RecentSnapshotItem = {
    kind: "snapshot",
    snapshotId: snapshot.id,
    note: typeof snapshot.note === "string" ? snapshot.note : "",
    snapshotKind: SNAPSHOT_KINDS.has(snapshot.kind) ? snapshot.kind : "manual",
    model: typeof snapshot.model === "string" ? snapshot.model : "",
    createdAt: validTimestamp(snapshot.createdAt) ? snapshot.createdAt : at,
    valid: Boolean(snapshot.valid),
    lastAction: action,
    lastOperatedAt: at,
  }
  const key = recentItemKey(next)
  return normalizeRecentItems([next, ...items.filter((item) => recentItemKey(item) !== key)])
}

/**
 * Refreshes snapshot labels/validity from the library and drops deleted snapshots.
 * Keeps the locally recorded last-operation timestamp and leaves JSON entries alone.
 */
export function reconcileRecentSnapshots(
  items: RecentItem[],
  snapshots: SnapshotSummary[]
): RecentItem[] {
  const byId = new Map(snapshots.map((snapshot) => [snapshot.id, snapshot]))
  const next: RecentItem[] = []
  for (const item of items) {
    if (item.kind === "json") {
      next.push(item)
      continue
    }
    const summary = byId.get(item.snapshotId)
    if (!summary) continue
    next.push({
      ...item,
      note: typeof summary.note === "string" ? summary.note : "",
      snapshotKind: SNAPSHOT_KINDS.has(summary.kind) ? summary.kind : item.snapshotKind,
      model: typeof summary.model === "string" ? summary.model : item.model,
      createdAt: validTimestamp(summary.createdAt) ? summary.createdAt : item.createdAt,
      valid: Boolean(summary.valid),
    })
  }
  return normalizeRecentItems(next)
}

function defaultStorage(): RecentHistoryStorage | null {
  try {
    return typeof window !== "undefined" ? window.localStorage : null
  } catch {
    return null
  }
}

/** Small external store shared by project/snapshot actions and the Home view. */
export function createRecentHistoryStore(storage: RecentHistoryStorage | null = defaultStorage()) {
  let initialRaw: string | null = null
  try {
    initialRaw = storage?.getItem(RECENT_HISTORY_STORAGE_KEY) ?? null
  } catch {
    initialRaw = null
  }
  let items = parseRecentItems(initialRaw)
  const listeners = new Set<() => void>()

  const commit = (next: RecentItem[], force = true) => {
    const normalized = normalizeRecentItems(next)
    if (!force && JSON.stringify(normalized) === JSON.stringify(items)) return
    items = normalized
    try {
      storage?.setItem(RECENT_HISTORY_STORAGE_KEY, JSON.stringify(items))
    } catch {
      // Storage may be unavailable or full; keep the in-memory list working.
    }
    for (const listener of listeners) listener()
  }

  return {
    getItems: () => items,
    subscribe: (listener: () => void) => {
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
    recordJson: (op: RecentJsonOperation, at: number = Date.now()) => {
      commit(upsertRecentJson(items, op, at))
    },
    recordSnapshot: (snapshot: SnapshotSummary, action: RecentSnapshotAction, at: number = Date.now()) => {
      commit(upsertRecentSnapshot(items, snapshot, action, at))
    },
    reconcileSnapshots: (snapshots: SnapshotSummary[]) => {
      commit(reconcileRecentSnapshots(items, snapshots), false)
    },
    remove: (key: string) => {
      commit(items.filter((item) => recentItemKey(item) !== key))
    },
    removeSnapshots: (snapshotIds: Iterable<string>) => {
      const ids = new Set(snapshotIds)
      if (ids.size === 0) return
      commit(items.filter((item) => item.kind !== "snapshot" || !ids.has(item.snapshotId)))
    },
    clear: () => {
      commit([])
    },
  }
}

export const recentHistoryStore = createRecentHistoryStore()

export const getRecentItemsSnapshot = recentHistoryStore.getItems
export const subscribeRecentItems = recentHistoryStore.subscribe

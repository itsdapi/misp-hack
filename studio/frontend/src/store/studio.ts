import { isMediaKind, validMedia } from "@/lib/media-effects"
import { create } from "zustand"
import { produce, type Draft } from "immer"

import { t, type LocalizedMessage } from "@/i18n"
import { getBackend } from "@/lib/backend"
import { createDemoProject } from "@/lib/demo"
import {
  emptyConnection,
  routeProbeResult,
  type HardwareConnection,
  type UsbDeviceCheck,
} from "@/lib/hardware"
import { canProbeConnection } from "@/lib/device-guard"
import { computeLayout, mergePositions } from "@/lib/layout"
import { resolveModificationMode } from "@/lib/mod-target"
import { editableBypassValue, resolveNodeConfig } from "@/lib/nodes"
import type { SnapshotSummary } from "@/lib/snapshots"
import type {
  BaselineKind,
  CompareMode,
  ConfigEntry,
  EqConfig,
  FlashSelection,
  HardwareDialogMode,
  HardwareTask,
  LastPreview,
  ModificationFocus,
  Point,
  PreviewPending,
  StudioDocument,
  UiState,
  ViewedSnapshot,
  UnsavedIntent,
  VBassConfig,
} from "@/lib/types"
import { clamp } from "@/lib/utils"
import { visibleModules, isUnverifiedKind, withModuleDefaults } from "@/lib/module-access"
import { validDynamics } from "@/lib/dynamics"
import { isValidVBassValue } from "@/lib/vbass"

const HISTORY_LIMIT = 100
const READY_TASK: LocalizedMessage = { key: "status.ready" }
const AUTO_USB_REFRESH_KEY = "misp-studio.auto-usb-refresh"
const PREVIEW_CONFIRM_KEY = "misp-studio.preview-confirm-required"
const UNVERIFIED_KEY = "misp-studio.unverified-modules"

function readUnverifiedModules() {
  try {
    return typeof window !== "undefined" && window.localStorage.getItem(UNVERIFIED_KEY) === "true"
  } catch {
    return false
  }
}

const EQ_BAND_LABEL_KEY = "misp-studio.eq-band-label"
const USER_GUIDE_SEEN_KEY = "misp-studio.user-guide-seen"

function readAutoUsbRefresh() {
  try {
    return typeof window === "undefined" || window.localStorage.getItem(AUTO_USB_REFRESH_KEY) !== "false"
  } catch {
    return true
  }
}

function readPreviewConfirmRequired() {
  try {
    return typeof window === "undefined" || window.localStorage.getItem(PREVIEW_CONFIRM_KEY) !== "false"
  } catch {
    return true
  }
}

function readEqBandLabel() {
  try {
    return typeof window === "undefined" || window.localStorage.getItem(EQ_BAND_LABEL_KEY) !== "false"
  } catch {
    return true
  }
}

function readUserGuideSeen() {
  try {
    return typeof window === "undefined" || window.localStorage.getItem(USER_GUIDE_SEEN_KEY) === "true"
  } catch {
    return false
  }
}

/** Structural equality for plain JSON values (config values / Documents). */
export function jsonEqual(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if (typeof a !== "object" || typeof b !== "object" || a === null || b === null) return false
  if (Array.isArray(a) || Array.isArray(b)) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false
    return a.every((item, index) => jsonEqual(item, b[index]))
  }
  const keysA = Object.keys(a as Record<string, unknown>)
  const keysB = Object.keys(b as Record<string, unknown>)
  if (keysA.length !== keysB.length) return false
  for (const key of keysA) {
    if (!Object.prototype.hasOwnProperty.call(b, key)) return false
    if (!jsonEqual((a as Record<string, unknown>)[key], (b as Record<string, unknown>)[key])) return false
  }
  return true
}

export interface LoadDocumentOptions {
  baselineKind: BaselineKind
  baseline?: StudioDocument
  sourcePath?: string | null
  projectPath?: string | null
  completedExtraction?: HardwareTask & { kind: "extract"; stage: "done" }
}

export interface StudioState {
  document: StudioDocument | null
  baseline: StudioDocument | null
  saved: StudioDocument | null
  baselineKind: BaselineKind | null
  /** Path of the imported source firmware stream (needed for save_stream). */
  sourcePath: string | null
  /** Path of the current user-selected .json project (Tauri only). */
  projectPath: string | null
  isDemo: boolean
  past: StudioDocument[]
  future: StudioDocument[]
  pending: StudioDocument | null
  ui: UiState
  lastPreview: LastPreview | null
  previewRunning: boolean
  previewPending: PreviewPending | null
  task: LocalizedMessage
  error: string | null
  unsavedIntent: UnsavedIntent | null
  connection: HardwareConnection
  usbDeviceCheck: UsbDeviceCheck | null
  usbCheckMode: "foreground" | "background" | null
  autoUsbRefresh: boolean
  /** Whether clicking Preview opens a confirmation popover first (default true). */
  previewConfirmRequired: boolean
  unverifiedModules: boolean
  setUnverifiedModules: (enabled: boolean) => void
  showEqBandLabel: boolean
  userGuideOpen: boolean
  userGuideSeen: boolean
  hardwareTask: HardwareTask | null
  flashSelection: FlashSelection | null
  snapshots: SnapshotSummary[]
  viewingSnapshot: ViewedSnapshot | null
  modificationFocus: ModificationFocus | null

  revealModification: (input: {
    nodeId: string
    configId: string
    modes: string[]
    field: string
    bandIndex: number | null
  }) => void
  loadDocument: (document: StudioDocument, options: LoadDocumentOptions) => void
  loadDemo: () => void
  closeProject: () => void

  renameProject: (name: string) => void
  undo: () => void
  redo: () => void
  beginEdit: () => void
  liveUpdateConfig: (configId: string, updater: (config: Draft<EqConfig>) => void) => void
  toggleModule: (id: string) => void
  editMedia: (id: string, field: string, value: number, live?: boolean) => void
  editDynamics: (id: string, update: (config: import("@/lib/dynamics").Dynamics) => void, live?: boolean) => void
  commitEdit: () => void
  cancelEdit: () => void
  applyConfigEdit: (configId: string, updater: (config: Draft<EqConfig>) => void) => void
  syncMode: (sourceMode: string, targetMode: string) => void
  resetNodeToInitial: (nodeId: string) => void
  resetAllToBaseline: () => void
  setVBassField: (configId: string, field: keyof VBassConfig, value: number) => void
  liveUpdateVBassField: (configId: string, field: keyof VBassConfig, value: number) => void

  setMode: (mode: string) => void
  setCompare: (compare: CompareMode) => void
  selectNode: (nodeId: string) => void
  selectBand: (index: number) => void
  setSplitRatio: (ratio: number, immediate?: boolean) => void
  setNodeRailWidth: (width: number, immediate?: boolean) => void
  setNodeRailCollapsed: (collapsed: boolean) => void
  setFlowCollapsed: (collapsed: boolean) => void
  updateNodePosition: (nodeId: string, position: Point) => void
  resetLayout: () => void
  setShowReference: (show: boolean) => void
  setModSheetOpen: (open: boolean) => void
  openHardwareDialog: (mode: Exclude<HardwareDialogMode, null>) => void
  closeHardwareDialog: () => void
  startPreview: (pending: PreviewPending) => void
  finishPreview: (preview: LastPreview) => void
  openUnsaved: (intent: UnsavedIntent) => void
  closeUnsaved: () => void

  markSaved: (document: StudioDocument, projectPath?: string | null) => void
  probeConnection: () => Promise<void>
  checkUsbDevice: (background?: boolean) => Promise<UsbDeviceCheck | null>
  setAutoUsbRefresh: (enabled: boolean) => void
  setPreviewConfirmRequired: (enabled: boolean) => void
  setShowEqBandLabel: (show: boolean) => void
  openUserGuide: () => void
  dismissUserGuide: () => void
  setHardwareTask: (task: HardwareTask | null) => void
  patchHardwareTask: (patch: Partial<HardwareTask>) => void
  setFlashSelection: (selection: FlashSelection | null) => void
  setSnapshots: (items: SnapshotSummary[]) => void
  setViewingSnapshot: (v: ViewedSnapshot | null) => void
  clearViewingSnapshot: () => void
  setSnapshotDrawerOpen: (open: boolean) => void
  replaceWorkspaceWithLoaded: (document: StudioDocument) => void
  setTask: (task: LocalizedMessage) => void
  setError: (error: string | null) => void
  clearError: () => void
}

export const NODE_RAIL_MIN_WIDTH = 140
export const NODE_RAIL_DEFAULT_WIDTH = 164
export const NODE_RAIL_MAX_WIDTH = 260
const UI_LAYOUT_KEY = "misp-studio.ui-layout"
const DEFAULT_LAYOUT = { splitRatio: 0.65, nodeRailWidth: NODE_RAIL_DEFAULT_WIDTH, nodeRailCollapsed: false, flowCollapsed: false }

function layoutOf({ splitRatio, nodeRailWidth, nodeRailCollapsed, flowCollapsed }: UiState) {
  return { splitRatio, nodeRailWidth, nodeRailCollapsed, flowCollapsed }
}

function readUiLayout() {
  try {
    if (typeof window === "undefined") return DEFAULT_LAYOUT
    const raw = window.localStorage.getItem(UI_LAYOUT_KEY)
    if (!raw) return DEFAULT_LAYOUT
    const value = JSON.parse(raw) as Record<string, unknown>
    return {
      splitRatio: typeof value.splitRatio === "number" && Number.isFinite(value.splitRatio) ? clamp(value.splitRatio, 0.3, 0.8) : DEFAULT_LAYOUT.splitRatio,
      nodeRailWidth: typeof value.nodeRailWidth === "number" && Number.isFinite(value.nodeRailWidth) ? clamp(value.nodeRailWidth, NODE_RAIL_MIN_WIDTH, NODE_RAIL_MAX_WIDTH) : DEFAULT_LAYOUT.nodeRailWidth,
      flowCollapsed: typeof value.flowCollapsed === "boolean" ? value.flowCollapsed : DEFAULT_LAYOUT.flowCollapsed,
      nodeRailCollapsed: typeof value.nodeRailCollapsed === "boolean" ? value.nodeRailCollapsed : DEFAULT_LAYOUT.nodeRailCollapsed,
    }
  } catch { return DEFAULT_LAYOUT }
}
let layoutWriteTimer: ReturnType<typeof setTimeout> | null = null
let queuedLayout: typeof DEFAULT_LAYOUT | null = null
function persistUiLayout(ui: UiState) {
  if (typeof window === "undefined") return
  if (layoutWriteTimer) clearTimeout(layoutWriteTimer)
  queuedLayout = layoutOf(ui)
  layoutWriteTimer = setTimeout(() => {
    layoutWriteTimer = null
    try {
      if (queuedLayout) window.localStorage.setItem(UI_LAYOUT_KEY, JSON.stringify(queuedLayout))
      queuedLayout = null
    } catch { /* storage may be unavailable in restricted environments */ }
  }, 180)
}
function persistUiLayoutNow(ui: UiState) {
  if (layoutWriteTimer) clearTimeout(layoutWriteTimer)
  layoutWriteTimer = null
  queuedLayout = layoutOf(ui)
  try { if (typeof window !== "undefined") window.localStorage.setItem(UI_LAYOUT_KEY, JSON.stringify(queuedLayout)) } catch { /* storage may be unavailable */ }
  queuedLayout = null
}
if (typeof window !== "undefined") window.addEventListener("pagehide", () => {
  if (layoutWriteTimer) clearTimeout(layoutWriteTimer)
  layoutWriteTimer = null
  try { if (queuedLayout) window.localStorage.setItem(UI_LAYOUT_KEY, JSON.stringify(queuedLayout)) } catch { /* storage may be unavailable */ }
  queuedLayout = null
})

const initialUi: UiState = {
  selectedNodeId: null,
  selectedBandIndex: 0,
  mode: "standard",
  compare: "B",
  ...readUiLayout(),
  nodePositions: {},
  showReference: true,
  modSheetOpen: false,
  snapshotDrawerOpen: false,
  hardwareDialog: null,
}

function pickInitialSelection(doc: StudioDocument, mode: string) {
  const editable = doc.topology.nodes.filter(
    (node) => resolveNodeConfig(doc, node, mode).config !== null
  )
  const eqFirst = editable.find((node) => resolveNodeConfig(doc, node, mode).kind === "eq")
  return (eqFirst ?? editable[0] ?? doc.topology.nodes[0])?.id ?? null
}

function candidateModeSafe(doc: StudioDocument, mode: string) {
  return doc.modes.includes(mode) ? mode : doc.modes[0]
}

function loadedState(source: StudioDocument, options: LoadDocumentOptions, currentUi: UiState) {
  const document = withModuleDefaults(source)
  const mode = candidateModeSafe(document, "standard")
  const positions = computeLayout(document)
  return {
    document,
    baseline: options.baseline && options.baseline !== source ? withModuleDefaults(options.baseline) : document,
    saved: document,
    baselineKind: options.baselineKind,
    sourcePath: options.sourcePath ?? null,
    projectPath: options.projectPath ?? null,
    isDemo: options.baselineKind === "demo",
    past: [] as StudioDocument[],
    future: [] as StudioDocument[],
    pending: null as StudioDocument | null,
    lastPreview: null as LastPreview | null,
    previewRunning: false,
    previewPending: null as PreviewPending | null,
    task: READY_TASK,
    error: null as string | null,
    unsavedIntent: null as UnsavedIntent | null,
    ui: {
      ...initialUi,
      ...layoutOf(currentUi),
      mode,
      selectedNodeId: pickInitialSelection(document, mode),
      selectedBandIndex: 0,
      nodePositions: positions,
      hardwareDialog: options.completedExtraction ? "extract" as const : null,
    },
    hardwareTask: options.completedExtraction ?? null,
    flashSelection: null as FlashSelection | null,
    snapshots: [] as SnapshotSummary[],
    viewingSnapshot: null as ViewedSnapshot | null,
    modificationFocus: null as ModificationFocus | null,
  }
}

export const useStudioStore = create<StudioState>()((set, get) => ({
  document: null,
  baseline: null,
  saved: null,
  baselineKind: null,
  sourcePath: null,
  projectPath: null,
  isDemo: false,
  past: [],
  future: [],
  pending: null,
  ui: { ...initialUi },
  lastPreview: null,
  previewRunning: false,
  previewPending: null,
  task: READY_TASK,
  error: null,
  unsavedIntent: null,
  connection: emptyConnection(getBackend().runtime === "browser" ? "browser" : "idle"),
  usbDeviceCheck: null,
  usbCheckMode: null,
  autoUsbRefresh: readAutoUsbRefresh(),
  previewConfirmRequired: readPreviewConfirmRequired(),
  unverifiedModules: readUnverifiedModules(),
  showEqBandLabel: readEqBandLabel(),
  userGuideOpen: false,
  userGuideSeen: readUserGuideSeen(),
  hardwareTask: null,
  flashSelection: null,
  snapshots: [],
  viewingSnapshot: null,
  modificationFocus: null,

  revealModification: (input) => {
    const state = get()
    const doc = state.document
    if (!doc) return
    const node = doc.topology.nodes.find((item) => item.id === input.nodeId)
    if (!node) return
    const entry = doc.configs[input.configId]
    const mode = resolveModificationMode(doc, input.nodeId, input.configId, input.modes, state.ui.mode)
    const modeChanged = mode !== state.ui.mode
    const needsUnverified = isUnverifiedKind(entry?.kind) && !state.unverifiedModules

    let selectedBandIndex =
      state.ui.selectedNodeId === input.nodeId ? state.ui.selectedBandIndex : 0
    if (input.bandIndex !== null && Number.isFinite(input.bandIndex)) {
      selectedBandIndex = Math.max(0, Math.round(input.bandIndex))
    }
    if (entry?.kind === "eq") {
      selectedBandIndex = Math.min(Math.max(0, entry.value.bands.length - 1), selectedBandIndex)
    }

    const last = state.lastPreview
    set({
      viewingSnapshot: null,
      unverifiedModules: needsUnverified ? true : state.unverifiedModules,
      modificationFocus: {
        kind: entry?.kind ?? "",
        nodeId: input.nodeId,
        configId: input.configId,
        field: input.field,
        bandIndex: input.bandIndex,
        nonce: (state.modificationFocus?.nonce ?? 0) + 1,
      },
      lastPreview: modeChanged && last && !last.stale ? { ...last, stale: true, staleReason: null } : last,
      ui: {
        ...state.ui,
        mode,
        compare: "B",
        selectedNodeId: input.nodeId,
        selectedBandIndex,
        modSheetOpen: false,
      },
    })
  },

  loadDocument: (document, options) => {
    set({ ...loadedState(document, options, get().ui), snapshots: get().snapshots })
  },

  loadDemo: () => {
    const { document, baseline } = createDemoProject()
    set({ ...loadedState(document, { baselineKind: "demo", baseline }, get().ui), snapshots: get().snapshots })
  },

  closeProject: () => {
    set({
      document: null,
      baseline: null,
      saved: null,
      baselineKind: null,
      sourcePath: null,
      projectPath: null,
      isDemo: false,
      past: [],
      future: [],
      pending: null,
      ui: { ...initialUi, ...layoutOf(get().ui) },
      lastPreview: null,
      previewRunning: false,
      previewPending: null,
      task: READY_TASK,
      error: null,
      unsavedIntent: null,
      hardwareTask: null,
      flashSelection: null,
      viewingSnapshot: null,
      modificationFocus: null,
    })
  },

  renameProject: (name) => {
    const trimmed = name.trim()
    const state = get()
    if (!state.document || state.viewingSnapshot || !trimmed) return
    const base = state.pending ?? state.document
    const next = produce(base, (draft) => {
      draft.name = trimmed
    })
    if (next === base) return
    set({
      document: next,
      pending: null,
      past: [...state.past, base].slice(-HISTORY_LIMIT),
      future: [],
    })
  },

  undo: () => {
    const state = get()
    if (!state.document || state.viewingSnapshot || state.pending || state.past.length === 0) return
    const previous = state.past[state.past.length - 1]
    set({
      document: previous,
      past: state.past.slice(0, -1),
      future: [state.document, ...state.future].slice(0, HISTORY_LIMIT),
    })
  },

  redo: () => {
    const state = get()
    if (!state.document || state.viewingSnapshot || state.pending || state.future.length === 0) return
    const next = state.future[0]
    set({
      document: next,
      past: [...state.past, state.document].slice(-HISTORY_LIMIT),
      future: state.future.slice(1),
    })
  },

  beginEdit: () => {
    const state = get()
    if (!state.document || state.viewingSnapshot || state.ui.compare === "A" || state.pending) return
    set({ pending: state.document })
  },

  liveUpdateConfig: (configId, updater) => {
    const state = get()
    if (!state.document || state.viewingSnapshot || state.ui.compare === "A") return
    if (!state.document.configs[configId]) return
    const base = state.pending ?? state.document
    const next = produce(base, (draft) => {
      const entry = draft.configs[configId]
      if (entry && entry.kind === "eq") updater(entry.value)
    })
    if (next === base) return
    set({ document: next, pending: base })
  },

  toggleModule: (id) => {
    const state = get()
    const entry = state.document?.configs[id]
    if (!entry) return
    const bypass = editableBypassValue(entry.value)
    // Only an explicit 0/1 may be toggled; missing or non-binary values are preserved as-is.
    if (bypass === null) return
    const next = 1 - bypass
    if (entry.kind === "eq") {
      if (!state.document || state.viewingSnapshot || state.ui.compare === "A") return
      const current = state.document
      const updated = produce(current, (draft) => {
        const target = draft.configs[id]
        if (target?.kind === "eq") target.value.is_bypass = next
      })
      if (updated === current) return
      if (state.pending) set({ document: updated, future: [] })
      else {
        set({
          document: updated,
          pending: null,
          past: [...state.past, current].slice(-HISTORY_LIMIT),
          future: [],
        })
      }
      return
    }
    if (entry.kind === "vbass") state.setVBassField(id, "is_bypass", next)
    else if (entry.kind === "mdrc" || entry.kind === "dynamic_eq") {
      state.editDynamics(id, config => { config.is_bypass = next })
    } else if (isMediaKind(entry.kind)) state.editMedia(id, "is_bypass", next)
  },

  editMedia: (id, field, value, live = false) => {
    const state = get()
    if (!state.document || state.viewingSnapshot || state.ui.compare === "A") return
    const current = state.document
    const entry = current.configs[id]
    if (!entry || !isMediaKind(entry.kind) || !Object.hasOwn(entry.value, field)) return
    const kind = entry.kind
    const updated = { ...entry.value, [field]: value }
    if (!validMedia(entry.kind, updated)) return
    const next = (entry.value as Record<string, number>)[field] === value ? current : produce(current, draft => {
      draft.configs[id] = { kind, value: updated }
    })
    if (live) set({ document: next, pending: state.pending ?? current })
    else if (next !== current) {
      // During an open gesture, fold non-live edits into its pre-drag undo snapshot.
      if (state.pending) set({ document: next, future: [] })
      else set({ document: next, pending: null, past: [...state.past, current].slice(-HISTORY_LIMIT), future: [] })
    }
  },

  editDynamics: (id, update, live = false) => {
    const state = get()
    if (!state.document || state.viewingSnapshot || state.ui.compare === "A") return
    const current = state.document
    const next = produce(current, (draft) => {
      const entry = draft.configs[id]
      if (entry?.kind === "dynamic_eq" || entry?.kind === "mdrc") update(entry.value)
    })
    const entry = next.configs[id]
    if (!entry || (entry.kind !== "mdrc" && entry.kind !== "dynamic_eq") || !validDynamics(entry.kind, entry.value)) return
    if (live) set({ document: next, pending: state.pending ?? current })
    else if (next !== current) {
      if (state.pending) set({ document: next, future: [] })
      else set({ document: next, pending: null, past: [...state.past, current].slice(-HISTORY_LIMIT), future: [] })
    }
  },

  commitEdit: () => {
    const state = get()
    if (!state.pending) return
    if (state.document && state.document !== state.pending) {
      set({
        past: [...state.past, state.pending].slice(-HISTORY_LIMIT),
        future: [],
        pending: null,
      })
    } else {
      set({ pending: null })
    }
  },

  cancelEdit: () => {
    const state = get()
    if (!state.pending) return
    set({ document: state.pending, pending: null })
  },

  applyConfigEdit: (configId, updater) => {
    const state = get()
    if (!state.document || state.viewingSnapshot || state.ui.compare === "A") return
    if (!state.document.configs[configId]) return
    const base = state.pending ?? state.document
    const next = produce(base, (draft) => {
      const entry = draft.configs[configId]
      if (entry && entry.kind === "eq") updater(entry.value)
    })
    if (next === base) return
    set({
      document: next,
      pending: null,
      past: [...state.past, base].slice(-HISTORY_LIMIT),
      future: [],
    })
  },

  syncMode: (sourceMode, targetMode) => {
    const state = get()
    const doc = state.document
    if (!doc || state.viewingSnapshot || state.ui.compare === "A") return
    if (
      sourceMode === targetMode ||
      !doc.modes.includes(sourceMode) ||
      !doc.modes.includes(targetMode)
    ) return
    const copies = new Map<string, string>()
    const conflicts = new Set<string>()
    for (const node of doc.topology.nodes) {
      const srcId = node.config[sourceMode]
      const dstId = node.config[targetMode]
      if (!srcId || !dstId || srcId === dstId) continue
      const src = doc.configs[srcId]
      const dst = doc.configs[dstId]
      if (!src || !dst || src.kind !== dst.kind) continue
      const existing = copies.get(dstId)
      if (existing && existing !== srcId) {
        conflicts.add(dstId)
        continue
      }
      copies.set(dstId, srcId)
    }
    for (const dstId of conflicts) copies.delete(dstId)
    if (copies.size === 0) return
    const next = produce(doc, (draft) => {
      for (const [dstId, srcId] of copies) {
        const src = doc.configs[srcId]
        const dst = draft.configs[dstId]
        if (!src || !dst || src.kind !== dst.kind || jsonEqual(dst.value, src.value)) continue
        draft.configs[dstId] = JSON.parse(JSON.stringify(src)) as ConfigEntry
      }
    })
    if (next === doc) return
    if (state.pending) set({ document: next, future: [] })
    else {
      set({
        document: next,
        pending: null,
        past: [...state.past, doc].slice(-HISTORY_LIMIT),
        future: [],
      })
    }
  },

  resetNodeToInitial: (nodeId) => {
    const state = get()
    const doc = state.document
    const baseline = state.baseline
    if (!doc || !baseline || state.viewingSnapshot || state.pending || state.ui.compare === "A") return
    const node = doc.topology.nodes.find((item) => item.id === nodeId)
    const baseNode = baseline.topology.nodes.find((item) => item.id === nodeId)
    if (!node || !baseNode) {
      state.setError(t("eq.resetInitialInvalid"))
      return
    }
    const cids = [
      ...new Set(
        Object.values(node.config).filter((cid): cid is string => typeof cid === "string" && cid.length > 0)
      ),
    ]
    if (cids.length === 0 || cids.some(cid => !visibleModules(doc, state.unverifiedModules).configs[cid])) return
    // All-or-nothing precheck: never partially restore a node when any referenced config
    // is missing or incompatible with the session baseline.
    for (const cid of cids) {
      const curEntry = doc.configs[cid]
      const baseEntry = baseline.configs[cid]
      const kindOk = curEntry && baseEntry && curEntry.kind === baseEntry.kind
      const eqLenOk =
        kindOk && curEntry.kind === "eq" && baseEntry?.kind === "eq"
          ? curEntry.value.bands.length === baseEntry.value.bands.length
          : true
      if (!kindOk || !eqLenOk) {
        state.setError(t("eq.resetInitialInvalid"))
        return
      }
    }
    const next = produce(doc, (draft) => {
      for (const cid of cids) {
        const target = draft.configs[cid]
        const baseEntry = baseline.configs[cid]
        if (!target || !baseEntry) continue
        if (!jsonEqual(target.value, baseEntry.value)) {
          target.value = JSON.parse(JSON.stringify(baseEntry.value)) as typeof target.value
        }
      }
    })
    if (next === doc) return
    set({
      document: next,
      pending: null,
      past: [...state.past, doc].slice(-HISTORY_LIMIT),
      future: [],
      error: null,
    })
  },

  resetAllToBaseline: () => {
    const state = get()
    const doc = state.document
    const baseline = state.baseline
    if (!doc || !baseline || state.viewingSnapshot || state.pending || state.ui.compare === "A") return
    const next = produce(doc, (draft) => {
      for (const [cid, baseEntry] of Object.entries(visibleModules(baseline, state.unverifiedModules).configs)) {
        const target = draft.configs[cid]
        if (!target || target.kind !== baseEntry.kind) continue
        target.value = JSON.parse(JSON.stringify(baseEntry.value)) as typeof target.value
      }
    })
    if (next === doc) return
    set({
      document: next,
      past: [...state.past, doc].slice(-HISTORY_LIMIT),
      future: [],
    })
  },

  setVBassField: (configId, field, value) => {
    const state = get()
    const doc = state.document
    if (!state.unverifiedModules || !doc || state.viewingSnapshot || state.ui.compare === "A") return
    const entry = doc.configs[configId]
    if (!entry || entry.kind !== "vbass" || !isValidVBassValue(field, value)) return
    if (entry.value[field] === value) return
    const next = produce(doc, (draft) => {
      const target = draft.configs[configId]
      if (target && target.kind === "vbass") target.value[field] = value
    })
    if (state.pending) set({ document: next, future: [] })
    else set({ document: next, past: [...state.past, doc].slice(-HISTORY_LIMIT), future: [] })
  },

  liveUpdateVBassField: (configId, field, value) => {
    const state = get()
    if (!state.unverifiedModules || !state.document || state.viewingSnapshot || state.ui.compare === "A" || !isValidVBassValue(field, value)) return
    const currentEntry = state.document.configs[configId]
    if (!currentEntry || currentEntry.kind !== "vbass" || currentEntry.value[field] === value) return
    const base = state.pending ?? state.document
    const entry = base.configs[configId]
    if (!entry || entry.kind !== "vbass") return
    const next = produce(base, (draft) => {
      const target = draft.configs[configId]
      if (target?.kind === "vbass") target.value[field] = value
    })
    set(next === base ? { document: base, pending: null } : { document: next, pending: base })
  },

  setMode: (mode) => {
    const state = get()
    if (!state.document || !state.document.modes.includes(mode)) return
    const last = state.lastPreview
    set({
      ui: { ...state.ui, mode },
      lastPreview:
        last && !last.stale
          ? { ...last, stale: true, staleReason: null }
          : last,
    })
  },

  setCompare: (compare) => {
    set((state) => ({ ui: { ...state.ui, compare } }))
  },

  selectNode: (nodeId) => {
    const state = get()
    if (!state.document) return
    const node = state.document.topology.nodes.find((item) => item.id === nodeId)
    if (!node) return
    if (state.ui.selectedNodeId === nodeId) return
    set({
      ui: {
        ...state.ui,
        selectedNodeId: nodeId,
        selectedBandIndex: 0,
      },
    })
  },

  selectBand: (index) => {
    const state = get()
    const doc = state.document
    if (!doc || !state.ui.selectedNodeId) return
    const node = doc.topology.nodes.find((item) => item.id === state.ui.selectedNodeId)
    if (!node) return
    const view = resolveNodeConfig(doc, node, state.ui.mode)
    if (view.kind !== "eq" || !view.config) return
    const clamped = clamp(Math.round(index), 0, Math.max(0, view.config.bands.length - 1))
    set({ ui: { ...state.ui, selectedBandIndex: clamped } })
  },

  setSplitRatio: (ratio, immediate = false) => {
    set((state) => {
      const ui = { ...state.ui, splitRatio: clamp(ratio, 0.3, 0.8) }
      if (immediate) persistUiLayoutNow(ui); else persistUiLayout(ui)
      return { ui }
    })
  },

  setNodeRailWidth: (width, immediate = false) => set((state) => {
    const ui = { ...state.ui, nodeRailWidth: clamp(width, NODE_RAIL_MIN_WIDTH, NODE_RAIL_MAX_WIDTH) }
    if (immediate) persistUiLayoutNow(ui); else persistUiLayout(ui)
    return { ui }
  }),

  setNodeRailCollapsed: (collapsed) => set((state) => {
    const ui = { ...state.ui, nodeRailCollapsed: collapsed }
    persistUiLayoutNow(ui)
    return { ui }
  }),

  setFlowCollapsed: (collapsed) => set((state) => {
    const ui = { ...state.ui, flowCollapsed: collapsed }
    persistUiLayoutNow(ui)
    return { ui }
  }),

  updateNodePosition: (nodeId, position) => {
    const state = get()
    if (!state.document) return
    if (!Number.isFinite(position.x) || !Number.isFinite(position.y)) return
    set({
      ui: {
        ...state.ui,
        nodePositions: {
          ...state.ui.nodePositions,
          [nodeId]: { x: Math.round(position.x), y: Math.round(position.y) },
        },
      },
    })
  },

  resetLayout: () => {
    const state = get()
    if (!state.document) return
    set({
      ui: {
        ...state.ui,
        nodePositions: computeLayout(state.document),
      },
    })
  },

  setShowReference: (show) => {
    set((state) => ({ ui: { ...state.ui, showReference: show } }))
  },

  setModSheetOpen: (open) => {
    set((state) => ({ ui: { ...state.ui, modSheetOpen: open } }))
  },

  openHardwareDialog: (mode) => {
    set((state) => ({ ui: { ...state.ui, hardwareDialog: mode } }))
  },

  closeHardwareDialog: () => {
    set((state) => ({ ui: { ...state.ui, hardwareDialog: null } }))
  },

  startPreview: (pending) => {
    set({
      previewRunning: true,
      previewPending: pending,
      lastPreview: null,
      task: { key: "preview.task.submitting" },
    })
  },

  finishPreview: (preview) => {
    const state = get()
    const stale = state.ui.mode !== preview.mode
    const task: LocalizedMessage =
      preview.status === "applied"
        ? { key: "preview.task.applied" }
        : preview.status === "partial"
          ? { key: "preview.task.partial" }
          : preview.status === "noop"
            ? { key: "preview.task.noop" }
            : { key: "preview.task.failed" }
    set({
      previewRunning: false,
      previewPending: null,
      lastPreview: {
        ...preview,
        stale,
        staleReason: null,
      },
      task,
    })
  },


  openUnsaved: (intent) => {
    set({ unsavedIntent: intent })
  },

  closeUnsaved: () => {
    set({ unsavedIntent: null })
  },

  markSaved: (document, projectPath) => {
    set((state) => ({
      saved: document,
      projectPath: projectPath === undefined ? state.projectPath : projectPath,
      task: { key: "store.savedJson" },
      error: null,
      unsavedIntent: null,
    }))
  },

  probeConnection: async () => {
    const state = get()
    if (
      !canProbeConnection({
        connectionPhase: state.connection.phase,
        previewRunning: state.previewRunning,
        hardwareTask: state.hardwareTask,
      })
    ) {
      return
    }
    const backend = getBackend()
    if (backend.runtime === "browser") {
      set({ connection: emptyConnection("browser") })
      return
    }
    set({ connection: emptyConnection("probing") })
    const response = await backend.request<unknown>("probe_speaker", {})
    if (!response.ok) {
      set({
        connection: {
          phase: "error",
          ports: [],
          info: null,
          error: response.error ?? t("store.error.probeFailed"),
        },
      })
      return
    }
    set({ connection: routeProbeResult(response.data) })
  },

  checkUsbDevice: async (background = false) => {
    const backend = getBackend()
    const canCheck = (state: StudioState) => canProbeConnection({
      connectionPhase: state.connection.phase,
      previewRunning: state.previewRunning,
      hardwareTask: state.hardwareTask,
    })
    const state = get()
    if (backend.runtime !== "tauri" || state.usbCheckMode || !canCheck(state)) return null

    set({ usbCheckMode: background ? "background" : "foreground" })
    try {
      const response = await backend.request<UsbDeviceCheck>("check_device", { background })
      if (!canCheck(get())) return null
      const result: UsbDeviceCheck = response.ok && response.data
        ? response.data
        : { state: "error", error: response.error ?? t("store.error.probeFailed") }
      set({ usbDeviceCheck: result })
      return result
    } finally {
      set({ usbCheckMode: null })
    }
  },

  setAutoUsbRefresh: (enabled) => {
    set({ autoUsbRefresh: enabled })
    try {
      if (typeof window !== "undefined") window.localStorage.setItem(AUTO_USB_REFRESH_KEY, String(enabled))
    } catch {
      // The setting still applies in this session if storage is unavailable.
    }
  },

  setPreviewConfirmRequired: (enabled) => {
    set({ previewConfirmRequired: enabled })
    try {
      if (typeof window !== "undefined") window.localStorage.setItem(PREVIEW_CONFIRM_KEY, String(enabled))
    } catch {
      // The preference still applies to this session if storage is unavailable.
    }
  },

  setUnverifiedModules: (enabled) => {
    const state = get()
    if (state.unverifiedModules === enabled) return
    state.commitEdit()
    set({ unverifiedModules: enabled })
    try {
      if (typeof window !== "undefined") window.localStorage.setItem(UNVERIFIED_KEY, String(enabled))
    } catch {
      // The preference still applies to this session.
    }
  },

  setShowEqBandLabel: (show) => {
    set({ showEqBandLabel: show })
    try {
      if (typeof window !== "undefined") window.localStorage.setItem(EQ_BAND_LABEL_KEY, String(show))
    } catch {
      // The setting still applies in this session if storage is unavailable.
    }
  },

  openUserGuide: () => {
    set({ userGuideOpen: true })
  },

  dismissUserGuide: () => {
    try {
      if (typeof window !== "undefined") window.localStorage.setItem(USER_GUIDE_SEEN_KEY, "true")
    } catch {
      // The dialog still stays dismissed for this session if storage is unavailable.
    }
    set({ userGuideOpen: false, userGuideSeen: true })
  },

  setHardwareTask: (task) => {
    set({ hardwareTask: task })
  },

  patchHardwareTask: (patch) => {
    const current = get().hardwareTask
    if (!current) return
    set({ hardwareTask: { ...current, ...patch } })
  },

  setFlashSelection: (flashSelection) => {
    set({ flashSelection })
  },

  setSnapshots: (items) => {
    set({ snapshots: items })
  },

  setViewingSnapshot: (v) => {
    if (v) v = { ...v, document: withModuleDefaults(v.document) }
    set((state) => {
      let selectedNodeId = state.ui.selectedNodeId
      if (v) {
        const exists = v.document.topology.nodes.some((n) => n.id === selectedNodeId)
        if (!exists) selectedNodeId = pickInitialSelection(v.document, state.ui.mode)
      }
      return {
        viewingSnapshot: v,
        ui: selectedNodeId !== state.ui.selectedNodeId ? { ...state.ui, selectedNodeId } : state.ui,
      }
    })
  },

  clearViewingSnapshot: () => {
    set({ viewingSnapshot: null })
  },

  setSnapshotDrawerOpen: (open) => {
    set((state) => ({ ui: { ...state.ui, snapshotDrawerOpen: open } }))
  },

  replaceWorkspaceWithLoaded: (document) => {
    const prev = get()
    const prevDoc = prev.document
    const base = loadedState(document, { baselineKind: "snapshot" }, prev.ui)
    const selectedStillValid =
      prev.ui.selectedNodeId &&
      document.topology.nodes.some((n) => n.id === prev.ui.selectedNodeId)
    set({
      ...base,
      snapshots: prev.snapshots,
      viewingSnapshot: null,
      // Keep previous workspace reachable via a single Ctrl+Z.
      past: prevDoc ? [...prev.past, prevDoc].slice(-HISTORY_LIMIT) : prev.past,
      future: [],
      ui: {
        ...base.ui,
        mode: candidateModeSafe(document, prev.ui.mode),
        selectedNodeId: selectedStillValid ? prev.ui.selectedNodeId : base.ui.selectedNodeId,
        nodePositions: prev.ui.nodePositions,
      },
    })
  },

  setTask: (task) => set({ task }),

  setError: (error) => set({ error, task: error ? READY_TASK : get().task }),

  clearError: () => {
    if (get().error !== null) set({ error: null })
  },
}))

/* ---------- Selectors (pure helpers used with useStudioStore) ---------- */

let dirtyMemo: { doc: StudioDocument; saved: StudioDocument; value: boolean } | null = null

export function selectIsDirty(state: StudioState) {
  if (!state.document || !state.saved) return false
  if (dirtyMemo && dirtyMemo.doc === state.document && dirtyMemo.saved === state.saved) {
    return dirtyMemo.value
  }
  // Value semantics: restoring every config back to the saved values clears dirty
  // even when Immer produced new object references.
  const value = !jsonEqual(state.document, state.saved)
  dirtyMemo = { doc: state.document, saved: state.saved, value }
  return value
}

export function selectCanUndo(state: StudioState) {
  return !state.viewingSnapshot && state.past.length > 0 && state.document !== null
}

export function selectCanRedo(state: StudioState) {
  return !state.viewingSnapshot && state.future.length > 0 && state.document !== null
}

export function selectDisplayedDocument(state: StudioState): StudioDocument | null {
  const doc = state.viewingSnapshot?.document ?? state.document
  return doc && visibleModules(doc, state.unverifiedModules)
}

export function selectDisplayedBaseline(state: StudioState): StudioDocument | null {
  const doc = state.viewingSnapshot?.document ?? state.baseline
  return doc && visibleModules(doc, state.unverifiedModules)
}

export function selectMergedPositions(state: StudioState): Record<string, Point> {
  if (!state.document) return {}
  return mergePositions(state.document, state.ui.nodePositions)
}

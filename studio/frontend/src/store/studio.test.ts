import assert from "node:assert/strict"
import test from "node:test"

import type { EqConfig, StudioDocument, VBassConfig } from "@/lib/types"
import { tauriBackend } from "@/lib/backend/tauri"
import { projectModules } from "@/lib/module-access"
import { resetEqToFlat } from "@/lib/eq"
import stock from "@/lib/demo-stock.json"
import { createDemoProject } from "@/lib/demo"
import { diffDocuments } from "@/lib/diff"
import { validateDocument } from "@/lib/validate"
import {
  selectCanUndo,
  selectDisplayedBaseline,
  selectDisplayedDocument,
  selectIsDirty,
  useStudioStore,
} from "./studio.ts"

function makeBands(offset = 0): EqConfig["bands"] {
  return Array.from({ length: 12 }, (_, index) => ({
    freq: 100 + index * 100,
    gain_db: offset,
    q: 0.7,
    iir_type: 2,
  }))
}

function makeEq(globalGain = 0, gainOffset = 0): EqConfig {
  return { global_gain: globalGain, bands: makeBands(gainOffset) }
}

function makeVBass(isBypass = 1, ratio = 35): VBassConfig {
  return { is_bypass: isBypass, ratio, boost: 0, fc: 50, keep_low_freq: 1 }
}

function makeDoc(sourceSeed = "a", name = "stock"): StudioDocument {
  const sha = sourceSeed.repeat(64).slice(0, 64)
  const doc: StudioDocument = {
    format: "misp-studio",
    version: 2,
    name,
    device: { model: "Xiaomi Sound Party (MDZ-39-DB)", sourceSha256: sha },
    modes: ["standard", "bass"],
    topology: {
      nodes: [
        { id: "n-shared", type: "EQ77Media", protocolName: "EQ77Media", config: { standard: "eq-sh", bass: "eq-sh" } },
        { id: "n-split", type: "EQ75Media", protocolName: "EQ75Media", config: { standard: "eq-s", bass: "eq-b" } },
        { id: "n-vb", type: "VBassMedia", protocolName: "VBassMedia", config: { standard: "vb-sh", bass: "vb-sh" } },
        { id: "n-ro", type: "Gain3Media", protocolName: "Gain3Media", config: {} },
      ],
      edges: [{ source: "n-ro", target: "n-split" }],
    },
    configs: {
      "eq-sh": { kind: "eq", value: makeEq(1, 0.5) },
      "eq-s": { kind: "eq", value: makeEq(2, 1) },
      "eq-b": { kind: "eq", value: makeEq(-2, -1) },
      "vb-sh": { kind: "vbass", value: makeVBass(1, 35) },
    },
  }
  const check = validateDocument(JSON.parse(JSON.stringify(doc)))
  assert.equal(check.ok, true, check.ok ? "" : check.error)
  return check.ok ? check.document : doc
}

function cloneDoc(doc: StudioDocument): StudioDocument {
  return JSON.parse(JSON.stringify(doc)) as StudioDocument
}

function loadFirmwareDoc(doc: StudioDocument) {
  useStudioStore.getState().loadDocument(cloneDoc(doc), {
    baselineKind: "firmware",
    baseline: cloneDoc(doc),
    sourcePath: "C:\\fw\\stream.bin",
  })
}

function eqValueOf(state = useStudioStore.getState(), cid: string): EqConfig {
  const entry = state.document?.configs[cid]
  assert.equal(entry?.kind, "eq")
  return (entry as { kind: "eq"; value: EqConfig }).value
}

function vbValueOf(cid: string): VBassConfig {
  const entry = useStudioStore.getState().document?.configs[cid]
  assert.equal(entry?.kind, "vbass")
  return (entry as { kind: "vbass"; value: VBassConfig }).value
}

test("store no longer exposes view-only bypass state", () => {
  const state = useStudioStore.getState()
  assert.equal("toggleBypass" in state, false)
  assert.equal("bypassed" in state.ui, false)
})

test("flatten uses stock EQ0 for the selected config, is idempotent and undoable", () => {
  loadFirmwareDoc(makeDoc())
  const state = useStudioStore.getState
  const before = state().document!
  state().applyConfigEdit("eq-s", resetEqToFlat)
  const flat = state().document!
  assert.deepEqual(eqValueOf(state(), "eq-s"), stock.configs["eq-737b-62-0"].value)
  assert.equal(flat.configs["eq-b"], before.configs["eq-b"])
  state().applyConfigEdit("eq-s", resetEqToFlat)
  assert.equal(state().document, flat)
  state().undo()
  assert.equal(state().document, before)
  state().redo()
  assert.equal(state().document, flat)
})

test("split EQ node resets all mode configs in one undoable operation without touching topology", () => {
  const base = makeDoc()
  loadFirmwareDoc(base)

  const s0 = useStudioStore.getState()
  s0.applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 9
    draft.bands[3].freq = 3333
  })
  s0.applyConfigEdit("eq-b", (draft) => {
    draft.global_gain = -9
    draft.bands[4].gain_db = 7.5
  })

  const edited = useStudioStore.getState().document!
  const pastBefore = useStudioStore.getState().past.length
  useStudioStore.getState().resetNodeToInitial("n-split")

  const after = useStudioStore.getState()
  assert.equal(after.past.length, pastBefore + 1, "exactly one history record pushed")
  assert.equal(after.future.length, 0)
  assert.deepEqual(eqValueOf(after, "eq-s"), base.configs["eq-s"].kind === "eq" ? base.configs["eq-s"].value : null)
  assert.deepEqual(eqValueOf(after, "eq-b"), base.configs["eq-b"].kind === "eq" ? base.configs["eq-b"].value : null)
  assert.deepEqual(after.document!.topology, base.topology, "topology and node.config refs unchanged")

  useStudioStore.getState().undo()
  assert.equal(useStudioStore.getState().document, edited, "single Ctrl+Z returns to pre-reset document reference")

  // Redo then a fresh edit clears redo stack.
  useStudioStore.getState().redo()
  assert.equal(eqValueOf(useStudioStore.getState(), "eq-s").global_gain, 2)
  useStudioStore.getState().applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 5
  })
  assert.equal(useStudioStore.getState().future.length, 0)
})

test("shared EQ and VBass configs restore entire value including real is_bypass", context => {
  useStudioStore.getState().setUnverifiedModules(true)
  context.after(() => useStudioStore.getState().setUnverifiedModules(false))
  const base = makeDoc()
  loadFirmwareDoc(base)
  const s = useStudioStore.getState()
  s.applyConfigEdit("eq-sh", (draft) => {
    draft.global_gain = 12
    draft.bands[0].iir_type = 4
    draft.bands[0].q = 3
  })
  useStudioStore.getState().setVBassField("vb-sh", "is_bypass", 0)
  useStudioStore.getState().setVBassField("vb-sh", "ratio", 88)

  useStudioStore.getState().resetNodeToInitial("n-shared")
  useStudioStore.getState().resetNodeToInitial("n-vb")

  const state = useStudioStore.getState()
  assert.deepEqual(eqValueOf(state, "eq-sh"), (base.configs["eq-sh"] as { kind: "eq"; value: EqConfig }).value)
  assert.deepEqual(vbValueOf("vb-sh"), makeVBass(1, 35), "real is_bypass and ratio restored to initial firmware values")
})

test("VBass live knob drag can return to baseline without leaving an edit", context => {
  useStudioStore.getState().setUnverifiedModules(true)
  context.after(() => useStudioStore.getState().setUnverifiedModules(false))
  loadFirmwareDoc(makeDoc())
  const store = useStudioStore.getState()
  store.beginEdit()
  store.liveUpdateVBassField("vb-sh", "fc", 120)
  assert.equal(vbValueOf("vb-sh").fc, 120)
  store.liveUpdateVBassField("vb-sh", "fc", 50)
  assert.equal(vbValueOf("vb-sh").fc, 50)
  assert.equal(useStudioStore.getState().pending, null)
  assert.equal(selectCanUndo(useStudioStore.getState()), false)
  assert.equal(selectIsDirty(useStudioStore.getState()), false)
})

test("VBass live updates commit as one undo and reject invalid bounds", context => {
  useStudioStore.getState().setUnverifiedModules(true)
  context.after(() => useStudioStore.getState().setUnverifiedModules(false))
  loadFirmwareDoc(makeDoc())
  const store = useStudioStore.getState()
  store.beginEdit()
  store.liveUpdateVBassField("vb-sh", "fc", 70)
  store.liveUpdateVBassField("vb-sh", "fc", 110)
  store.liveUpdateVBassField("vb-sh", "fc", 301)
  assert.equal(vbValueOf("vb-sh").fc, 110)
  useStudioStore.getState().commitEdit()
  assert.equal(selectCanUndo(useStudioStore.getState()), true)
  useStudioStore.getState().undo()
  assert.equal(vbValueOf("vb-sh").fc, 50)
})

test("no-op reset keeps same reference, keeps redo stack and keeps isDirty clean", () => {
  const base = makeDoc()
  loadFirmwareDoc(base)

  // Make an edit, undo it so redo exists and document === saved.
  useStudioStore.getState().applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 8
  })
  assert.equal(selectIsDirty(useStudioStore.getState()), true)
  useStudioStore.getState().undo()
  assert.equal(selectIsDirty(useStudioStore.getState()), false)

  const pastLen = useStudioStore.getState().past.length
  const futureLen = useStudioStore.getState().future.length
  const docBefore = useStudioStore.getState().document
  useStudioStore.getState().resetNodeToInitial("n-split")
  const after = useStudioStore.getState()
  assert.equal(after.document, docBefore)
  assert.equal(after.past.length, pastLen)
  assert.equal(after.future.length, futureLen, "redo stack preserved on no-op")

  // Value-level dirty check: edit then reset back to baseline values without undoing reference chain.
  useStudioStore.getState().applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 8
  })
  assert.equal(selectIsDirty(useStudioStore.getState()), true)
  useStudioStore.getState().resetNodeToInitial("n-split")
  assert.notEqual(useStudioStore.getState().document, useStudioStore.getState().saved)
  assert.equal(selectIsDirty(useStudioStore.getState()), false, "equal values to saved means not dirty")
})

test("reset is disabled during A comparison and mid-drag pending edits", () => {
  const base = makeDoc()
  loadFirmwareDoc(base)
  useStudioStore.getState().applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 6
  })
  useStudioStore.getState().setCompare("A")
  const docAtA = useStudioStore.getState().document
  useStudioStore.getState().resetNodeToInitial("n-split")
  assert.equal(useStudioStore.getState().document, docAtA, "A view is read-only")

  useStudioStore.getState().setCompare("B")
  useStudioStore.getState().beginEdit()
  useStudioStore.getState().liveUpdateConfig("eq-s", (draft) => {
    draft.global_gain = 7
  })
  const pendingDoc = useStudioStore.getState().document
  useStudioStore.getState().resetNodeToInitial("n-split")
  assert.equal(useStudioStore.getState().document, pendingDoc, "pending drag blocks reset")
  useStudioStore.getState().cancelEdit()
})

test("incompatible baseline rejects the entire node reset without partial writes", () => {
  const doc = makeDoc()
  const badBaseline = cloneDoc(doc)
  // Remove one of the two mode configs from baseline to simulate broken baseline.
  delete badBaseline.configs["eq-b"]
  useStudioStore.getState().loadDocument(cloneDoc(doc), {
    baselineKind: "snapshot",
    baseline: badBaseline,
  })
  useStudioStore.getState().applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 15
  })

  const beforeDoc = useStudioStore.getState().document
  const pastLen = useStudioStore.getState().past.length
  useStudioStore.getState().resetNodeToInitial("n-split")
  const after = useStudioStore.getState()
  assert.equal(after.document, beforeDoc, "no partial write to eq-s either")
  assert.equal(after.past.length, pastLen)
  assert.notEqual(after.error, null, "explains failure via store error")
})

test("shared USB status coalesces overlapping checks and skips active extraction", async (context) => {
  const windowDescriptor = Object.getOwnPropertyDescriptor(globalThis, "window")
  Object.defineProperty(globalThis, "window", { configurable: true, value: { __TAURI_INTERNALS__: {} } })
  const initial = useStudioStore.getState()
  context.after(() => {
    if (windowDescriptor) Object.defineProperty(globalThis, "window", windowDescriptor)
    else Reflect.deleteProperty(globalThis, "window")
    useStudioStore.setState(initial)
  })
  const response = { ok: true, data: { state: "normal-shared", busid: "2-8" } }
  const request = context.mock.method(tauriBackend, "request", async () => response)

  const first = initial.checkUsbDevice(true)
  assert.equal(await initial.checkUsbDevice(), null)
  assert.deepEqual(await first, response.data)
  assert.deepEqual(useStudioStore.getState().usbDeviceCheck, response.data)
  assert.equal(request.mock.callCount(), 1)

  initial.setHardwareTask({
    kind: "extract",
    stage: "running",
    jobPath: "job.json",
    lines: [],
    message: "",
    error: null,
    warnings: [],
  })
  assert.equal(await initial.checkUsbDevice(true), null)
  assert.equal(request.mock.callCount(), 1)
  assert.deepEqual(useStudioStore.getState().usbDeviceCheck, response.data)
})

test("loading an extracted firmware keeps its completed task and log visible", () => {
  const doc = makeDoc()
  const store = useStudioStore.getState()
  const completedExtraction = {
    kind: "extract",
    stage: "done",
    jobPath: "job.json",
    lines: ["Reading flash (1/2)", "Reading flash (2/2)", "Flash reads match."],
    message: "Firmware saved",
    error: null,
    warnings: [],
  } as const

  store.loadDocument(doc, {
    baselineKind: "firmware",
    completedExtraction: { ...completedExtraction, lines: [...completedExtraction.lines], warnings: [] },
  })
  assert.equal(useStudioStore.getState().ui.hardwareDialog, "extract")
  assert.deepEqual(useStudioStore.getState().hardwareTask, completedExtraction)

  store.loadDocument(doc, { baselineKind: "firmware" })
  assert.equal(useStudioStore.getState().ui.hardwareDialog, null)
  assert.equal(useStudioStore.getState().hardwareTask, null)
})

test("baseline follows current session: F1 -> F2 or F1 -> JSON never leaks F1 initial values", () => {
  const f1 = makeDoc("a", "F1")
  const f2 = makeDoc("b", "F2")
  const f2EqB = f2.configs["eq-s"]
  assert.equal(f2EqB.kind, "eq")
  if (f2EqB.kind === "eq") f2EqB.value.global_gain = -4

  loadFirmwareDoc(f1)
  useStudioStore.getState().applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 20
  })
  // Import F2: initial firmware for current session must now be F2.
  loadFirmwareDoc(f2)
  useStudioStore.getState().applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 19
  })
  useStudioStore.getState().resetNodeToInitial("n-split")
  assert.equal(eqValueOf(useStudioStore.getState(), "eq-s").global_gain, -4, "restored F2 initial value, not F1")

  // Open a JSON snapshot: baseline becomes opened snapshot and reset matches it.
  const jsonDoc = cloneDoc(f2)
  jsonDoc.configs["eq-s"] = { kind: "eq", value: makeEq(6, 2) }
  useStudioStore.getState().loadDocument(jsonDoc, { baselineKind: "snapshot", baseline: cloneDoc(jsonDoc) })
  useStudioStore.getState().applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 1
  })
  useStudioStore.getState().resetNodeToInitial("n-split")
  assert.equal(eqValueOf(useStudioStore.getState(), "eq-s").global_gain, 6, "restored opened JSON baseline, consistent with A/B")
})

test("viewing a snapshot is read-only and does not touch workspace, then replace is single-undoable", context => {
  useStudioStore.getState().setUnverifiedModules(true)
  context.after(() => useStudioStore.getState().setUnverifiedModules(false))
  const ws = makeDoc("a", "Workspace")
  loadFirmwareDoc(ws)
  useStudioStore.getState().applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 12
  })
  const workspaceBeforeView = useStudioStore.getState().document
  assert.equal(selectIsDirty(useStudioStore.getState()), true)

  const snapDoc = cloneDoc(ws)
  snapDoc.configs["eq-s"] = { kind: "eq", value: makeEq(-3, -2) }
  useStudioStore.getState().setViewingSnapshot({
    meta: {
      id: "s-test-1",
      kind: "flash",
      createdAt: 1000,
      note: "V-old",
      model: ws.device.model,
      valid: true,
    },
    document: snapDoc,
  })

  const viewingState = useStudioStore.getState()
  assert.equal(viewingState.document, workspaceBeforeView, "workspace document untouched while viewing")
  assert.equal(selectDisplayedDocument(viewingState), snapDoc)
  assert.equal(selectDisplayedBaseline(viewingState), snapDoc)
  assert.equal(selectCanUndo(viewingState), false, "undo disabled while viewing history")

  viewingState.applyConfigEdit("eq-s", (draft) => {
    draft.global_gain = 99
  })
  viewingState.setVBassField("vb-sh", "ratio", 99)
  viewingState.resetNodeToInitial("n-split")
  viewingState.undo()
  assert.equal(useStudioStore.getState().document, workspaceBeforeView, "workspace preserved against silent edits")

  const cur = useStudioStore.getState()
  cur.replaceWorkspaceWithLoaded(snapDoc)
  const replaced = useStudioStore.getState()
  assert.equal(replaced.viewingSnapshot, null)
  assert.equal(replaced.document, snapDoc)
  assert.equal(selectIsDirty(replaced), false, "loaded snapshot workspace is clean")
  assert.equal(selectDisplayedDocument(replaced), snapDoc)

  replaced.undo()
  assert.equal(useStudioStore.getState().document, workspaceBeforeView, "Ctrl+Z recovers previous workspace")
})

test("hiding unverified controls preserves the full project, shared references and preview status", () => {
  const { baseline } = createDemoProject()
  loadFirmwareDoc(baseline)
  const state = useStudioStore.getState
  assert.equal(state().unverifiedModules, false)
  assert.deepEqual(projectModules(state().document!).configs, baseline.configs)
  const restricted = selectDisplayedDocument(state())!
  assert.equal(validateDocument(restricted).ok, true)
  for (const [id, entry] of Object.entries(baseline.configs)) {
    assert.deepEqual(restricted.configs[id], entry.kind === "vbass" ? undefined : entry)
  }
  const vb = baseline.topology.nodes.find(n => n.protocolName === "VBassMedia")!
  assert.deepEqual(restricted.topology.nodes.find(n => n.id === vb.id)?.config, {})
  const id = vb.config.standard
  const change = () => state().setVBassField(id, "ratio", 88)
  state().toggleModule(id)
  state().liveUpdateVBassField(id, "fc", 100)
  assert.equal(state().pending, null)
  change()
  assert.equal(selectIsDirty(state()), false)
  state().setUnverifiedModules(true)
  change()
  const edited = state().document!
  assert.equal(selectIsDirty(state()), true)
  state().finishPreview({
    mode: state().ui.mode, side: "B", at: Date.now(), stale: false, status: "applied",
    recordCount: 1, nodes: [], skipped: [], readonlyNodeCount: 0,
    batches: { total: 1, attempted: 1, applied: 1 }, error: null, warnings: [],
  })
  const submitted = projectModules(edited)
  state().setUnverifiedModules(false)
  assert.equal(state().lastPreview?.stale, false)
  assert.equal(selectDisplayedDocument(state())!.configs[id], undefined)
  const hidden = projectModules(state().document!)
  assert.deepEqual(hidden, submitted)
  assert.deepEqual(hidden.configs[id], edited.configs[id])
  assert.deepEqual(hidden.topology.nodes.find(n => n.id === vb.id)?.config, vb.config)
  assert.equal(state().document, edited)
  state().setUnverifiedModules(true)
  assert.equal(selectDisplayedDocument(state()), edited)
  state().setUnverifiedModules(false)
})

test("dynamics edits respect shared modes, history, A/B and curve validation", () => {
  useStudioStore.getState().setUnverifiedModules(false)
  const { baseline } = createDemoProject()
  loadFirmwareDoc(baseline)
  const state = useStudioStore.getState
  const node = baseline.topology.nodes.find(n => n.protocolName === "MDRC1Media")!
  const id = node.config.standard
  const update = (v: number) => state().editDynamics(id, config => {
    if ("way_num" in config) config.bands[1].thresholds[1].out = v
  }, true)
  update(120)
  update(110)
  state().commitEdit()
  const changes = () => diffDocuments(baseline, state().document!)
  assert.deepEqual(changes()[0].modes, ["standard", "bass"])
  assert.equal(changes()[0].rows[0].field, "dyn.thresholds.1.out")
  state().undo()
  assert.equal(changes().length, 0)
  state().redo()
  assert.equal(changes()[0].rows[0].after, 110)
  state().setCompare("A")
  update(90)
  assert.equal(changes()[0].rows[0].after, 110)
  state().setCompare("B")
  state().resetNodeToInitial(node.id)
  assert.equal(changes().length, 0)
  const invalid = cloneDoc(baseline)
  const entry = invalid.configs[id]
  assert.ok(entry.kind === "mdrc")
  entry.value.bands[0].thresholds[1].in = -1.6
  assert.equal(validateDocument(invalid).ok, false)
  const low = baseline.topology.nodes.find(n => n.protocolName === "DynamicMedia")!
  state().editDynamics(low.config.bass, config => {
    if ("n_section" in config) config.bands[0].fc = 113
  })
  assert.deepEqual(changes()[0].modes, ["bass"])
  assert.equal(validateDocument(state().document).ok, true)
})

// Emulate projects saved before dynamics and media controls were introduced.
function legacyProject() {
  const doc = cloneDoc(createDemoProject().baseline)
  for (const [id, entry] of Object.entries(doc.configs)) {
    if (entry.kind !== "eq" && entry.kind !== "vbass") delete doc.configs[id]
  }
  for (const node of doc.topology.nodes) {
    node.config = Object.fromEntries(Object.entries(node.config).filter(([, id]) => doc.configs[id]))
  }
  return doc
}

test("old snapshots expose current controls and persist only edited mode bindings", context => {
  const legacy = legacyProject()
  const state = useStudioStore.getState
  state().setUnverifiedModules(true)
  context.after(() => state().setUnverifiedModules(false))
  state().replaceWorkspaceWithLoaded(legacy)
  const output = () => JSON.parse(JSON.stringify(projectModules(state().document!))) as StudioDocument
  const low = state().document!.topology.nodes.find(n => n.protocolName === "DynamicMedia")!
  assert.equal(Object.keys(state().document!.configs).length, 20)
  assert.equal(selectIsDirty(state()), false)
  assert.deepEqual(output(), legacy)
  state().editDynamics(low.config.standard, value => {
    if ("n_section" in value) value.bands[0].fc = 123
  })
  const saved = output()
  assert.equal(validateDocument(saved).ok, true)
  assert.equal(Object.keys(saved.configs).length, 11)
  assert.equal(saved.configs[low.config.bass], undefined)
  state().undo()
  assert.deepEqual(output(), legacy)
  state().redo()
  state().resetNodeToInitial(low.id)
  assert.deepEqual(output(), legacy)
  state().replaceWorkspaceWithLoaded(saved)
  assert.deepEqual(output(), saved)
  assert.equal(Object.keys(state().document!.configs).length, 20)
})

test("shared media edits on older snapshots work by default and are reversible", context => {
  const state = useStudioStore.getState
  const legacy = legacyProject()
  state().replaceWorkspaceWithLoaded(legacy)
  context.after(() => state().setUnverifiedModules(false))
  const output = () => projectModules(state().document!)
  for (const [name, field, next] of [
    ["Gain3Media", "reverse_phase", 1], ["Gain4Media", "gain_db", -12],
    ["HarmonicMedia", "wet_gain", 75], ["StereoWide88E51", "intensity", 45],
    ["Vol_BtmMusic", "level_2", -44],
  ] as const) {
    const node = state().document!.topology.nodes.find(n => n.protocolName === name)!
    const id = node.config.standard
    assert.equal(node.config.bass, id)
    state().setUnverifiedModules(false)
    state().editMedia(id, field, 25000)
    assert.equal(output().configs[id], undefined)
    state().editMedia(id, field, next, true)
    state().commitEdit()
    assert.equal(Object.keys(output().configs).length, 11)
    assert.equal(validateDocument(output()).ok, true)
    state().undo()
    assert.equal(output().configs[id], undefined)
    state().redo()
    state().resetNodeToInitial(node.id)
    assert.equal(output().configs[id], undefined)
  }
})

test("revealModification switches context atomically to the changed parameter without editing history", () => {
  const state = useStudioStore.getState
  const doc = makeDoc()
  loadFirmwareDoc(doc)
  state().setMode("standard")
  state().setCompare("A")
  state().setModSheetOpen(true)
  const pastBefore = state().past.length
  const docBefore = state().document

  // "eq-b" belongs to the "bass" mode while UI is on "standard".
  state().revealModification({
    nodeId: "n-split",
    configId: "eq-b",
    modes: ["bass"],
    field: "gain_db",
    bandIndex: 4,
  })

  const next = state()
  assert.equal(next.ui.modSheetOpen, false)
  assert.equal(next.ui.mode, "bass")
  assert.equal(next.ui.compare, "B")
  assert.equal(next.ui.selectedNodeId, "n-split")
  assert.equal(next.ui.selectedBandIndex, 4)
  assert.equal(next.viewingSnapshot, null)
  assert.equal(next.modificationFocus?.kind, "eq")
  assert.equal(next.modificationFocus?.field, "gain_db")
  assert.equal(next.modificationFocus?.bandIndex, 4)
  assert.equal(next.modificationFocus?.nonce, 1)
  assert.equal(next.document, docBefore, "jump never edits the document")
  assert.equal(next.past.length, pastBefore, "jump creates no undo entry")

  // Consecutive jumps increment nonce even for the same row.
  state().revealModification({ nodeId: "n-split", configId: "eq-b", modes: ["bass"], field: "gain_db", bandIndex: 4 })
  assert.equal(state().modificationFocus?.nonce, 2)

  // Unverified module diff auto-enables module visibility so its control can be shown.
  const unverified = cloneDoc(doc)
  unverified.topology.nodes.push({ id: "n-gain", type: "Gain3Media", protocolName: "Gain3Media", config: { standard: "g-cfg" } })
  unverified.configs["g-cfg"] = { kind: "gain", value: { is_bypass: 1, reverse_phase: 0, gain_db: -3 } } as never
  state().loadDocument(unverified, { baselineKind: "firmware" })
  state().setUnverifiedModules(false)
  state().revealModification({
    nodeId: "n-gain",
    configId: "g-cfg",
    modes: ["standard"],
    field: "dyn.gain_db",
    bandIndex: null,
  })
  assert.equal(state().unverifiedModules, false)
  assert.equal(state().ui.selectedNodeId, "n-gain")
  assert.equal(state().modificationFocus?.kind, "gain")
  assert.equal(state().modificationFocus?.nonce, 1, "loading a document resets previous focus token")

  state().revealModification({
    nodeId: "n-vb", configId: "vb-sh", modes: ["standard"], field: "ratio", bandIndex: null,
  })
  assert.equal(state().unverifiedModules, true)
  state().setModSheetOpen(false)
  state().setUnverifiedModules(false)
})

test("rail and flow layout survive project changes and persist independently", context => {
  const state = useStudioStore.getState
  const originalUi = state().ui
  const host = globalThis as { window?: unknown }
  const previousWindow = host.window
  const values = new Map<string, string>()
  host.window = { localStorage: {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
  } }
  context.after(() => {
    if (previousWindow === undefined) delete host.window
    else host.window = previousWindow
    useStudioStore.setState({ ui: originalUi })
  })
  const check = (rail: boolean, flow: boolean) => {
    const expected = { nodeRailCollapsed: rail, flowCollapsed: flow, splitRatio: 0.7, nodeRailWidth: 188 }
    assert.deepEqual(JSON.parse(values.get("misp-studio.ui-layout")!), expected)
    for (const [key, value] of Object.entries(expected)) assert.equal(state().ui[key as keyof typeof expected], value)
  }
  state().loadDemo()
  state().setNodeRailWidth(188)
  state().setSplitRatio(0.7)
  state().setNodeRailCollapsed(true)
  state().setFlowCollapsed(true)
  check(true, true)
  state().closeProject()
  state().loadDocument(makeDoc(), { baselineKind: "firmware" })
  check(true, true)
  state().setNodeRailCollapsed(false)
  state().replaceWorkspaceWithLoaded(makeDoc())
  check(false, true)
  state().setFlowCollapsed(false)
  state().loadDemo()
  check(false, false)
})

test("preview confirmation setting defaults on, persists locally and survives project reload", context => {
  const state = useStudioStore.getState
  assert.equal(state().previewConfirmRequired, true)

  const values = new Map<string, string>()
  const previousWindow = (globalThis as { window?: unknown }).window
  ;(globalThis as { window?: unknown }).window = {
    localStorage: {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => { values.set(key, value) },
    },
  }
  context.after(() => {
    if (previousWindow === undefined) delete (globalThis as { window?: unknown }).window
    else (globalThis as { window?: unknown }).window = previousWindow
    state().setPreviewConfirmRequired(true)
  })

  state().loadDemo()
  const docBefore = state().document
  state().setPreviewConfirmRequired(false)
  assert.equal(state().previewConfirmRequired, false)
  assert.equal(values.get("misp-studio.preview-confirm-required"), "false")

  // Loading/closing projects must not reset the user's app preference.
  state().loadDocument(cloneDoc(makeDoc()), { baselineKind: "firmware" })
  assert.equal(state().previewConfirmRequired, false)
  assert.equal(docBefore !== state().document, true)

  state().setPreviewConfirmRequired(true)
  assert.equal(state().previewConfirmRequired, true)
  assert.equal(values.get("misp-studio.preview-confirm-required"), "true")
})

test("rail power toggles one module without selecting it and respects compare and missing bypass", context => {
  const state = useStudioStore.getState
  const baseline = createDemoProject().baseline
  state().replaceWorkspaceWithLoaded(baseline)
  state().setUnverifiedModules(true)
  context.after(() => state().setUnverifiedModules(false))
  const selected = state().ui.selectedNodeId
  for (const node of baseline.topology.nodes) {
    const id = node.config.standard
    if (!id) continue
    const before = state().document!
    const value = before.configs[id].value
    state().setCompare("A")
    state().toggleModule(id)
    assert.equal(state().document, before)
    state().setCompare("B")
    state().toggleModule(id)
    assert.equal(state().ui.selectedNodeId, selected)
    if ("is_bypass" in value) {
      assert.deepEqual(state().document!.configs[id].value, { ...value, is_bypass: 1 - value.is_bypass })
      state().undo()
    }
    assert.equal(state().document, before)
  }
})

test("rail power toggle during a live edit keeps drag values and folds into one undo", context => {
  const state = useStudioStore.getState
  const baseline = createDemoProject().baseline
  state().replaceWorkspaceWithLoaded(cloneDoc(baseline))
  state().setUnverifiedModules(true)
  context.after(() => state().setUnverifiedModules(false))

  const vbNode = baseline.topology.nodes.find((n) => n.protocolName === "VBassMedia")!
  const vbId = vbNode.config.standard
  const vbEntry = state().document!.configs[vbId]
  assert.equal(vbEntry.kind, "vbass")
  if (vbEntry.kind !== "vbass") return
  const baseRatio = vbEntry.value.ratio
  const nextRatio = baseRatio < 90 ? baseRatio + 7 : baseRatio - 7
  const baseBypass = vbEntry.value.is_bypass

  const pastBefore = state().past.length
  state().beginEdit()
  state().liveUpdateVBassField(vbId, "ratio", nextRatio)
  assert.notEqual(state().pending, null)
  state().toggleModule(vbId)

  let after = state().document!.configs[vbId]
  assert.equal(after.kind, "vbass")
  if (after.kind !== "vbass") return
  assert.equal(after.value.ratio, nextRatio, "toggle must not revert in-flight drag value")
  assert.equal(after.value.is_bypass, 1 - baseBypass, "VBass power toggles while pending")
  assert.notEqual(state().pending, null, "active drag transaction stays open")

  state().commitEdit()
  assert.equal(state().pending, null)
  assert.equal(state().past.length, pastBefore + 1, "drag + toggle share one undo entry")
  state().undo()
  after = state().document!.configs[vbId]
  if (after.kind !== "vbass") return
  assert.equal(after.value.ratio, baseRatio)
  assert.equal(after.value.is_bypass, baseBypass)

  // Dynamics non-live toggle during a pending curve edit preserves current live values.
  const dynNode = baseline.topology.nodes.find((n) => n.protocolName === "DynamicMedia")!
  const dynId = dynNode.config.standard
  const dynEntry = state().document!.configs[dynId]
  assert.equal(dynEntry.kind, "dynamic_eq")
  if (dynEntry.kind !== "dynamic_eq") return
  const baseFc = dynEntry.value.bands[0].fc
  const baseDynBypass = dynEntry.value.is_bypass

  state().beginEdit()
  state().editDynamics(dynId, (config) => {
    if ("n_section" in config) config.bands[0].fc = baseFc + 200
  }, true)
  state().editDynamics(dynId, (config) => {
    if ("is_bypass" in config) config.is_bypass = 1 - config.is_bypass
  })
  const editedDyn = state().document!.configs[dynId]
  assert.equal(editedDyn.kind, "dynamic_eq")
  if (editedDyn.kind !== "dynamic_eq") return
  assert.equal(editedDyn.value.bands[0].fc, baseFc + 200, "non-live edit during pending keeps current document values")
  assert.equal(editedDyn.value.is_bypass, 1 - baseDynBypass)
  state().commitEdit()
  state().undo()
  const undoneDyn = state().document!.configs[dynId]
  assert.equal(undoneDyn.kind === "dynamic_eq" ? undoneDyn.value.bands[0].fc : null, baseFc)
  assert.equal(undoneDyn.value && "is_bypass" in undoneDyn.value ? undoneDyn.value.is_bypass : null, baseDynBypass)
})

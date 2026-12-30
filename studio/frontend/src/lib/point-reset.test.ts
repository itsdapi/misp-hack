import assert from "node:assert/strict"
import test from "node:test"

import { createDemoProject } from "./demo"
import { validDynamics, type MDRC } from "./dynamics"
import { validateDocument } from "./validate"
import { useStudioStore } from "../store/studio"
import {
  crossoverBounds,
  resetCrossoverFrequency,
  resetDynamicEqBandPoint,
  resetDynamicEqRangeHandle,
  resetMdrcThresholdPoint,
} from "./point-reset.ts"

function makeMdrc(): MDRC {
  return {
    is_bypass: 0,
    way_num: 2,
    order: 2,
    low_freq: 500,
    high_freq: 2000,
    bands: Array.from({ length: 4 }, () => ({
      is_bypass: 0,
      input_gain_db: 0,
      output_gain_db: 0,
      max_knee_width: 5,
      attack_ms: 10,
      release_ms: 100,
      compress_attack_ms: 10,
      compress_release_ms: 100,
      rms_time: 1,
      detect_time: 1,
      thresholds: [
        { in: 0, out: 0 },
        { in: 40, out: 30 },
        { in: 80, out: 60 },
        { in: 120, out: 90 },
      ],
    })),
  }
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

test("Dynamic EQ band dot resets fc and gain_db without touching Q or other fields", () => {
  const base = { fc: 1000, gain_db: 2.5, q: 1.2 }
  const current = { fc: 2400, gain_db: -8.5, q: 3.4 }
  resetDynamicEqBandPoint(current, base)
  assert.deepEqual(current, { fc: 1000, gain_db: 2.5, q: 3.4 })

  const noBase = { fc: 2400, gain_db: -8.5 }
  resetDynamicEqBandPoint(noBase, null)
  assert.deepEqual(noBase, { fc: 2400, gain_db: -8.5 })
})

test("Dynamic EQ range diamond resets only range2", () => {
  const target = { range2: -14, fc: 800 }
  resetDynamicEqRangeHandle(target, { range2: -3 })
  assert.deepEqual(target, { range2: -3, fc: 800 })
})

test("MDRC point resets in/out directly from baseline values", () => {
  const baseline = makeMdrc()
  const current = clone(baseline)
  current.bands[0].thresholds[1] = { in: 52, out: 45 }
  assert.equal(validDynamics("mdrc", current), true)

  resetMdrcThresholdPoint(current, 0, 1, baseline)
  assert.deepEqual(current.bands[0].thresholds[1], baseline.bands[0].thresholds[1])
  assert.equal(validDynamics("mdrc", current), true)
  assert.deepEqual(current.bands[0].thresholds[3], { in: 120, out: 90 })

  // Missing baseline leaves the point unchanged.
  const withoutBase = clone(current)
  resetMdrcThresholdPoint(withoutBase, 0, 1, null)
  assert.deepEqual(withoutBase, current)
})

test("crossover handles reset to baseline within current way_num limits", () => {
  const base = makeMdrc()
  base.way_num = 3
  base.low_freq = 300
  base.high_freq = 3000

  const current = makeMdrc()
  current.way_num = 3
  current.low_freq = 1200
  current.high_freq = 4000
  resetCrossoverFrequency(current, "low_freq", base)
  resetCrossoverFrequency(current, "high_freq", base)
  assert.equal(current.low_freq, 300)
  assert.equal(current.high_freq, 3000)
  assert.equal(validDynamics("mdrc", current), true)

  assert.deepEqual(crossoverBounds(current, "low_freq"), [10, current.high_freq - 1])
  assert.deepEqual(crossoverBounds(current, "high_freq"), [current.low_freq + 1, 24000])

  const twoWay = makeMdrc()
  assert.deepEqual(crossoverBounds(twoWay, "low_freq"), [10, 24000])
})

test("graph point double-click resets commit as one undo step and leave read-only modes untouched", context => {
  const state = useStudioStore.getState
  state().setUnverifiedModules(true)
  context.after(() => useStudioStore.getState().setUnverifiedModules(false))

  const { baseline } = createDemoProject()
  const doc = clone(baseline)
  state().loadDocument(doc, {
    baselineKind: "firmware",
    baseline: clone(baseline),
    sourcePath: "C:\\fw\\stream.bin",
  })

  const node = baseline.topology.nodes.find((n) => n.protocolName === "DynamicEQMedia")!
  const id = node.config.standard
  const baseEntry = baseline.configs[id]
  assert.equal(baseEntry.kind, "dynamic_eq")
  if (baseEntry.kind !== "dynamic_eq") return
  const baseBand = baseEntry.value.bands[0]
  const baseRange = baseBand.range2
  const movedRange = baseRange > 15 ? baseRange - 10 : baseRange + 10

  // Simulate a drag commit (begin -> live -> commit).
  state().beginEdit()
  state().editDynamics(id, config => {
    if (!("n_section" in config)) return
    config.bands[0].fc = baseBand.fc + 350
    config.bands[0].gain_db = -7.5
    config.bands[0].range2 = movedRange
  }, true)
  state().commitEdit()

  assert.equal(state().pending, null)
  const pastBeforeReset = state().past.length
  assert.ok(pastBeforeReset > 0)

  // Range diamond double-click resets only range2 and adds one undo entry.
  state().editDynamics(id, config => {
    if ("n_section" in config) resetDynamicEqRangeHandle(config.bands[0], baseBand)
  })
  assert.equal(state().pending, null)
  assert.equal(state().past.length, pastBeforeReset + 1)
  let entry = state().document!.configs[id]
  assert.equal(entry.kind, "dynamic_eq")
  if (entry.kind !== "dynamic_eq") return
  assert.equal(entry.value.bands[0].range2, baseRange)
  assert.equal(entry.value.bands[0].fc, baseBand.fc + 350)

  // Band dot double-click resets fc/gain.
  state().editDynamics(id, config => {
    if ("n_section" in config) resetDynamicEqBandPoint(config.bands[0], baseBand)
  })
  assert.equal(state().past.length, pastBeforeReset + 2)
  entry = state().document!.configs[id]
  if (entry.kind !== "dynamic_eq") return
  assert.equal(entry.value.bands[0].fc, baseBand.fc)
  assert.equal(entry.value.bands[0].gain_db, baseBand.gain_db)

  // Single Ctrl+Z restores the pre-reset values.
  state().undo()
  entry = state().document!.configs[id]
  if (entry.kind !== "dynamic_eq") return
  assert.equal(entry.value.bands[0].fc, baseBand.fc + 350)

  // Compare A (baseline view) ignores point reset edits at store level.
  state().setCompare("A")
  state().editDynamics(id, config => {
    if ("n_section" in config) resetDynamicEqBandPoint(config.bands[0], baseBand)
  })
  const afterCompareAEdit = state().document!.configs[id]
  assert.equal(afterCompareAEdit.kind === "dynamic_eq" ? afterCompareAEdit.value.bands[0].fc : null, baseBand.fc + 350)
  state().setCompare("B")

  // MDRC threshold point double-click resets in/out and produces a valid document.
  const mdrcNode = baseline.topology.nodes.find((n) => n.protocolName === "MDRC1Media")!
  const mdrcId = mdrcNode.config.standard
  const mdrcBaseEntry = baseline.configs[mdrcId]
  assert.equal(mdrcBaseEntry.kind, "mdrc")
  if (mdrcBaseEntry.kind !== "mdrc") return
  const basePoint = mdrcBaseEntry.value.bands[0].thresholds[1]

  state().editDynamics(mdrcId, config => {
    if (!("way_num" in config)) return
    const points = config.bands[0].thresholds
    const prevIn = points[0].in
    // Move strictly between the previous neighbor and baseline in so neighbors stay in order.
    points[1].in = Number((prevIn + (basePoint.in - prevIn) / 2).toFixed(2))
    points[1].out = 77
  })
  const beforeMdrcResetPast = state().past.length
  state().editDynamics(mdrcId, config => {
    if ("way_num" in config) resetMdrcThresholdPoint(config, 0, 1, mdrcBaseEntry.value)
  })
  const afterMdrc = state().document!.configs[mdrcId]
  assert.equal(afterMdrc.kind, "mdrc")
  if (afterMdrc.kind !== "mdrc") return
  assert.deepEqual(afterMdrc.value.bands[0].thresholds[1], basePoint)
  assert.equal(state().past.length, beforeMdrcResetPast + 1)
  assert.equal(state().pending, null)
  assert.equal(validateDocument(state().document).ok, true)
})

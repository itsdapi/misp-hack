import assert from "node:assert/strict"
import test from "node:test"

import { validDynamics, type DynamicEQ, type Dynamics, type MDRC } from "./dynamics"
import { freqToNorm } from "./eq"
import { createDemoProject } from "./demo"
import { useStudioStore } from "../store/studio"
import { applyDynamicsDrag, createDynamicsDragOrigin } from "./dynamics-drag.ts"

const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T

function makeDeq(): DynamicEQ {
  return {
    is_bypass: 0,
    n_section: 4,
    bands: Array.from({ length: 4 }, (_, i) => ({
      bypass: 0,
      type: 2,
      fc: 200 + i * 800,
      gain_db: 1,
      q: 1,
      threshold: -40,
      range2: -10,
      attack_ms: 10,
      release_ms: 100,
      rms_time: 0.01,
    })),
  }
}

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
        { in: 10, out: 10 },
        { in: 40, out: 30 },
        { in: 80, out: 60 },
        { in: 120, out: 100 },
      ],
    })),
  }
}

test("Dynamic EQ dot drag is path-independent and tracks the cursor without runaway", () => {
  const base = makeDeq()
  assert.equal(validDynamics("dynamic_eq", base), true)
  const w = 600
  const h = 240
  const startX = 300
  const startY = 100
  const endX = 390
  const endY = 55

  // 1) One jump straight to destination.
  const jump = clone(base)
  const originA = createDynamicsDragOrigin(base, 1, 0, false, startX, startY)!
  applyDynamicsDrag(jump, originA, endX, endY, w, h)

  // 2) 40 tiny pointermove samples along the way to the exact same destination.
  const steps = clone(base)
  const originB = createDynamicsDragOrigin(base, 1, 0, false, startX, startY)!
  for (let k = 1; k <= 40; k++) {
    const t = k / 40
    applyDynamicsDrag(steps, originB, startX + (endX - startX) * t, startY + (endY - startY) * t, w, h)
  }

  assert.deepEqual(steps.bands[1], jump.bands[1], "20+ pointermove events must not accumulate delta")

  // 3) Screen-space point follows cursor displacement (log freq axis is linear in norm).
  const x = (freq: number) => freqToNorm(freq, 10, 24000) * w
  const movedScreenX = x(steps.bands[1].fc) - x(base.bands[1].fc)
  assert.ok(Math.abs(movedScreenX - (endX - startX)) < 3, `screen dx ${movedScreenX} should track cursor ${endX - startX}`)
  const movedScreenY = -(steps.bands[1].gain_db - base.bands[1].gain_db) * (h / 48)
  assert.ok(Math.abs(movedScreenY - (endY - startY)) < 0.1, `screen dy ${movedScreenY} should track cursor ${endY - startY}`)

  // Other bands untouched.
  assert.deepEqual(steps.bands[0], base.bands[0])
})

test("Dynamic EQ range diamond path-independent and only touches range2", () => {
  const base = makeDeq()
  const jump = clone(base)
  const steps = clone(base)
  const o1 = createDynamicsDragOrigin(base, 0, 0, true, 100, 100)!
  applyDynamicsDrag(jump, o1, 260, 155, 600, 200)
  const o2 = createDynamicsDragOrigin(base, 0, 0, true, 100, 100)!
  for (let k = 1; k <= 25; k++) {
    applyDynamicsDrag(steps, o2, 100 + 160 * (k / 25), 100 + 55 * (k / 25), 600, 200)
  }
  assert.equal(steps.bands[0].range2, jump.bands[0].range2)
  assert.equal(steps.bands[0].range2, Number((-10 - 55 * (48 / 200)).toFixed(2)))
  assert.equal(steps.bands[0].fc, base.bands[0].fc)
  assert.equal(steps.bands[0].gain_db, base.bands[0].gain_db)
})

test("MDRC threshold point drag is path-independent and respects neighbor limits", () => {
  const base = makeMdrc()
  assert.equal(validDynamics("mdrc", base), true)
  const w = 500
  const h = 250

  const jump = clone(base)
  applyDynamicsDrag(jump, createDynamicsDragOrigin(base, 0, 1, false, 200, 120)!, 265, 80, w, h)

  const steps = clone(base)
  const origin = createDynamicsDragOrigin(base, 0, 1, false, 200, 120)!
  for (let k = 1; k <= 30; k++) {
    applyDynamicsDrag(steps, origin, 200 + 65 * (k / 30), 120 - 40 * (k / 30), w, h)
  }
  assert.deepEqual(steps.bands[0].thresholds[1], jump.bands[0].thresholds[1])
  // Expected raw shift: dx = 65/500 -> in + 65/500*160 = +20.8; out + 40/250*160 = +25.6.
  assert.equal(steps.bands[0].thresholds[1].in, 40 + 20.8)
  assert.equal(steps.bands[0].thresholds[1].out, 30 + 25.6)

  // Drag far left and far down beyond neighbors: still monotonic and valid.
  const dragged = clone(base)
  const o = createDynamicsDragOrigin(base, 0, 1, false, 200, 120)!
  applyDynamicsDrag(dragged, o, -4000, 5000, w, h)
  assert.ok(dragged.bands[0].thresholds[1].in >= 10.01 && dragged.bands[0].thresholds[1].in <= 79.99)
  assert.equal(validDynamics("mdrc", dragged), true)

  applyDynamicsDrag(dragged, createDynamicsDragOrigin(base, 0, 1, false, 200, 120)!, 9000, -9000, w, h)
  assert.ok(dragged.bands[0].thresholds[1].in > 10 && dragged.bands[0].thresholds[1].in < 80)
  assert.equal(validDynamics("mdrc", dragged), true)
})

test("store live drag over many pointermove events commits one undo and does not run away", context => {
  const state = useStudioStore.getState
  state().setUnverifiedModules(true)
  context.after(() => useStudioStore.getState().setUnverifiedModules(false))

  const { baseline } = createDemoProject()
  state().loadDocument(clone(baseline), { baselineKind: "firmware", baseline: clone(baseline) })

  for (const protocol of ["DynamicMedia", "MDRC1Media"] as const) {
    const node = baseline.topology.nodes.find((n) => n.protocolName === protocol)!
    const id = node.config.standard
    const cfg = () => state().document!.configs[id].value as Dynamics
    const isEq = protocol === "DynamicMedia"
    const pointIdx = 1
    const bandIdx = isEq ? pointIdx : 0
    const startX = 320
    const startY = 140
    const w = 640
    const h = 240

    const pastBefore = state().past.length
    state().beginEdit()
    const origin = createDynamicsDragOrigin(cfg(), bandIdx, pointIdx, false, startX, startY)!
    const endX = startX + 48
    const endY = startY - 24
    for (let k = 1; k <= 50; k++) {
      const cx = startX + (endX - startX) * (k / 50)
      const cy = startY + (endY - startY) * (k / 50)
      state().editDynamics(id, (draft) => applyDynamicsDrag(draft, origin, cx, cy, w, h), true)
    }
    state().commitEdit()

    const after = cfg()
    assert.equal(validDynamics(isEq ? "dynamic_eq" : "mdrc", after), true)
    if (isEq) {
      const b0 = (after as DynamicEQ).bands[bandIdx]
      const bInit = (baseline.configs[id].value as DynamicEQ).bands[bandIdx]
      const dxPx = freqToNorm(b0.fc, 10, 24000) * w - freqToNorm(bInit.fc, 10, 24000) * w
      assert.ok(Math.abs(dxPx - (endX - startX)) < 4, `DEQ store dot screen dx ${dxPx} tracks cursor 48`)
    } else {
      const p = (after as MDRC).bands[0].thresholds[pointIdx]
      const pInit = (baseline.configs[id].value as MDRC).bands[0].thresholds[pointIdx]
      assert.equal(p.in, Number((pInit.in + (48 / w) * 160).toFixed(2)))
      assert.equal(p.out, Number((pInit.out + (24 / h) * 160).toFixed(2)))
    }

    assert.equal(state().past.length, pastBefore + 1, "whole drag commits as one undo entry")
    state().undo()
    assert.deepEqual(cfg(), isEq ? baseline.configs[id].value : baseline.configs[id].value)
  }
})

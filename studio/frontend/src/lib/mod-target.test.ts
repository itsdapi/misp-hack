import assert from "node:assert/strict"
import test from "node:test"

import type { StudioDocument } from "./types.ts"
import {
  modificationSelectors,
  resolveModificationMode,
  thresholdPointIndex,
} from "./mod-target.ts"

function doc(): StudioDocument {
  return {
    format: "misp-studio",
    version: 2,
    name: "test",
    device: { model: "m", sourceSha256: "a".repeat(64) },
    modes: ["standard", "bass"],
    topology: {
      nodes: [
        { id: "eq-split", type: "EQ75Media", protocolName: "EQ75Media", config: { standard: "eq-s", bass: "eq-b" } },
        { id: "eq-shared", type: "EQ77Media", protocolName: "EQ77Media", config: { standard: "eq-sh", bass: "eq-sh" } },
      ],
      edges: [],
    },
    configs: {
      "eq-s": { kind: "eq", value: { global_gain: 0, bands: [] } },
      "eq-b": { kind: "eq", value: { global_gain: 0, bands: [] } },
      "eq-sh": { kind: "eq", value: { global_gain: 0, bands: [] } },
    },
  } as unknown as StudioDocument
}

test("resolveModificationMode switches only when current mode shows a different config", () => {
  const d = doc()
  assert.equal(resolveModificationMode(d, "eq-split", "eq-b", ["bass"], "standard"), "bass")
  assert.equal(resolveModificationMode(d, "eq-split", "eq-s", ["standard"], "standard"), "standard")
  // Shared config visible in current mode keeps current mode even though both modes are affected.
  assert.equal(resolveModificationMode(d, "eq-shared", "eq-sh", ["standard", "bass"], "bass"), "bass")
  // Unknown mode in modes falls back to current mode when no document mode matches.
  assert.equal(resolveModificationMode(d, "eq-split", "eq-b", ["gone"], "standard"), "standard")
})

test("modificationSelectors target exact controls and disambiguate dynamics header vs band", () => {
  assert.deepEqual(modificationSelectors("eq", "freq", 3)[0], '[data-mod-field="freq"]')
  assert.deepEqual(modificationSelectors("eq", "global_gain", null)[0], '[data-mod-field="global_gain"]')
  assert.deepEqual(modificationSelectors("eq", "band_count", null)[0], "[data-band-selector]")

  assert.equal(modificationSelectors("vbass", "ratio", null)[0], '[data-mod-field="ratio"]')
  assert.equal(modificationSelectors("vbass", "is_bypass", null)[0], '[data-mod-field="is_bypass"]')

  assert.equal(modificationSelectors("gain", "dyn.gain_db", null)[0], '[data-mod-field="gain_db"]')
  assert.equal(modificationSelectors("volume", "dyn.level_4", null)[0], '[data-mod-field="level_4"]')

  // Header is_bypass vs band is_bypass (MDRC) must not collide.
  assert.equal(
    modificationSelectors("mdrc", "dyn.is_bypass", null)[0],
    '[data-mod-header] [data-mod-field="is_bypass"]'
  )
  assert.equal(
    modificationSelectors("mdrc", "dyn.is_bypass", 2)[0],
    '[data-mod-inspector] [data-mod-field="is_bypass"]'
  )
  assert.equal(
    modificationSelectors("mdrc", "dyn.thresholds.1.in", 0)[0],
    '[data-mod-field="thresholds.1.in"]'
  )

  // Unsafe selector characters are ignored and fall back safely.
  assert.deepEqual(modificationSelectors("vbass", 'x"]{}', null), ["[data-mod-editor-root]"])
})

test("thresholdPointIndex parses MDRC threshold point paths", () => {
  assert.equal(thresholdPointIndex("dyn.thresholds.0.in"), 0)
  assert.equal(thresholdPointIndex("dyn.thresholds.3.out"), 3)
  assert.equal(thresholdPointIndex("dyn.thresholds.-1.in"), null)
  assert.equal(thresholdPointIndex("dyn.fc"), null)
})

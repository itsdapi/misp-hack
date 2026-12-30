import assert from "node:assert/strict"
import test from "node:test"

import {
  FILTER_TYPES,
  SAMPLE_RATE,
  bandResponseDb,
  biquadCoeffs,
  biquadMagnitudeDb,
  compositeResponseDb,
  filterTypeInfo,
  isComputedBand,
} from "./eq.ts"
import type { Band, EqConfig } from "@/lib/types"

function band(overrides: Partial<Band>): Band {
  return { freq: 1000, gain_db: 0, q: 0.707, iir_type: 2, ...overrides }
}

function responseAt(b: Band, freq: number, fs = SAMPLE_RATE) {
  const coeffs = biquadCoeffs(b, fs)
  assert.ok(coeffs)
  return biquadMagnitudeDb(coeffs, freq, fs)
}

test("firmware sample rate and computed filter types are confirmed", () => {
  assert.equal(SAMPLE_RATE, 44100)
  for (let type = 0; type <= 6; type++) {
    const info = filterTypeInfo(type)
    assert.equal(info.computed, true, `type ${type} should be computed`)
    assert.equal(info.usesQ, true, `type ${type} should use the Q/S field`)
    assert.equal(info.usesGain, type !== 0 && type !== 1, `type ${type} gain semantics`)
    assert.equal(isComputedBand(band({ iir_type: type })), true)
  }
  for (const type of [7, 8]) {
    const info = filterTypeInfo(type)
    assert.equal(info.computed, false, `type ${type} should stay unplotted`)
    // Unconfirmed types remain fully editable (freq/gain/Q), only unplotted.
    assert.equal(info.usesQ, true)
    assert.equal(info.usesGain, true)
    assert.equal(isComputedBand(band({ iir_type: type })), false)
    assert.equal(biquadCoeffs(band({ iir_type: type })), null)
    assert.deepEqual(bandResponseDb(band({ iir_type: type, gain_db: 12 }), [100, 1000]), [0, 0])
  }
  assert.equal(FILTER_TYPES.find((item) => item.value === 3)?.qIsSlope, true)
  assert.equal(FILTER_TYPES.find((item) => item.value === 4)?.qIsSlope, true)
  assert.equal(FILTER_TYPES.find((item) => item.value === 5)?.qIsSlope, false)
})

test("HP/LP use Q directly and ignore gain", () => {
  assert.ok(Math.abs(responseAt(band({ iir_type: 0, gain_db: -12, q: 0.707 }), 1000) - -3.0116) < 0.02)
  assert.ok(Math.abs(responseAt(band({ iir_type: 0, gain_db: 0, q: 0.707 }), 1000) - -3.0116) < 0.02)
  assert.ok(Math.abs(responseAt(band({ iir_type: 0, q: 2 }), 1000) - 6.0206) < 0.02)
  assert.ok(Math.abs(responseAt(band({ iir_type: 1, gain_db: 12, q: 0.707 }), 1000) - -3.0116) < 0.02)
  assert.ok(Math.abs(responseAt(band({ iir_type: 1, q: 2 }), 1000) - 6.0206) < 0.02)
  assert.ok(Math.abs(responseAt(band({ iir_type: 0, freq: 250, q: 0.707 }), 250) - -3.0116) < 0.02)

  // HP/LP are not flat at 0 dB, unlike Bell/shelves.
  const hpAtZeroGain = bandResponseDb(band({ iir_type: 0, freq: 40, gain_db: 0, q: 0.707 }), [20])
  assert.ok(hpAtZeroGain[0] < -1)
})

test("Bell and shelf models match measured RBJ responses at 44.1 kHz", () => {
  // Bell 1 kHz -12 dB Q2.
  assert.ok(Math.abs(responseAt(band({ iir_type: 2, gain_db: -12, q: 2 }), 1000) - -12) < 0.02)

  // Type 3 HS: Q field is shelf slope S=0.707.
  assert.ok(Math.abs(responseAt(band({ iir_type: 3, gain_db: -12, q: 0.707 }), 640.7) - -3.0184) < 0.05)
  assert.ok(Math.abs(responseAt(band({ iir_type: 3, gain_db: -12, q: 0.707 }), 1000) - -6) < 0.05)
  // Type 5 HS-Q: Q field is a true Q=2.
  assert.ok(Math.abs(responseAt(band({ iir_type: 5, gain_db: -12, q: 2 }), 640.7) - 4.5831) < 0.05)

  // Type 4 LS: Q field is shelf slope S=0.707.
  assert.ok(Math.abs(responseAt(band({ iir_type: 4, gain_db: -12, q: 0.707 }), 100) - -11.9324) < 0.05)
  assert.ok(Math.abs(responseAt(band({ iir_type: 4, gain_db: -12, q: 0.707 }), 1000) - -6) < 0.05)
  // Type 6 LS-Q: Q field is a true Q=2.
  assert.ok(Math.abs(responseAt(band({ iir_type: 6, gain_db: -12, q: 2 }), 640.7) - -16.5831) < 0.05)
  assert.ok(Math.abs(responseAt(band({ iir_type: 6, gain_db: -12, q: 2 }), 1281.4) - 2.0607) < 0.05)
})

test("composite response includes HP/LP at zero gain and skips unplotted types", () => {
  const hp: EqConfig = {
    global_gain: 1,
    bands: [
      band({ iir_type: 0, freq: 1000, gain_db: 0, q: 0.707 }),
      band({ iir_type: 7, freq: 1000, gain_db: 12, q: 0 }),
    ],
  }
  const [at1k] = compositeResponseDb(hp, [1000])
  assert.ok(Math.abs(at1k - (1 - 3.0116)) < 0.03)
})

test("optional Butterworth estimate combines both stock high passes without changing confirmed curves", () => {
  const hp = (freq: number, order: number) => band({ iir_type: 7, freq, gain_db: order, q: 0 })
  const config = { global_gain: 0, bands: [hp(40, 2), hp(45, 3)] }
  const freqs = [30, 40, 50]
  assert.deepEqual(compositeResponseDb(config, freqs), [0, 0, 0])
  const db = compositeResponseDb(config, freqs, SAMPLE_RATE, true)
  for (const [i, expected] of [-17.12, -7.82, -3.34].entries()) {
    assert.ok(Math.abs(db[i] - expected) < 0.01)
  }
  for (const b of config.bands) {
    const [cutoff] = compositeResponseDb({ global_gain: 1, bands: [b] }, [b.freq], SAMPLE_RATE, true)
    assert.ok(Math.abs(cutoff - (1 - 10 * Math.log10(2))) < 1e-6)
  }
  const skipped = [hp(40, 0), hp(40, 2.5), hp(40, 4), hp(24000, 2), { ...hp(40, 2), iir_type: 8 }]
  assert.deepEqual(compositeResponseDb({ global_gain: 0, bands: skipped }, freqs, SAMPLE_RATE, true), [0, 0, 0])
})

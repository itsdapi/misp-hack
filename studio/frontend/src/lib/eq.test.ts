import assert from "node:assert/strict"
import test from "node:test"

import {
  FILTER_TYPES,
  SAMPLE_RATE,
  UI_RANGES,
  advancedFilterModelDb,
  bandResponseDb,
  biquadCoeffs,
  biquadMagnitudeDb,
  compositeResponseDb,
  fieldRange,
  filterTypeInfo,
  hasResponseModel,
  isOrderBandType,
  quantizeBandField,
  quantizeOrder,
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

test("filter type metadata reflects biquad and advanced HP/LP semantics", () => {
  assert.equal(SAMPLE_RATE, 44100)
  for (let type = 0; type <= 6; type++) {
    const info = filterTypeInfo(type)
    assert.equal(info.computed, true, `type ${type} should have a response model`)
    assert.equal(info.usesQ, true, `type ${type} should use the Q/S field`)
    assert.equal(info.usesGain, type !== 0 && type !== 1, `type ${type} gain semantics`)
    assert.equal(info.gainMode, type === 0 || type === 1 ? "ignored" : "db")
    assert.equal(info.model, "biquad")
    assert.equal(hasResponseModel(band({ iir_type: type })), true)
  }
  for (const type of [7, 8]) {
    const info = filterTypeInfo(type)
    assert.equal(info.computed, true)
    assert.equal(info.usesQ, false)
    assert.equal(info.usesGain, true)
    assert.equal(info.gainMode, "order")
    assert.equal(info.model, "advanced")
    assert.equal(isOrderBandType(type), true)
    assert.equal(biquadCoeffs(band({ iir_type: type })), null)
    for (let order = 0; order <= 6; order++) {
      assert.equal(hasResponseModel(band({ iir_type: type, gain_db: order })), true)
    }
  }
  assert.equal(FILTER_TYPES.find((item) => item.value === 3)?.qIsSlope, true)
  assert.equal(FILTER_TYPES.find((item) => item.value === 4)?.qIsSlope, true)
  assert.equal(FILTER_TYPES.find((item) => item.value === 5)?.qIsSlope, false)
})

test("advanced HP/LP Butterworth reference model supports orders 0–6 and ignores Q", () => {
  const logRows = (type: number, freq: number, order: number, q: number, points: number[]) =>
    bandResponseDb(band({ iir_type: type, freq, gain_db: order, q }), points)

  // Order 0 is unity for both advanced HP and LP.
  for (const type of [7, 8]) {
    assert.deepEqual(logRows(type, 45, 0, 0, [20, 45, 1000, 18000]), [0, 0, 0, 0])
  }

  // Cutoff is -3.0103 dB for all active orders, HP and LP.
  for (const type of [7, 8]) {
    for (let order = 1; order <= 6; order++) {
      const [atCutoff] = logRows(type, 120, order, 0.7, [120])
      assert.ok(Math.abs(atCutoff - -3.0103) < 1e-4, `${type}/${order}: ${atCutoff}`)
    }
  }

  // Independent pre-warped ratio checks above/below cutoff for both slopes.
  const expectedDb = (type: number, fc: number, order: number, f: number) => {
    const wc = Math.tan(Math.PI * fc / SAMPLE_RATE)
    const w = Math.tan(Math.PI * f / SAMPLE_RATE)
    const ratio = type === 7 ? wc / w : w / wc
    return -10 * Math.log10(1 + ratio ** (2 * order))
  }
  for (const type of [7, 8]) {
    for (let order = 1; order <= 6; order++) {
      const pts = [30, 80, 240, 800, 4000]
      const actual = logRows(type, 120, order, 0.2, pts)
      const expected = pts.map((f) => expectedDb(type, 120, order, f))
      for (let i = 0; i < pts.length; i++) {
        assert.ok(Math.abs(actual[i] - expected[i]) < 1e-9, `${type}/${order} @${pts[i]}`)
      }
    }
  }
  // HP attenuates low frequencies; LP attenuates high frequencies.
  assert.ok(logRows(7, 120, 2, 0, [30])[0] < -20)
  assert.ok(logRows(7, 120, 2, 0, [1000])[0] > -0.1)
  assert.ok(logRows(8, 120, 2, 0, [30])[0] > -0.1)
  assert.ok(logRows(8, 120, 2, 0, [1000])[0] < -20)

  // Q is ignored and never enters advanced filter curves.
  for (const type of [7, 8]) {
    for (let order = 1; order <= 6; order++) {
      assert.deepEqual(
        logRows(type, 120, order, 0.1, [30, 120, 2000]),
        logRows(type, 120, order, 20, [30, 120, 2000])
      )
    }
  }

  // Other orders and invalid frequencies are not plotted (no model curve).
  for (const type of [7, 8]) {
    for (const order of [-1, 2.5, 7, 24, NaN]) {
      const b = band({ iir_type: type, freq: 120, gain_db: order })
      assert.equal(hasResponseModel(b), false)
      assert.equal(advancedFilterModelDb(b, [100]), null)
    }
    for (const freq of [0, -40, Number.NaN, SAMPLE_RATE / 2, SAMPLE_RATE]) {
      const b = band({ iir_type: type, freq, gain_db: 2 })
      assert.equal(hasResponseModel(b), false)
      assert.equal(advancedFilterModelDb(b, [100]), null)
    }
  }
  // Stock EQ76Media LP6 contributes to the combined curve.
  const lp6 = band({ iir_type: 8, freq: 4000, gain_db: 6, q: 0 })
  const [cutoff, stopband] = compositeResponseDb({ global_gain: 0, bands: [lp6] }, [4000, 8000])
  assert.ok(Math.abs(cutoff + 3.0103) < 1e-4)
  assert.ok(stopband < -36)
})

test("advanced order quantization and field ranges stay integer-only", () => {
  assert.equal(quantizeBandField("gain_db", 2.6, 8), 3)
  assert.equal(quantizeBandField("gain_db", -4, 7), 0)
  assert.equal(quantizeBandField("gain_db", 29, 7), UI_RANGES.orderMax)
  assert.equal(quantizeBandField("gain_db", 2.64, 2), 2.6)
  assert.equal(quantizeOrder(3.4), 3)
  assert.equal(quantizeOrder(-1), 0)
  assert.equal(quantizeOrder(99), 6)
  assert.equal(isOrderBandType(7), true)
  assert.equal(isOrderBandType(8), true)
  assert.equal(isOrderBandType(2), false)
  assert.deepEqual(fieldRange("gain_db", 8), { min: 0, max: 6, step: 1, unit: "", log: false })
  assert.deepEqual(fieldRange("gain_db", 2), { min: -24, max: 24, step: 0.1, unit: "dB", log: false })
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

test("composite response includes supported models by default and excludes unsupported bands", () => {
  const hp: EqConfig = {
    global_gain: 1,
    bands: [
      band({ iir_type: 0, freq: 1000, gain_db: 0, q: 0.707 }),
      band({ iir_type: 7, freq: 1000, gain_db: 12, q: 0 }),
    ],
  }
  const [at1k] = compositeResponseDb(hp, [1000])
  assert.ok(Math.abs(at1k - (1 - 3.0116)) < 0.03)

  const hp2 = (freq: number, order: number) => band({ iir_type: 7, freq, gain_db: order, q: 0 })
  const lp3 = (freq: number, order: number) => band({ iir_type: 8, freq, gain_db: order, q: 0.7 })
  const supported = { global_gain: 0, bands: [hp2(40, 2), hp2(45, 3), lp3(4000, 3)] }
  const freqs = [30, 40, 50, 1000, 4000]
  const composite = compositeResponseDb(supported, freqs)
  const manual = freqs.map((f) =>
    bandResponseDb(supported.bands[0], [f])[0]
    + bandResponseDb(supported.bands[1], [f])[0]
    + bandResponseDb(supported.bands[2], [f])[0]
  )
  for (let i = 0; i < freqs.length; i++) {
    assert.ok(Math.abs(composite[i] - manual[i]) < 1e-9)
  }
  for (const b of supported.bands) {
    const [cutoff] = compositeResponseDb({ global_gain: 1, bands: [b] }, [b.freq])
    assert.ok(Math.abs(cutoff - (1 - 10 * Math.log10(2))) < 1e-6)
  }

  // 0-order advanced filters are unity; unsupported orders/frequencies contribute zero.
  const skipped = [
    hp2(40, 0),
    lp3(4000, 0),
    hp2(40, -1),
    hp2(40, 2.5),
    hp2(40, 7),
    hp2(24000, 2),
    lp3(4000, 7),
  ]
  assert.deepEqual(compositeResponseDb({ global_gain: 0, bands: skipped }, freqs), [0, 0, 0, 0, 0])

  // Ordinary types 0..6 still combine with the same biquad models.
  const ordinary = {
    global_gain: 1,
    bands: [
      band({ iir_type: 0, freq: 120, gain_db: 0, q: 0.707 }),
      band({ iir_type: 2, freq: 1000, gain_db: 6, q: 1.4 }),
    ],
  }
  const ordinaryPoints = [100, 1000, 3000]
  const expectedOrdinary = ordinaryPoints.map((f) =>
    1 + bandResponseDb(ordinary.bands[0], [f])[0] + bandResponseDb(ordinary.bands[1], [f])[0]
  )
  const actualOrdinary = compositeResponseDb(ordinary, ordinaryPoints)
  for (let i = 0; i < ordinaryPoints.length; i++) {
    assert.ok(Math.abs(actualOrdinary[i] - expectedOrdinary[i]) < 1e-9)
  }
})

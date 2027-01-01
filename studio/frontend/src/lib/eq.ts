import { t } from "@/i18n"
import { clamp } from "@/lib/utils"
import type { Band, EqConfig } from "@/lib/types"

export const SAMPLE_RATE = 44100
export const GRAPH_F_MIN = 20
export const GRAPH_F_MAX = 20000
export const GRAPH_DB_MIN = -24
export const GRAPH_DB_MAX = 24

/** Import-time limits mirror the firmware writer in tools/stream_tool.py. */
export const LIMITS = {
  freqMin: 10,
  freqMax: 24000,
  gainMin: -60,
  gainMax: 24,
  orderMin: 0,
  orderMax: 6,
  qMin: 0,
  qMax: 100,
  globalMin: -60,
  globalMax: 24,
  iirMin: 0,
  iirMax: 8,
  /** Fixed persistent EQ200 block layout: 8-byte header + 12 × 16-byte bands = 200 bytes. */
  maxBands: 12,
} as const

/** Interactive ranges for the editor controls. */
export const UI_RANGES = {
  freqMin: 10,
  freqMax: 24000,
  gainMin: -24,
  gainMax: 24,
  orderMin: LIMITS.orderMin,
  orderMax: LIMITS.orderMax,
  qMin: 0.1,
  qMax: 20,
  globalMin: -24,
  globalMax: 24,
} as const

export const CONTROL_DEFAULTS = {
  global_gain: 0,
  freq: 1000,
  gain_db: 0,
  q: 0.707,
  iir_type: 2,
} as const

// Stock Eq0Media layout. Keep this independent of the user's edited EQ0.
const FLAT_EQ_FREQUENCIES = [25, 53, 112, 238, 505, 1070, 2268, 4807, 10190, 21599, 40, 18000]

export function resetEqToFlat(config: EqConfig) {
  if (config.bands.length !== FLAT_EQ_FREQUENCIES.length) return
  config.global_gain = 0
  config.bands.forEach((band, i) => {
    Object.assign(band, {
      freq: FLAT_EQ_FREQUENCIES[i],
      gain_db: 0,
      q: 0.7,
      iir_type: i === 10 ? 7 : i === 11 ? 8 : 2,
    })
  })
}

export type BandGainMode = "ignored" | "db" | "order"
export type FilterResponseModel = "biquad" | "advanced" | "none"

export interface FilterTypeInfo {
  value: number
  label: string
  short: string
  /** Q (or shelf slope S for types 3/4) is an editable parameter. */
  usesQ: boolean
  /** Gain field is editable (HP/LP ignore it; advanced HP/LP use it as order). */
  usesGain: boolean
  /** How the gain_db field is interpreted and edited. */
  gainMode: BandGainMode
  /** The Q field carries a shelf slope S rather than a Q value (types 3/4). */
  qIsSlope: boolean
  /** The type has an implemented reference response family (per-band validity still applies). */
  computed: boolean
  model: FilterResponseModel
}

export const FILTER_TYPES: FilterTypeInfo[] = [
  { value: 0, get label() { return t("filter.hp") }, short: "HP", usesQ: true, usesGain: false, gainMode: "ignored", qIsSlope: false, computed: true, model: "biquad" },
  { value: 1, get label() { return t("filter.lp") }, short: "LP", usesQ: true, usesGain: false, gainMode: "ignored", qIsSlope: false, computed: true, model: "biquad" },
  { value: 2, get label() { return t("filter.bell") }, short: "Bell", usesQ: true, usesGain: true, gainMode: "db", qIsSlope: false, computed: true, model: "biquad" },
  { value: 3, get label() { return t("filter.highShelf") }, short: "HS", usesQ: true, usesGain: true, gainMode: "db", qIsSlope: true, computed: true, model: "biquad" },
  { value: 4, get label() { return t("filter.lowShelf") }, short: "LS", usesQ: true, usesGain: true, gainMode: "db", qIsSlope: true, computed: true, model: "biquad" },
  { value: 5, get label() { return t("filter.highShelfQ") }, short: "HS-Q", usesQ: true, usesGain: true, gainMode: "db", qIsSlope: false, computed: true, model: "biquad" },
  { value: 6, get label() { return t("filter.lowShelfQ") }, short: "LS-Q", usesQ: true, usesGain: true, gainMode: "db", qIsSlope: false, computed: true, model: "biquad" },
  // Advanced HP/LP: gain_db is an integer order, Q is ignored.
  { value: 7, get label() { return t("filter.advHp") }, short: "Adv HP", usesQ: false, usesGain: true, gainMode: "order", qIsSlope: false, computed: true, model: "advanced" },
  { value: 8, get label() { return t("filter.advLp") }, short: "Adv LP", usesQ: false, usesGain: true, gainMode: "order", qIsSlope: false, computed: true, model: "advanced" },
]

export function filterTypeInfo(type: number) {
  return FILTER_TYPES.find((item) => item.value === type) ?? FILTER_TYPES[0]
}

export function isOrderBandType(type: number) {
  return type === 7 || type === 8
}

function isBiquadBand(band: Band) {
  const type = Number(band.iir_type)
  return Number.isInteger(type) && type >= 0 && type <= 6
}

/**
 * Implemented response models at 44.1 kHz:
 *   0 HP / 1 LP   RBJ high-pass / low-pass, Q direct
 *   2 Bell        RBJ peaking, Q direct
 *   3 HS / 4 LS   RBJ shelf with shelf slope S stored in the Q field
 *   5 HS-Q / 6 LS-Q  RBJ shelf with Q direct
 *   7 Adv HP / 8 Adv LP  gain_db = integer order, Q ignored
 */
export function biquadCoeffs(band: Band, fs = SAMPLE_RATE) {
  if (!isBiquadBand(band)) return null
  const type = band.iir_type
  const f = clamp(Number(band.freq) || 1000, 10, fs * 0.49)
  const w0 = (2 * Math.PI * f) / fs
  const cosw = Math.cos(w0)
  const sinw = Math.sin(w0)
  const gainDb = Number(band.gain_db) || 0
  const A = Math.pow(10, gainDb / 40)
  const rawQ = Number(band.q)
  const q = !Number.isFinite(rawQ) || rawQ <= 0.001 ? Math.SQRT1_2 : Math.max(rawQ, 0.01)

  let b0 = 1
  let b1 = 0
  let b2 = 0
  let a0 = 1
  let a1 = 0
  let a2 = 0

  if (type === 0 || type === 1) {
    // HP/LP use Q directly; the gain field is ignored by the firmware.
    const alpha = sinw / (2 * q)
    if (type === 0) {
      b0 = (1 + cosw) / 2
      b1 = -(1 + cosw)
      b2 = (1 + cosw) / 2
    } else {
      b0 = (1 - cosw) / 2
      b1 = 1 - cosw
      b2 = (1 - cosw) / 2
    }
    a0 = 1 + alpha
    a1 = -2 * cosw
    a2 = 1 - alpha
  } else if (type === 2) {
    const alpha = sinw / (2 * q)
    b0 = 1 + alpha * A
    b1 = -2 * cosw
    b2 = 1 - alpha * A
    a0 = 1 + alpha / A
    a1 = -2 * cosw
    a2 = 1 - alpha / A
  } else if (type >= 3 && type <= 6) {
    let alpha = sinw / (2 * q)
    if (type === 3 || type === 4) {
      // Types 3/4 carry RBJ shelf slope S in the Q field.
      const S = Math.max(q, 0.01)
      const radicand = (A + 1 / A) * (1 / S - 1) + 2
      alpha = (sinw / 2) * Math.sqrt(Math.max(radicand, 1e-6))
    }
    const k = 2 * Math.sqrt(A) * alpha
    if (type === 3 || type === 5) {
      b0 = A * ((A + 1) + (A - 1) * cosw + k)
      b1 = -2 * A * ((A - 1) + (A + 1) * cosw)
      b2 = A * ((A + 1) + (A - 1) * cosw - k)
      a0 = (A + 1) - (A - 1) * cosw + k
      a1 = 2 * ((A - 1) - (A + 1) * cosw)
      a2 = (A + 1) - (A - 1) * cosw - k
    } else {
      b0 = A * ((A + 1) - (A - 1) * cosw + k)
      b1 = 2 * A * ((A - 1) - (A + 1) * cosw)
      b2 = A * ((A + 1) - (A - 1) * cosw - k)
      a0 = (A + 1) + (A - 1) * cosw + k
      a1 = -2 * ((A - 1) + (A + 1) * cosw)
      a2 = (A + 1) + (A - 1) * cosw - k
    }
  }

  return {
    b0: b0 / a0,
    b1: b1 / a0,
    b2: b2 / a0,
    a1: a1 / a0,
    a2: a2 / a0,
  }
}

export function biquadMagnitudeDb(
  coeffs: NonNullable<ReturnType<typeof biquadCoeffs>>,
  freq: number,
  fs = SAMPLE_RATE
) {
  const w = (2 * Math.PI * clamp(freq, 1, fs * 0.499)) / fs
  const cw = Math.cos(w)
  const sw = Math.sin(w)
  const c2 = Math.cos(2 * w)
  const s2 = Math.sin(2 * w)
  const nr = coeffs.b0 + coeffs.b1 * cw + coeffs.b2 * c2
  const ni = -(coeffs.b1 * sw + coeffs.b2 * s2)
  const dr = 1 + coeffs.a1 * cw + coeffs.a2 * c2
  const di = -(coeffs.a1 * sw + coeffs.a2 * s2)
  const mag = Math.hypot(nr, ni) / Math.max(Math.hypot(dr, di), 1e-12)
  return 20 * Math.log10(Math.max(mag, 1e-9))
}

export function logFrequencies(count = 420) {
  const lnMin = Math.log(GRAPH_F_MIN)
  const lnMax = Math.log(GRAPH_F_MAX)
  const freqs = new Array<number>(count)
  for (let i = 0; i < count; i++) {
    freqs[i] = Math.exp(lnMin + ((lnMax - lnMin) * i) / (count - 1))
  }
  return freqs
}

export function bandResponseDb(band: Band, freqs: number[], fs = SAMPLE_RATE) {
  const advanced = advancedFilterModelDb(band, freqs, fs)
  if (advanced) return advanced
  const coeffs = biquadCoeffs(band, fs)
  if (!coeffs) return freqs.map(() => 0)
  // HP/LP still shape the response at 0 dB; shelves and Bell are flat there.
  if (band.iir_type !== 0 && band.iir_type !== 1 && Math.abs(Number(band.gain_db) || 0) < 1e-9) {
    return freqs.map(() => 0)
  }
  return freqs.map((f) => biquadMagnitudeDb(coeffs, f, fs))
}

/** Digital Butterworth magnitude. The gain field stores order, with 0 for off. */
export function advancedFilterModelDb(
  band: Band,
  freqs: number[],
  fs = SAMPLE_RATE
): number[] | null {
  const type = Number(band.iir_type)
  if (type !== 7 && type !== 8) return null
  const order = Number(band.gain_db)
  if (!Number.isInteger(order) || order < LIMITS.orderMin || order > LIMITS.orderMax) return null
  if (!Number.isFinite(band.freq) || band.freq <= 0 || band.freq >= fs / 2) return null
  if (order === 0) return freqs.map(() => 0)
  const cutoffTan = Math.tan(Math.PI * band.freq / fs)
  if (!Number.isFinite(cutoffTan) || cutoffTan <= 0) return null
  return freqs.map((freq) => {
    const f = clamp(freq, 1, fs * 0.499)
    const freqTan = Math.tan(Math.PI * f / fs)
    const ratio = type === 7 ? cutoffTan / freqTan : freqTan / cutoffTan
    return -10 * Math.log10(1 + ratio ** (2 * order))
  })
}

export function hasResponseModel(band: Band, fs = SAMPLE_RATE) {
  if (isBiquadBand(band)) return true
  return advancedFilterModelDb(band, [band.freq], fs) !== null
}

// Backward-compatible alias: response-model availability is band-specific.
export function isComputedBand(band: Band, fs = SAMPLE_RATE) {
  return hasResponseModel(band, fs)
}

export function compositeResponseDb(
  config: Pick<EqConfig, "global_gain" | "bands">,
  freqs: number[],
  fs = SAMPLE_RATE
) {
  const out = new Array<number>(freqs.length).fill(Number(config.global_gain) || 0)
  for (const band of config.bands) {
    const advanced = advancedFilterModelDb(band, freqs, fs)
    if (advanced) {
      for (let i = 0; i < freqs.length; i++) out[i] += advanced[i]
      continue
    }
    if (!isBiquadBand(band)) continue
    if (band.iir_type !== 0 && band.iir_type !== 1 && Math.abs(Number(band.gain_db) || 0) < 1e-9) continue
    const coeffs = biquadCoeffs(band, fs)
    if (!coeffs) continue
    for (let i = 0; i < freqs.length; i++) {
      out[i] += biquadMagnitudeDb(coeffs, freqs[i], fs)
    }
  }
  return out
}

export function quantizeFreq(value: number) {
  return clamp(Math.round(value), UI_RANGES.freqMin, UI_RANGES.freqMax)
}

export function quantizeGain(value: number) {
  return clamp(Math.round(value * 10) / 10, UI_RANGES.gainMin, UI_RANGES.gainMax)
}

export function quantizeOrder(value: number) {
  return clamp(Math.round(value), UI_RANGES.orderMin, UI_RANGES.orderMax)
}

export function quantizeQ(value: number) {
  return clamp(Math.round(value * 100) / 100, UI_RANGES.qMin, UI_RANGES.qMax)
}

export function quantizeGlobalGain(value: number) {
  return clamp(Math.round(value * 10) / 10, UI_RANGES.globalMin, UI_RANGES.globalMax)
}

export type BandField = "freq" | "gain_db" | "q" | "iir_type"

export function quantizeBandField(field: BandField, value: number, iirType?: number) {
  switch (field) {
    case "freq":
      return quantizeFreq(value)
    case "gain_db":
      return iirType !== undefined && isOrderBandType(iirType) ? quantizeOrder(value) : quantizeGain(value)
    case "q":
      return quantizeQ(value)
    case "iir_type":
      return Math.round(clamp(value, LIMITS.iirMin, LIMITS.iirMax))
  }
}

export function fieldRange(field: BandField, iirType?: number) {
  switch (field) {
    case "freq":
      return { min: UI_RANGES.freqMin, max: UI_RANGES.freqMax, step: 1, unit: "Hz", log: true }
    case "gain_db":
      if (iirType !== undefined && isOrderBandType(iirType)) {
        return { min: UI_RANGES.orderMin, max: UI_RANGES.orderMax, step: 1, unit: "", log: false }
      }
      return { min: UI_RANGES.gainMin, max: UI_RANGES.gainMax, step: 0.1, unit: "dB", log: false }
    case "q":
      return { min: UI_RANGES.qMin, max: UI_RANGES.qMax, step: 0.01, unit: "", log: true }
    case "iir_type":
      return { min: LIMITS.iirMin, max: LIMITS.iirMax, step: 1, unit: "", log: false }
  }
}

export function freqToNorm(hz: number, min = GRAPH_F_MIN, max = GRAPH_F_MAX) {
  return clamp(Math.log(clamp(hz, min, max) / min) / Math.log(max / min), 0, 1)
}

export function normToFreq(n: number, min = GRAPH_F_MIN, max = GRAPH_F_MAX) {
  return min * Math.pow(max / min, clamp(n, 0, 1))
}

export function dbToNorm(db: number) {
  return clamp((clamp(db, GRAPH_DB_MIN, GRAPH_DB_MAX) - GRAPH_DB_MIN) / (GRAPH_DB_MAX - GRAPH_DB_MIN), 0, 1)
}

export function normToDb(n: number) {
  return GRAPH_DB_MIN + clamp(n, 0, 1) * (GRAPH_DB_MAX - GRAPH_DB_MIN)
}

import { t } from "@/i18n"
import { clamp } from "@/lib/utils"
import type { Band, EqConfig } from "@/lib/types"

export const SAMPLE_RATE = 48000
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

export interface FilterTypeInfo {
  value: number
  label: string
  short: string
  /** Q is an editable parameter for these types. */
  usesQ: boolean
  /** Algorithm and sample rate are confirmed, so the response can be plotted. */
  computed: boolean
}

export const FILTER_TYPES: FilterTypeInfo[] = [
  { value: 0, get label() { return t("filter.hp") }, short: "HP", usesQ: false, computed: false },
  { value: 1, get label() { return t("filter.lp") }, short: "LP", usesQ: false, computed: false },
  { value: 2, get label() { return t("filter.bell") }, short: "Bell", usesQ: true, computed: true },
  { value: 3, get label() { return t("filter.highShelf") }, short: "HS", usesQ: true, computed: false },
  { value: 4, get label() { return t("filter.lowShelf") }, short: "LS", usesQ: true, computed: true },
  { value: 5, get label() { return t("filter.highShelfQ") }, short: "HS-Q", usesQ: true, computed: false },
  { value: 6, get label() { return t("filter.lowShelfQ") }, short: "LS-Q", usesQ: true, computed: false },
  { value: 7, get label() { return t("filter.advHp") }, short: "Adv HP", usesQ: false, computed: false },
  { value: 8, get label() { return t("filter.advLp") }, short: "Adv LP", usesQ: false, computed: false },
]

export function filterTypeInfo(type: number) {
  return FILTER_TYPES.find((item) => item.value === type) ?? FILTER_TYPES[0]
}

export function isComputedBand(band: Band) {
  return band.iir_type === 2 || band.iir_type === 4
}

/**
 * Only RBJ peaking (type 2) and low-shelf (type 4) responses are treated as
 * confirmed; all other IIR types stay unplotted on purpose.
 */
export function biquadCoeffs(band: Band, fs = SAMPLE_RATE) {
  if (!isComputedBand(band)) return null
  const f = clamp(Number(band.freq) || 1000, 10, fs * 0.49)
  const w0 = (2 * Math.PI * f) / fs
  const cosw = Math.cos(w0)
  const sinw = Math.sin(w0)
  const A = Math.pow(10, (Number(band.gain_db) || 0) / 40)
  const rawQ = Number(band.q)
  const q = !Number.isFinite(rawQ) || rawQ <= 0.001 ? Math.SQRT1_2 : Math.max(rawQ, 0.01)

  let b0 = 1
  let b1 = 0
  let b2 = 0
  let a0 = 1
  let a1 = 0
  let a2 = 0

  if (band.iir_type === 2) {
    const alpha = sinw / (2 * q)
    b0 = 1 + alpha * A
    b1 = -2 * cosw
    b2 = 1 - alpha * A
    a0 = 1 + alpha / A
    a1 = -2 * cosw
    a2 = 1 - alpha / A
  } else {
    // Low shelf (type 4) with shelf slope S = 1 / sqrt(2).
    const alpha = sinw / (2 * Math.SQRT1_2)
    const k = 2 * Math.sqrt(A) * alpha
    b0 = A * (A + 1 - (A - 1) * cosw + k)
    b1 = 2 * A * (A - 1 - (A + 1) * cosw)
    b2 = A * (A + 1 - (A - 1) * cosw - k)
    a0 = A + 1 + (A - 1) * cosw + k
    a1 = -2 * (A - 1 + (A + 1) * cosw)
    a2 = A + 1 + (A - 1) * cosw - k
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

export function bandResponseDb(band: Band, freqs: number[]) {
  const coeffs = biquadCoeffs(band)
  if (!coeffs) return freqs.map(() => 0)
  if (Math.abs(band.gain_db) < 1e-9) return freqs.map(() => 0)
  return freqs.map((f) => biquadMagnitudeDb(coeffs, f))
}

export function compositeResponseDb(
  config: Pick<EqConfig, "global_gain" | "bands">,
  freqs: number[]
) {
  const out = new Array<number>(freqs.length).fill(Number(config.global_gain) || 0)
  for (const band of config.bands) {
    if (!isComputedBand(band) || Math.abs(band.gain_db) < 1e-9) continue
    const coeffs = biquadCoeffs(band)
    if (!coeffs) continue
    for (let i = 0; i < freqs.length; i++) {
      out[i] += biquadMagnitudeDb(coeffs, freqs[i])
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

export function quantizeQ(value: number) {
  return clamp(Math.round(value * 100) / 100, UI_RANGES.qMin, UI_RANGES.qMax)
}

export function quantizeGlobalGain(value: number) {
  return clamp(Math.round(value * 10) / 10, UI_RANGES.globalMin, UI_RANGES.globalMax)
}

export type BandField = "freq" | "gain_db" | "q" | "iir_type"

export function quantizeBandField(field: BandField, value: number) {
  switch (field) {
    case "freq":
      return quantizeFreq(value)
    case "gain_db":
      return quantizeGain(value)
    case "q":
      return quantizeQ(value)
    case "iir_type":
      return Math.round(clamp(value, LIMITS.iirMin, LIMITS.iirMax))
  }
}

export function fieldRange(field: BandField) {
  switch (field) {
    case "freq":
      return { min: UI_RANGES.freqMin, max: UI_RANGES.freqMax, step: 1, unit: "Hz", log: true }
    case "gain_db":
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

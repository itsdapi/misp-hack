// Bounds are in wire units. Dynamic EQ stores RMS in seconds, MDRC in ms.
type Bounds = readonly [number, number, number]
type Rules = Record<string, Bounds>
type Values<R extends Rules> = Record<keyof R, number>
const toggle = [0, 1, 1] as const
const hz = [10, 24000, 1] as const
const gain = [-60, 24, .1] as const
const ms = [0, 10000, .1] as const
export const eqHeader = { is_bypass: toggle, n_section: [1, 4, 1] } as const
export const eqFields = {
  bypass: toggle, type: [2, 4, 1], fc: hz, gain_db: gain, q: [.01, 100, .01],
  threshold: [-120, 0, .1], range2: gain, attack_ms: [0, 65535, 1],
  release_ms: [0, 65535, 1], rms_time: [0, 10, .001],
} as const
export const drcHeader = {
  is_bypass: toggle, way_num: [2, 3, 1], order: [2, 4, 2], low_freq: hz, high_freq: hz,
} as const
export const drcFields = {
  is_bypass: toggle, input_gain_db: gain, output_gain_db: gain, max_knee_width: [0, 60, .1],
  attack_ms: ms, release_ms: ms, compress_attack_ms: ms, compress_release_ms: ms,
  rms_time: ms, detect_time: ms,
} as const
export const pointFields = { in: [-1.6, 158.4, .01], out: [-1.6, 158.4, .01] } as const

export type DynamicEQ = Values<typeof eqHeader> & { bands: Values<typeof eqFields>[] }
export type MDRC = Values<typeof drcHeader> & {
  bands: (Values<typeof drcFields> & { thresholds: Values<typeof pointFields>[] })[]
}
export type Dynamics = DynamicEQ | MDRC

function validFields(value: unknown, rules: Rules, extra?: string): value is Record<string, number> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false
  if (Object.keys(value).length !== Object.keys(rules).length + Number(!!extra)) return false
  return Object.entries(rules).every(([key, [min, max, step]]) => {
    const n = (value as Record<string, unknown>)[key]
    return typeof n === "number" && n >= min && n <= max && (step < 1 || Number.isInteger((n - min) / step))
  })
}

export function validDynamics(kind: "dynamic_eq" | "mdrc", value: unknown) {
  const eq = kind === "dynamic_eq"
  if (!validFields(value, eq ? eqHeader : drcHeader, "bands")) return false
  if (!eq && value.way_num === 3 && value.low_freq >= value.high_freq) return false
  return Array.isArray(value.bands) && value.bands.length === 4 && value.bands.every((band: unknown) => {
    if (eq) return validFields(band, eqFields)
    if (!validFields(band, drcFields, "thresholds")) return false
    const points = band.thresholds
    let previous = -Infinity
    return Array.isArray(points) && points.length >= 2 && points.length <= 8 && points.every((p: unknown) => {
      if (!validFields(p, pointFields) || Math.fround(p.in) <= previous) return false
      previous = Math.fround(p.in)
      return true
    })
  })
}

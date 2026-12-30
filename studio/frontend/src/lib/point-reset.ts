import { type DynamicEQ, type MDRC } from "./dynamics"
import { clamp } from "./utils"

/** Graph point for a Dynamic EQ band controls fc (x) and gain_db (y). */
export function resetDynamicEqBandPoint(
  target: Pick<DynamicEQ["bands"][number], "fc" | "gain_db">,
  baseline?: Pick<DynamicEQ["bands"][number], "fc" | "gain_db"> | null
): void {
  if (!baseline) return
  target.fc = baseline.fc
  target.gain_db = baseline.gain_db
}

/** Diamond handle on the Dynamic EQ limit curve controls range2. */
export function resetDynamicEqRangeHandle(
  target: Pick<DynamicEQ["bands"][number], "range2">,
  baseline?: Pick<DynamicEQ["bands"][number], "range2"> | null
): void {
  if (!baseline) return
  target.range2 = baseline.range2
}

export function crossoverBounds(
  config: Pick<MDRC, "way_num" | "low_freq" | "high_freq">,
  field: "low_freq" | "high_freq"
): [number, number] {
  const min = field === "low_freq" ? 10 : config.low_freq + 1
  const max = field === "low_freq" ? (config.way_num === 3 ? config.high_freq - 1 : 24000) : 24000
  return [min, max]
}

/** Crossover divider handle controls low_freq or high_freq. */
export function resetCrossoverFrequency(
  config: MDRC,
  field: "low_freq" | "high_freq",
  baseline?: Pick<MDRC, "low_freq" | "high_freq"> | null
): void {
  if (!baseline) return
  const [min, max] = crossoverBounds(config, field)
  if (min > max) return
  config[field] = clamp(Math.round(baseline[field]), min, max)
}

/** MDRC curve point controls threshold `in` (x) and `out` (y); resets both from baseline. */
export function resetMdrcThresholdPoint(
  config: MDRC,
  bandIndex: number,
  pointIndex: number,
  baseline?: MDRC | null
): void {
  const point = config.bands[bandIndex]?.thresholds[pointIndex]
  const basePoint = baseline?.bands[bandIndex]?.thresholds[pointIndex]
  if (!point || !basePoint) return
  point.in = basePoint.in
  point.out = basePoint.out
}

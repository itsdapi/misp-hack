import { eqFields, pointFields, type Dynamics } from "./dynamics"
import { freqToNorm, normToFreq } from "./eq"
import { clamp } from "./utils"

/**
 * Immutable snapshot captured at pointer-down. Every move computes from this
 * origin plus the total pointer displacement, never from the previously moved value.
 */
export interface DynamicsDragOrigin {
  bandIndex: number
  pointIndex: number
  range: boolean
  x: number
  y: number
  fc: number
  gainDb: number
  range2: number
  pointIn: number
  pointOut: number
}

const round2 = (n: number) => Number(n.toFixed(2))

export function createDynamicsDragOrigin(
  config: Dynamics,
  bandIndex: number,
  pointIndex: number,
  range: boolean,
  x: number,
  y: number
): DynamicsDragOrigin | null {
  if ("n_section" in config) {
    const band = config.bands[bandIndex]
    if (!band) return null
    return {
      bandIndex,
      pointIndex,
      range,
      x,
      y,
      fc: band.fc,
      gainDb: band.gain_db,
      range2: band.range2,
      pointIn: 0,
      pointOut: 0,
    }
  }
  const point = config.bands[bandIndex]?.thresholds[pointIndex]
  if (!point) return null
  return {
    bandIndex,
    pointIndex,
    range: false,
    x,
    y,
    fc: 0,
    gainDb: 0,
    range2: 0,
    pointIn: point.in,
    pointOut: point.out,
  }
}

/** Mutates a store draft in place; `w`/`h` are the plot's inner width/height in px. */
export function applyDynamicsDrag(
  draft: Dynamics,
  origin: DynamicsDragOrigin,
  clientX: number,
  clientY: number,
  w: number,
  h: number
): void {
  if (w <= 0 || h <= 0) return
  const dx = (clientX - origin.x) / w
  const dy = (origin.y - clientY) / h

  if ("n_section" in draft) {
    const band = draft.bands[origin.bandIndex]
    if (!band) return
    if (origin.range) {
      band.range2 = round2(clamp(origin.range2 + dy * 48, eqFields.range2[0], eqFields.range2[1]))
      return
    }
    const nextNorm = clamp(freqToNorm(origin.fc, 10, 24000) + dx, 0, 1)
    band.fc = Math.round(clamp(normToFreq(nextNorm, 10, 24000), eqFields.fc[0], eqFields.fc[1]))
    band.gain_db = round2(clamp(origin.gainDb + dy * 48, eqFields.gain_db[0], eqFields.gain_db[1]))
    return
  }

  const band = draft.bands[origin.bandIndex]
  if (!band) return
  const points = band.thresholds
  const point = points[origin.pointIndex]
  if (!point) return
  const step = pointFields.in[2]
  const lo = origin.pointIndex > 0 ? points[origin.pointIndex - 1].in + step : pointFields.in[0]
  const hi =
    origin.pointIndex + 1 < points.length
      ? points[origin.pointIndex + 1].in - step
      : pointFields.in[1]
  if (lo <= hi) point.in = round2(clamp(origin.pointIn + dx * 160, lo, hi))
  point.out = round2(clamp(origin.pointOut + dy * 160, pointFields.out[0], pointFields.out[1]))
}

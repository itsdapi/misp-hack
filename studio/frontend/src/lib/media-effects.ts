export const mediaNames = { gain: "Gain", harmonic: "Harmonic", stereo: "StereoWide", volume: "Volume" }
export type MediaKind = keyof typeof mediaNames
export type MediaValue = Record<string, number>
export const levels = Array.from({ length: 16 }, (_, i) => "level_" + (i + 1))
export function isMediaKind(kind: unknown): kind is MediaKind {
  return typeof kind === "string" && Object.hasOwn(mediaNames, kind)
}

export const ranges: Record<string, [number, number, number]> = {
  is_bypass: [0, 1, 1], reverse_phase: [0, 1, 1], gain_db: [-90, 24, 0.1],
  wet_highpass_freq: [20, 20000, 1], wet_lowpass_freq: [20, 20000, 1],
  wet_gain: [0, 200, 1], dry_gain: [0, 100, 1], exciter_type: [0, 0, 1],
  widener: [2, 2, 1], intensity: [0, 100, 1],
  ...Object.fromEntries(levels.map(key => [key, [-52, 0, 0.1]])),
}
const fields = {
  gain: ["is_bypass", "reverse_phase", "gain_db"],
  harmonic: ["is_bypass", "wet_highpass_freq", "wet_lowpass_freq", "wet_gain", "dry_gain", "exciter_type"],
  stereo: ["is_bypass", "widener", "intensity"],
  volume: levels,
}

export function limits(key: string, value: MediaValue) {
  const [min, max, step] = ranges[key]
  const i = levels.indexOf(key)
  if (i >= 0) return [value[levels[i - 1]] ?? min, value[levels[i + 1]] ?? max, step]
  if (key === "wet_highpass_freq") return [min, value.wet_lowpass_freq - 1, step]
  if (key === "wet_lowpass_freq") return [value.wet_highpass_freq + 1, max, step]
  return [min, max, step]
}

export function validMedia(kind: MediaKind, raw: unknown): raw is MediaValue {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return false
  const v = raw as MediaValue
  return fields[kind].length === Object.keys(v).length && fields[kind].every(key => {
    const [min, max, step] = limits(key, v)
    const n = v[key]
    return Number.isFinite(n) && n >= min && n <= max && (step !== 1 || Number.isInteger(n))
  })
}

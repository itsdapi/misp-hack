import { t, type MessageKey } from "@/i18n"
import type { VBassConfig } from "@/lib/types"

export type VBassField = keyof VBassConfig

export interface VBassFieldMeta {
  key: VBassField
  label: string
  unit: string
  min: number
  max: number
  kind: "switch" | "number"
  description?: string
}

interface VBassFieldDef {
  key: VBassField
  labelKey: MessageKey
  descKey?: MessageKey
  unit: string
  min: number
  max: number
  kind: "switch" | "number"
}

const VBASS_FIELD_DEFS: VBassFieldDef[] = [
  { key: "fc", labelKey: "vbass.fields.fc.label", unit: "Hz", min: 20, max: 300, kind: "number" },
  { key: "ratio", labelKey: "vbass.fields.ratio.label", unit: "%", min: 0, max: 100, kind: "number" },
  { key: "boost", labelKey: "vbass.fields.boost.label", unit: "dB", min: -12, max: 12, kind: "number" },
  {
    key: "is_bypass",
    labelKey: "vbass.fields.is_bypass.label",
    descKey: "vbass.fields.is_bypass.desc",
    unit: "",
    min: 0,
    max: 1,
    kind: "switch",
  },
  {
    key: "keep_low_freq",
    labelKey: "vbass.fields.keep_low_freq.label",
    descKey: "vbass.fields.keep_low_freq.desc",
    unit: "",
    min: 0,
    max: 1,
    kind: "switch",
  },
]

/** Single source of truth for VBass parameter metadata, ranges and defaults. */
export const VBASS_FIELDS: VBassFieldMeta[] = VBASS_FIELD_DEFS.map((def) => ({
  key: def.key,
  get label() {
    return t(def.labelKey)
  },
  get description() {
    return def.descKey ? t(def.descKey) : undefined
  },
  unit: def.unit,
  min: def.min,
  max: def.max,
  kind: def.kind,
}))

export const VBASS_KEYS: VBassField[] = ["is_bypass", "ratio", "boost", "fc", "keep_low_freq"]

export const VBASS_DEFAULTS: VBassConfig = {
  is_bypass: 1,
  ratio: 35,
  boost: 0,
  fc: 50,
  keep_low_freq: 1,
}

export const VBASS_NUMBER_FIELDS = VBASS_FIELDS.filter((field) => field.kind === "number")
export const VBASS_SWITCH_FIELDS = VBASS_FIELDS.filter((field) => field.kind === "switch")

export function vbassFieldMeta(field: VBassField): VBassFieldMeta {
  const meta = VBASS_FIELDS.find((item) => item.key === field)
  if (!meta) throw new Error(`unknown VBass field: ${field}`)
  return meta
}

export function isValidVBassValue(field: VBassField, value: number): boolean {
  const meta = vbassFieldMeta(field)
  return Number.isFinite(value) && Number.isInteger(value) && value >= meta.min && value <= meta.max
}

export function quantizeVBassValue(field: VBassField, value: number): number {
  const meta = vbassFieldMeta(field)
  return Math.min(meta.max, Math.max(meta.min, Math.round(value)))
}

export function vbassEqual(a: VBassConfig | null | undefined, b: VBassConfig | null | undefined): boolean {
  if (!a || !b) return a === b
  return VBASS_KEYS.every((key) => a[key] === b[key])
}

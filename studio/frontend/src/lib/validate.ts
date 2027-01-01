import { isMediaKind, validMedia } from "@/lib/media-effects"
import { t } from "@/i18n"
import {
  CONTROL_DEFAULTS,
  LIMITS,
  quantizeBandField,
  quantizeGlobalGain,
  type BandField,
} from "@/lib/eq"
import { clamp } from "@/lib/utils"
import { DOCUMENT_FORMAT, DOCUMENT_VERSION, type StudioDocument } from "@/lib/types"
import { validDynamics } from "./dynamics"
import { VBASS_FIELDS } from "@/lib/vbass"

export type ValidationResult =
  | { ok: true; document: StudioDocument }
  | { ok: false; error: string }

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value)
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0
}

function fail(error: string): ValidationResult {
  return { ok: false, error }
}

/**
 * Validates the single supported Studio Document schema before it enters the editor.
 * Editability is determined solely by node.config references into configs;
 * there are no node-name special cases; top-level vbass fields are rejected.
 */
export function validateDocument(input: unknown): ValidationResult {
  if (!isRecord(input)) return fail(t("validate.rootObject"))
  if (input.format !== DOCUMENT_FORMAT) {
    return fail(t("validate.format", { format: DOCUMENT_FORMAT, actual: JSON.stringify(input.format) }))
  }
  if (input.version !== DOCUMENT_VERSION) {
    return fail(
      t("validate.version", { version: DOCUMENT_VERSION, actual: JSON.stringify(input.version) })
    )
  }
  if (typeof input.name !== "string") return fail(t("validate.nameString"))

  const device = input.device
  if (!isRecord(device)) return fail(t("validate.deviceObject"))
  if (!isNonEmptyString(device.model)) return fail(t("validate.deviceModel"))
  if (typeof device.sourceSha256 !== "string" || !/^[0-9a-fA-F]{64}$/.test(device.sourceSha256)) {
    return fail(t("validate.deviceSha"))
  }

  const modes = input.modes
  if (!Array.isArray(modes) || modes.length === 0) {
    return fail(t("validate.modesArray"))
  }
  const seenModes = new Set<string>()
  for (const mode of modes) {
    if (!isNonEmptyString(mode)) return fail(t("validate.modeItem"))
    if (seenModes.has(mode)) return fail(t("validate.modeDuplicate", { mode }))
    seenModes.add(mode)
  }

  const topology = input.topology
  if (!isRecord(topology)) return fail(t("validate.topologyObject"))
  if (!Array.isArray(topology.nodes)) return fail(t("validate.nodesArray"))
  if (!Array.isArray(topology.edges)) return fail(t("validate.edgesArray"))
  if (topology.nodes.length === 0) return fail(t("validate.nodesNonEmpty"))

  const configs = input.configs
  if (!isRecord(configs)) return fail(t("validate.configsObject"))
  const configIds = new Set(Object.keys(configs))

  const nodeIds = new Set<string>()
  const referencedConfigIds = new Set<string>()
  for (let i = 0; i < topology.nodes.length; i++) {
    const rawNode = topology.nodes[i]
    const where = `topology.nodes[${i}]`
    if (!isRecord(rawNode)) return fail(t("validate.object", { where }))
    if (!isNonEmptyString(rawNode.id)) return fail(t("validate.nodeId", { where }))
    if (nodeIds.has(rawNode.id)) return fail(t("validate.nodeIdDuplicate", { id: rawNode.id }))
    nodeIds.add(rawNode.id)
    if (!isNonEmptyString(rawNode.type)) return fail(t("validate.nodeType", { where }))
    if (typeof rawNode.protocolName !== "string") {
      return fail(t("validate.nodeProtocolName", { where }))
    }
    if (!isRecord(rawNode.config)) return fail(t("validate.nodeConfigMap", { where }))
    const configMap = rawNode.config

    for (const [mode, cid] of Object.entries(configMap)) {
      if (!seenModes.has(mode)) {
        return fail(t("validate.nodeConfigUnknownMode", { where, mode }))
      }
      if (!isNonEmptyString(cid)) {
        return fail(t("validate.nodeConfigEmptyId", { where, mode }))
      }
      if (!configIds.has(cid)) {
        return fail(t("validate.nodeConfigMissingConfig", { where, mode, config: cid }))
      }
      referencedConfigIds.add(cid)
    }

    // Legacy EQ and VBass require complete mappings. Newer modules may
    // have been edited in only one mode of an older project.
    if (Object.keys(configMap).length > 0) {
      const requireAll = Object.values(configMap).some(id => {
        const entry = configs[String(id)]
        return isRecord(entry) && (entry.kind === "eq" || entry.kind === "vbass")
      })
      for (const mode of modes) {
        if (requireAll && !isNonEmptyString(configMap[mode])) {
          return fail(t("validate.nodeMissingModeRef", { id: rawNode.id, mode }))
        }
      }
      if (!isNonEmptyString(rawNode.protocolName)) {
        return fail(t("validate.nodeNeedsProtocolName", { id: rawNode.id }))
      }
    }
  }

  for (let i = 0; i < topology.edges.length; i++) {
    const edge = topology.edges[i]
    const where = `topology.edges[${i}]`
    if (!isRecord(edge)) return fail(t("validate.object", { where }))
    if (!isNonEmptyString(edge.source)) return fail(t("validate.edgeSource", { where }))
    if (!isNonEmptyString(edge.target)) return fail(t("validate.edgeTarget", { where }))
    if (!nodeIds.has(edge.source) || !nodeIds.has(edge.target)) {
      return fail(t("validate.edgeMissingNode", { where }))
    }
  }

  for (const [cid, rawConfig] of Object.entries(configs)) {
    const where = `configs[${JSON.stringify(cid)}]`
    if (!isRecord(rawConfig)) return fail(t("validate.object", { where }))
    if (typeof rawConfig.kind !== "string") return fail(t("validate.configKindString", { where }))
    const value = rawConfig.value

    if (isMediaKind(rawConfig.kind)) {
      if (!validMedia(rawConfig.kind, value)) return fail(t("media.invalid", { where }))
      continue
    }
    if (rawConfig.kind === "dynamic_eq" || rawConfig.kind === "mdrc") {
      if (!validDynamics(rawConfig.kind, value)) return fail(t("dyn.invalid", { where }))
      continue
    }
    if (rawConfig.kind === "eq") {
      if (!isRecord(value)) return fail(t("validate.valueObject", { where }))
      if (!isFiniteNumber(value.global_gain)) {
        return fail(t("validate.globalGainNumber", { where }))
      }
      if (value.global_gain < LIMITS.globalMin || value.global_gain > LIMITS.globalMax) {
        return fail(
          t("validate.globalGainRange", {
            where,
            min: LIMITS.globalMin,
            max: LIMITS.globalMax,
          })
        )
      }
      if (value.is_bypass !== undefined) {
        if (
          !isFiniteNumber(value.is_bypass) ||
          !Number.isInteger(value.is_bypass) ||
          value.is_bypass < 0 ||
          value.is_bypass > 255
        ) {
          return fail(t("validate.eqBypass", { where }))
        }
      }
      if (!Array.isArray(value.bands)) return fail(t("validate.bandsArray", { where }))
      if (value.bands.length !== LIMITS.maxBands) {
        return fail(
          t("validate.bandsLength", {
            where,
            expected: LIMITS.maxBands,
            actual: value.bands.length,
          })
        )
      }
      for (let b = 0; b < value.bands.length; b++) {
        const band = value.bands[b]
        const bw = `${where}.value.bands[${b}]`
        if (!isRecord(band)) return fail(t("validate.object", { where: bw }))
        if (!isFiniteNumber(band.freq)) return fail(t("validate.freqNumber", { where: bw }))
        if (band.freq < LIMITS.freqMin || band.freq > LIMITS.freqMax) {
          return fail(
            t("validate.freqRange", { where: bw, min: LIMITS.freqMin, max: LIMITS.freqMax })
          )
        }
        if (!isFiniteNumber(band.q)) return fail(t("validate.qNumber", { where: bw }))
        if (band.q < LIMITS.qMin || band.q > LIMITS.qMax) {
          return fail(t("validate.qRange", { where: bw, min: LIMITS.qMin, max: LIMITS.qMax }))
        }
        if (!isFiniteNumber(band.iir_type) || !Number.isInteger(band.iir_type)) {
          return fail(t("validate.iirInteger", { where: bw }))
        }
        if (band.iir_type < LIMITS.iirMin || band.iir_type > LIMITS.iirMax) {
          return fail(
            t("validate.iirRange", { where: bw, min: LIMITS.iirMin, max: LIMITS.iirMax })
          )
        }
        if (band.iir_type === 7 || band.iir_type === 8) {
          if (
            !isFiniteNumber(band.gain_db) ||
            !Number.isInteger(band.gain_db) ||
            band.gain_db < LIMITS.orderMin ||
            band.gain_db > LIMITS.orderMax
          ) {
            return fail(
              t("validate.orderInteger", { where: bw, min: LIMITS.orderMin, max: LIMITS.orderMax })
            )
          }
        } else {
          if (!isFiniteNumber(band.gain_db)) return fail(t("validate.gainNumber", { where: bw }))
          if (band.gain_db < LIMITS.gainMin || band.gain_db > LIMITS.gainMax) {
            return fail(
              t("validate.gainRange", { where: bw, min: LIMITS.gainMin, max: LIMITS.gainMax })
            )
          }
        }
        if (band.iir_type >= 2 && band.iir_type <= 6 && band.q < 0.01) {
          return fail(t("validate.peakShelfQ", { where: bw }))
        }
      }
      continue
    }

    if (rawConfig.kind === "vbass") {
      if (!isRecord(value)) return fail(t("validate.valueObject", { where }))
      for (const field of VBASS_FIELDS) {
        const raw = value[field.key]
        const label = `${where}.value.${field.key}`
        if (!isFiniteNumber(raw) || !Number.isInteger(raw)) {
          return fail(t("validate.vbassInteger", { where: label }))
        }
        if (raw < field.min || raw > field.max) {
          return fail(t("validate.vbassRange", { where: label, min: field.min, max: field.max }))
        }
      }
      continue
    }

    return fail(t("validate.configUnsupportedKind", { where, kind: rawConfig.kind }))
  }

  for (const cid of configIds) {
    if (!referencedConfigIds.has(cid)) {
      return fail(t("validate.configUnreferenced", { id: cid }))
    }
  }

  return { ok: true, document: input as unknown as StudioDocument }
}

export function parseDocumentText(text: string): ValidationResult {
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch (error) {
    return fail(
      t("validate.jsonSyntax", {
        message: error instanceof Error ? error.message : String(error),
      })
    )
  }
  return validateDocument(parsed)
}

/** Clamp an edited numeric value into the editor's supported range. */
export function clampControlValue(field: BandField | "global_gain", value: number, iirType?: number) {
  if (field === "global_gain") return quantizeGlobalGain(value)
  return quantizeBandField(field, value, iirType)
}

export function resetValueForField(field: BandField | "global_gain", fallback: number) {
  if (Number.isFinite(fallback)) return fallback
  return CONTROL_DEFAULTS[field]
}

export function defaultValueForField(field: BandField | "global_gain") {
  return CONTROL_DEFAULTS[field]
}

export function clampToUiRange(value: number, min: number, max: number) {
  return clamp(value, min, max)
}

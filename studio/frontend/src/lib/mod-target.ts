import type { StudioDocument } from "./types"

const SAFE_FIELD = /^[A-Za-z0-9_.-]+$/

function fieldSelector(shortField: string): string | null {
  if (!SAFE_FIELD.test(shortField)) return null
  return `[data-mod-field="${shortField}"]`
}

/**
 * Picks the editor mode that shows `configId` for `nodeId`.
 * Keeps the current mode when it already references the modified config
 * (e.g. shared configs); otherwise switches to an affected mode.
 */
export function resolveModificationMode(
  doc: StudioDocument,
  nodeId: string,
  configId: string,
  modes: string[],
  currentMode: string
): string {
  const node = doc.topology.nodes.find((item) => item.id === nodeId)
  if (!node) return currentMode
  if (node.config[currentMode] === configId) return currentMode
  const preferred = modes.find((mode) => doc.modes.includes(mode) && node.config[mode] === configId)
  if (preferred) return preferred
  const fallback = modes.find((mode) => doc.modes.includes(mode))
  return fallback ?? currentMode
}

/** Point index for Dynamics `dyn.thresholds.<point>.<in|out>` fields, else null. */
export function thresholdPointIndex(field: string): number | null {
  if (!field.startsWith("dyn.thresholds.")) return null
  const raw = field.split(".")[2]
  const index = Number(raw)
  return Number.isInteger(index) && index >= 0 ? index : null
}

/**
 * Ordered CSS selectors (most specific first) locating a changed parameter's
 * control inside the parameter editor container.
 */
export function modificationSelectors(
  kind: string | undefined,
  field: string,
  bandIndex: number | null
): string[] {
  const short = field.startsWith("dyn.") ? field.slice(4) : field
  const own = fieldSelector(short)
  const out: string[] = []
  const push = (selector: string | null) => {
    if (selector && !out.includes(selector)) out.push(selector)
  }

  if (kind === "eq") {
    if (field === "band_count") {
      push("[data-band-selector]")
    } else {
      push(own)
    }
  } else if (kind === "dynamic_eq" || kind === "mdrc") {
    if (short.startsWith("thresholds.")) {
      push(own)
    } else if (bandIndex === null) {
      push(own ? `[data-mod-header] ${own}` : null)
    } else {
      push(own ? `[data-mod-inspector] ${own}` : null)
      push("[data-mod-inspector]")
    }
    push(own)
  } else {
    push(own)
  }

  push("[data-mod-editor-root]")
  return out
}

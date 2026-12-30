import { nodeLabel } from "@/lib/nodes"
import type { Band, EqConfig, StudioDocument, TopologyNode, VBassConfig } from "@/lib/types"
import { VBASS_KEYS } from "@/lib/vbass"

export type ChangeField = "global_gain" | "band_count" | keyof Band | keyof VBassConfig | `dyn.${string}`

export interface ChangeRow {
  key: string
  bandIndex: number | null
  field: ChangeField
  before: number | null
  after: number | null
}

export interface NodeDiff {
  nodeId: string
  nodeType: string
  configId: string
  modes: string[]
  rows: ChangeRow[]
}

export function getModesForConfig(node: TopologyNode, modes: string[], configId: string) {
  return modes.filter((mode) => node.config[mode] === configId)
}

/** True when this node's referenced modes all point to one shared config entry. */
export function isSharedNode(node: TopologyNode, modes: string[]) {
  if (modes.length <= 1) return false
  const ids = modes.map((mode) => node.config[mode])
  if (ids.some((id) => !id)) return false
  return new Set(ids).size === 1
}

export function findBaselineNode(baseline: StudioDocument, nodeId: string) {
  return baseline.topology.nodes.find((node) => node.id === nodeId) ?? null
}

function numbersDiffer(a: number, b: number) {
  return Math.abs(a - b) > 1e-9
}

function compareEqConfig(configId: string, base: EqConfig, current: EqConfig): ChangeRow[] {
  const rows: ChangeRow[] = []
  if (numbersDiffer(base.global_gain, current.global_gain)) {
    rows.push({
      key: `${configId}:global_gain`,
      bandIndex: null,
      field: "global_gain",
      before: base.global_gain,
      after: current.global_gain,
    })
  }
  const baseBands = base.bands ?? []
  const currentBands = current.bands ?? []
  if (baseBands.length !== currentBands.length) {
    rows.push({
      key: `${configId}:band_count`,
      bandIndex: null,
      field: "band_count",
      before: baseBands.length,
      after: currentBands.length,
    })
  }
  const union = Math.min(baseBands.length, currentBands.length)
  for (let i = 0; i < union; i++) {
    const before = baseBands[i]
    const after = currentBands[i]
    const fields: Array<keyof Band> = ["freq", "gain_db", "q", "iir_type"]
    for (const field of fields) {
      if (numbersDiffer(before[field], after[field])) {
        rows.push({
          key: `${configId}:b${i}:${field}`,
          bandIndex: i,
          field,
          before: before[field],
          after: after[field],
        })
      }
    }
  }
  return rows
}

function compareVBassConfig(configId: string, base: VBassConfig, current: VBassConfig): ChangeRow[] {
  const rows: ChangeRow[] = []
  for (const field of VBASS_KEYS) {
    if (base[field] !== current[field]) {
      rows.push({
        key: `${configId}:${field}`,
        bandIndex: null,
        field,
        before: base[field],
        after: current[field],
      })
    }
  }
  return rows
}

/**
 * Parameter-level diff between the read-only baseline and the current Document.
 * Shared configs collapse per node into one group whose `modes` show impact.
 */
export function diffDocuments(baseline: StudioDocument, current: StudioDocument): NodeDiff[] {
  const diffs: NodeDiff[] = []
  for (const node of current.topology.nodes) {
    const seen = new Set<string>()
    for (const mode of current.modes) {
      const cid = node.config[mode]
      if (!cid || seen.has(cid)) continue
      seen.add(cid)
      const currentEntry = current.configs[cid]
      const baseEntry = baseline.configs[cid]
      if (!currentEntry || !baseEntry || currentEntry.kind !== baseEntry.kind) continue
      let rows: ChangeRow[] = []
      if (currentEntry.kind === "eq" && baseEntry.kind === "eq") {
        rows = compareEqConfig(cid, baseEntry.value, currentEntry.value)
      } else if (currentEntry.kind === "vbass" && baseEntry.kind === "vbass") {
        rows = compareVBassConfig(cid, baseEntry.value, currentEntry.value)
      } else {
        const compare = (before: unknown, after: unknown, path: string, bandIndex: number | null) => {
          if (before === after) return
          if (typeof after === "number" && typeof before === "number") {
            rows.push({ key: `${cid}:${bandIndex}:${path}`, field: `dyn.${path}`, before, after, bandIndex })
          } else if (after && before && typeof after === "object" && typeof before === "object") {
            for (const [key, value] of Object.entries(after)) {
              const old = (before as Record<string, unknown>)[key]
              if (path === "bands") compare(old, value, "", Number(key))
              else compare(old, value, path ? `${path}.${key}` : key, bandIndex)
            }
          }
        }
        compare(baseEntry.value, currentEntry.value, "", null)
      }
      if (rows.length > 0) {
        diffs.push({
          nodeId: node.id,
          nodeType: nodeLabel(node),
          configId: cid,
          modes: getModesForConfig(node, current.modes, cid),
          rows,
        })
      }
    }
  }
  return diffs
}

export function diffByNode(diffs: NodeDiff[]) {
  const map = new Map<string, NodeDiff[]>()
  for (const diff of diffs) {
    const existing = map.get(diff.nodeId)
    if (existing) existing.push(diff)
    else map.set(diff.nodeId, [diff])
  }
  return map
}

export function totalChangeRows(diffs: NodeDiff[]) {
  return diffs.reduce((sum, diff) => sum + diff.rows.length, 0)
}

export function nodeChangeRows(diffs: NodeDiff[], nodeId: string) {
  return diffs.reduce((sum, diff) => (diff.nodeId === nodeId ? sum + diff.rows.length : sum), 0)
}

export function nodeAffectedModes(diffs: NodeDiff[], nodeId: string) {
  const modes = new Set<string>()
  for (const diff of diffs) {
    if (diff.nodeId === nodeId) diff.modes.forEach((mode) => modes.add(mode))
  }
  return [...modes]
}

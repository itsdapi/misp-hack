import { t, type MessageKey } from "@/i18n"
import type { Point, StudioDocument, TopologyEdge } from "@/lib/types"

/**
 * Layout is computed from topology edges (presentation only).
 * - Each pipeline gets its own horizontal band stacked vertically.
 * - Within each band, nodes flow strictly left -> right by topological rank and
 *   keep horizontal branch lanes so parallel chains stay on straight tracks.
 * - Document.topology always keeps every pipeline's nodes and edges.
 */
const COLUMN_STEP = 190
const LANE_UNIT = 70
const BAND_GAP = 220
const LABEL_OFFSET_Y = -64

function mediaPipelineUuids(doc: StudioDocument): Set<number> {
  const uuids = new Set<number>()
  for (const pipeline of doc.topology.pipelines ?? []) {
    if (typeof pipeline.label === "string" && pipeline.label.startsWith("pipeline-Media")) {
      uuids.add(pipeline.uuid)
    }
  }
  if (uuids.size === 0) {
    // Fallback to the known Media pipeline UUID when pipeline metadata is absent.
    if (doc.topology.edges.some((edge) => edge.pipeline === 0x1408)) uuids.add(0x1408)
  }
  return uuids
}

const PIPELINE_NAME_KEYS: Record<string, MessageKey> = {
  媒体: "pipeline.media",
  录音: "pipeline.recorder",
  系统模式: "pipeline.toneNormal",
  麦克风音效: "pipeline.micEffect",
  蓝牙通话: "pipeline.cvp",
}

function pipelineNameLabel(rawName: string): string {
  const key = PIPELINE_NAME_KEYS[rawName]
  return key ? t(key) : rawName
}

function pipelineShortLabel(rawLabel: string | undefined, uuid: number): string {
  if (rawLabel) {
    const parts = rawLabel.split("##")
    const first = parts[0].replace(/^pipeline-/, "")
    const rawName = parts[1]?.split(".")[0]
    if (first && rawName) {
      const name = pipelineNameLabel(rawName)
      return name === first ? first : `${first} · ${name}`
    }
    return first || `0x${uuid.toString(16)}`
  }
  return `0x${uuid.toString(16)}`
}

/**
 * Nodes participating in the Media pipeline graph (presentation filter only;
 * Document.topology always keeps every pipeline's nodes and edges).
 */
export function mediaPipelineNodeIds(doc: StudioDocument): Set<string> {
  const pipeUuids = mediaPipelineUuids(doc)
  const ids = new Set<string>()
  if (pipeUuids.size > 0) {
    for (const edge of doc.topology.edges) {
      if (edge.pipeline !== undefined && pipeUuids.has(edge.pipeline)) {
        ids.add(edge.source)
        ids.add(edge.target)
      }
    }
  }
  for (const node of doc.topology.nodes) {
    if (Object.keys(node.config).length > 0) ids.add(node.id)
  }
  if (ids.size === 0) {
    // Fallback for minimal hand-authored Documents without pipeline metadata.
    return new Set(mediaFocusIds(doc))
  }
  return ids
}

const KNOWN_POSITIONS: Record<string, Point> = {
  Media: { x: 0, y: 0 },
}

function isKnownLayoutName(protocolName: string) {
  return Boolean(KNOWN_POSITIONS[protocolName])
}

/** Legacy fallback for minimal hand-authored Documents without pipeline metadata. */
export function isMediaNode(node: { protocolName?: string; config: Record<string, string> }) {
  const name = node.protocolName ?? ""
  return Boolean(name && (/Media$/.test(name) || isKnownLayoutName(name))) || Object.keys(node.config).length > 0
}

export function isKnownLayoutNode(protocolName: string) {
  return isKnownLayoutName(protocolName)
}

export function mediaFocusIds(doc: StudioDocument): string[] {
  return doc.topology.nodes.filter(isMediaNode).map((node) => node.id)
}

/**
 * Left-to-right layered track layout for a subgraph.
 * 1. Longest-path topological rank per node (cycle-guarded) gives forward
 *    x progression for non-cycle edges.
 * 2. Within each rank column, nodes keep predecessor branch lanes via minimum-
 *    displacement integer lane assignment, so chains stay on straight tracks.
 */
function layoutLayeredTracks(ids: string[], edges: TopologyEdge[]): Record<string, Point> {
  const positions: Record<string, Point> = {}
  if (ids.length === 0) return positions

  const idSet = new Set(ids)
  const order = new Map(ids.map((id, index) => [id, index]))
  const preds = new Map<string, Set<string>>()
  const seenPairs = new Set<string>()
  for (const id of ids) preds.set(id, new Set())
  for (const edge of edges) {
    if (!idSet.has(edge.source) || !idSet.has(edge.target) || edge.source === edge.target) continue
    const key = `${edge.source}→${edge.target}`
    if (seenPairs.has(key)) continue
    seenPairs.add(key)
    preds.get(edge.target)!.add(edge.source)
  }

  const rank = new Map<string, number>()
  const visiting = new Set<string>()
  const calcRank = (id: string): number => {
    const cached = rank.get(id)
    if (cached !== undefined) return cached
    if (visiting.has(id)) return 0
    visiting.add(id)
    let best = 0
    for (const pred of preds.get(id) ?? []) {
      best = Math.max(best, calcRank(pred) + 1)
    }
    visiting.delete(id)
    rank.set(id, best)
    return best
  }
  for (const id of ids) calcRank(id)

  const columns = new Map<number, string[]>()
  for (const id of ids) {
    const r = rank.get(id) ?? 0
    const col = columns.get(r)
    if (col) col.push(id)
    else columns.set(r, [id])
  }
  const ranks = [...columns.keys()].sort((a, b) => a - b)
  for (const r of ranks) {
    columns.get(r)!.sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0))
  }

  const lane = new Map<string, number>()
  const firstCol = columns.get(ranks[0]) ?? []
  firstCol.forEach((id, i) => {
    lane.set(id, (i - (firstCol.length - 1) / 2) * 2)
  })

  for (const r of ranks.slice(1)) {
    const col = columns.get(r)!
    const desired = new Map<string, number>()
    for (const id of col) {
      const ps = [...(preds.get(id) ?? [])]
      if (ps.length > 0) {
        const sum = ps.reduce((acc, p) => acc + (lane.get(p) ?? 0), 0)
        desired.set(id, sum / ps.length)
      } else {
        desired.set(id, 0)
      }
    }
    const sortedCol = [...col].sort(
      (a, b) => (desired.get(a)! - desired.get(b)!) || ((order.get(a) ?? 0) - (order.get(b) ?? 0))
    )
    let bestK = 0
    let bestCost = Infinity
    const span = sortedCol.length * 2 + 16
    for (let k = -span; k <= span; k++) {
      let cost = Math.abs(k) * 0.05
      sortedCol.forEach((id, i) => {
        cost += Math.abs(i * 2 + k - desired.get(id)!)
      })
      if (cost < bestCost - 1e-9) {
        bestCost = cost
        bestK = k
      }
    }
    sortedCol.forEach((id, i) => lane.set(id, i * 2 + bestK))
  }

  let minY = Infinity
  for (const id of ids) minY = Math.min(minY, (lane.get(id) ?? 0) * LANE_UNIT)
  for (const id of ids) {
    positions[id] = {
      x: (rank.get(id) ?? 0) * COLUMN_STEP,
      y: Math.round((lane.get(id) ?? 0) * LANE_UNIT - minY),
    }
  }
  return positions
}

export interface PipelineBandLayout {
  id: string
  uuid: number
  title: string
  nodeCount: number
  isMedia: boolean
  position: Point
  nodeIds: string[]
}

export interface TopologyLayoutResult {
  positions: Record<string, Point>
  bands: PipelineBandLayout[]
}

/**
 * Compute positions and band headers for every pipeline.
 * Media is placed first; every node belongs to exactly one pipeline band.
 */
export function computeTopologyLayout(doc: StudioDocument): TopologyLayoutResult {
  const nodeIds = new Set(doc.topology.nodes.map((node) => node.id))
  const pipeUuids = mediaPipelineUuids(doc)

  interface RawBand {
    id: string
    uuid: number
    label: string | undefined
    nodeIds: string[]
    edges: TopologyEdge[]
    isMedia: boolean
  }

  const byUuid = new Map<number, RawBand>()
  const unassigned: string[] = []
  for (const pipeline of doc.topology.pipelines ?? []) {
    byUuid.set(pipeline.uuid, {
      id: pipeline.id,
      uuid: pipeline.uuid,
      label: pipeline.label,
      nodeIds: [],
      edges: [],
      isMedia: pipeUuids.has(pipeline.uuid),
    })
  }

  const seenEdgePair = new Set<string>()
  for (const edge of doc.topology.edges) {
    if (!nodeIds.has(edge.source) || !nodeIds.has(edge.target)) continue
    const key = `${edge.pipeline ?? 0}:${edge.source}→${edge.target}`
    if (seenEdgePair.has(key)) continue
    seenEdgePair.add(key)
    const pu = edge.pipeline ?? 0
    let band = byUuid.get(pu)
    if (!band) {
      band = {
        id: `p-${pu.toString(16)}`,
        uuid: pu,
        label: undefined,
        nodeIds: [],
        edges: [],
        isMedia: pipeUuids.has(pu),
      }
      byUuid.set(pu, band)
    }
    band.edges.push(edge)
  }

  for (const band of byUuid.values()) {
    const set = new Set<string>()
    for (const edge of band.edges) {
      set.add(edge.source)
      set.add(edge.target)
    }
    band.nodeIds = [...set]
  }

  // Nodes not referenced by any pipeline edge (hand-authored docs).
  const assignedAll = new Set<string>()
  for (const band of byUuid.values()) for (const id of band.nodeIds) assignedAll.add(id)
  for (const node of doc.topology.nodes) {
    if (!assignedAll.has(node.id)) unassigned.push(node.id)
  }
  if (unassigned.length > 0) {
    const key = -1
    byUuid.set(key, {
      id: "p-unassigned",
      uuid: key,
      label: "unassigned",
      nodeIds: unassigned,
      edges: [],
      isMedia: false,
    })
  }

  const bands = [...byUuid.values()].filter((band) => band.nodeIds.length > 0)
  // Media band first, others in stable uuid order.
  bands.sort((a, b) => {
    if (a.isMedia !== b.isMedia) return a.isMedia ? -1 : 1
    return a.uuid - b.uuid
  })

  const positions: Record<string, Point> = {}
  const bandLayouts: PipelineBandLayout[] = []
  let offsetY = 0

  for (const band of bands) {
    // Restrict edges to nodes inside this band to avoid cross-band pull.
    const localPositions = layoutLayeredTracks(band.nodeIds, band.edges)
    let minX = Infinity
    let maxY = 0
    for (const id of band.nodeIds) {
      const p = localPositions[id] ?? { x: 0, y: 0 }
      minX = Math.min(minX, p.x)
      maxY = Math.max(maxY, p.y)
      positions[id] = { x: p.x, y: p.y + offsetY }
    }
    if (!Number.isFinite(minX)) minX = 0
    const title = band.uuid >= 0
      ? pipelineShortLabel(band.label, band.uuid)
      : t("layout.unassignedPipeline")
    bandLayouts.push({
      id: band.id,
      uuid: band.uuid,
      title: t("layout.bandTitle", { title, count: band.nodeIds.length }),
      nodeCount: band.nodeIds.length,
      isMedia: band.isMedia,
      position: { x: minX, y: offsetY + LABEL_OFFSET_Y },
      nodeIds: band.nodeIds,
    })
    offsetY += maxY + 46 + BAND_GAP
  }

  return { positions, bands: bandLayouts }
}

export function computeLayout(doc: StudioDocument): Record<string, Point> {
  return computeTopologyLayout(doc).positions
}

export function mergePositions(doc: StudioDocument, stored: Record<string, Point>) {
  const fallback = computeLayout(doc)
  const merged: Record<string, Point> = {}
  for (const node of doc.topology.nodes) {
    const pos = stored[node.id] ?? fallback[node.id] ?? { x: 0, y: 0 }
    merged[node.id] = { x: pos.x, y: pos.y }
  }
  return merged
}

export function editableNodeIds(doc: StudioDocument): string[] {
  return doc.topology.nodes
    .filter((node) => Object.keys(node.config).length > 0)
    .map((node) => node.id)
}

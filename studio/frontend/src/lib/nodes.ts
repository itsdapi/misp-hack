import { t, type MessageKey } from "@/i18n"
import type { EqConfig, StudioDocument, TopologyNode, VBassConfig } from "@/lib/types"

export type Branch = "common" | "high" | "low"

export type NodeCategory =
  | "source"
  | "mixer"
  | "eq"
  | "split"
  | "merge"
  | "gain"
  | "dynamic"
  | "effect"
  | "output"
  | "other"

/**
 * Presentation-only node metadata (label role, color branch, icon category).
 * Editability, config kind and config sharing NEVER come from this table; they
 * are derived from node.config -> Document.configs.
 */
export interface NodeMeta {
  role: string
  branch: Branch
  category: NodeCategory
}

interface NodeMetaDef {
  roleKey: MessageKey
  branch: Branch
  category: NodeCategory
}

const NODE_REGISTRY: Record<string, NodeMetaDef> = {
  A2DP_RX7: { roleKey: "node.role.A2DP_RX7", branch: "common", category: "source" },
  MIXER7: { roleKey: "node.role.MIXER7", branch: "common", category: "mixer" },
  Eq0Media: { roleKey: "node.role.Eq0Media", branch: "common", category: "eq" },
  "0xd911": { roleKey: "node.role.0xd911", branch: "common", category: "split" },
  NoiseGateMedia: { roleKey: "node.role.NoiseGateMedia", branch: "common", category: "dynamic" },
  HarmonicMedia: { roleKey: "node.role.HarmonicMedia", branch: "common", category: "effect" },
  StereoWide88E51: { roleKey: "node.role.StereoWide88E51", branch: "common", category: "effect" },
  Vol_BtmMusic: { roleKey: "node.role.Vol_BtmMusic", branch: "common", category: "gain" },
  Gain3Media: { roleKey: "node.role.Gain3Media", branch: "high", category: "gain" },
  DynamicEQMedia: { roleKey: "node.role.DynamicEQMedia", branch: "high", category: "dynamic" },
  EQ74Media: { roleKey: "node.role.EQ74Media", branch: "high", category: "eq" },
  MDRC1Media: { roleKey: "node.role.MDRC1Media", branch: "high", category: "dynamic" },
  EffectDev1Media: { roleKey: "node.role.EffectDev1Media", branch: "high", category: "effect" },
  EQ75Media: { roleKey: "node.role.EQ75Media", branch: "high", category: "eq" },
  Gain4Media: { roleKey: "node.role.Gain4Media", branch: "low", category: "gain" },
  VBassMedia: { roleKey: "node.role.VBassMedia", branch: "low", category: "effect" },
  DynamicMedia: { roleKey: "node.role.DynamicMedia", branch: "low", category: "dynamic" },
  EQ76Media: { roleKey: "node.role.EQ76Media", branch: "low", category: "eq" },
  EQ80Media: { roleKey: "node.role.EQ80Media", branch: "low", category: "eq" },
  MDRC2Media: { roleKey: "node.role.MDRC2Media", branch: "low", category: "dynamic" },
  EffectDev2Media: { roleKey: "node.role.EffectDev2Media", branch: "low", category: "effect" },
  EQ77Media: { roleKey: "node.role.EQ77Media", branch: "low", category: "eq" },
  EnergyDete: { roleKey: "node.role.EnergyDete", branch: "low", category: "dynamic" },
  ChannelMerge: { roleKey: "node.role.ChannelMerge", branch: "common", category: "merge" },
  IIS0_TX1: { roleKey: "node.role.IIS0_TX1", branch: "common", category: "output" },
}

const FALLBACK_META: NodeMetaDef = {
  roleKey: "node.role.fallback",
  branch: "common",
  category: "other",
}

function metaKey(node: TopologyNode): string {
  return node.protocolName || node.type || node.id
}

/** Human-readable label for UI lists/canvas; never used for wire encoding. */
export function nodeLabel(node: TopologyNode): string {
  if (node.protocolName) return node.protocolName
  const meta = nodeMetaFor(node)
  if (meta.category !== "other") return meta.role
  return node.type || node.id
}

export function nodeMeta(key: string): NodeMeta {
  const def = NODE_REGISTRY[key] ?? FALLBACK_META
  return { role: t(def.roleKey), branch: def.branch, category: def.category }
}

export function nodeMetaFor(node: TopologyNode): NodeMeta {
  return nodeMeta(metaKey(node))
}

export function branchEdgeColor(branch: Branch) {
  if (branch === "high") return "var(--chart-1)"
  if (branch === "low") return "var(--chart-3)"
  return "var(--muted-foreground)"
}

/* ---------- Config access driven by Document.configs ---------- */

export type NodeConfigView =
  | { kind: "eq"; configId: string; config: EqConfig }
  | { kind: "dynamic_eq"; configId: string; config: import("./dynamics").DynamicEQ }
  | { kind: import("./media-effects").MediaKind; configId: string; config: import("./media-effects").MediaValue }
  | { kind: "mdrc"; configId: string; config: import("./dynamics").MDRC }
  | { kind: "vbass"; configId: string; config: VBassConfig }
  | { kind: "readonly"; configId: null; config: null }

/** Resolve the config a node references in a given mode, typed by config.kind. */
export function resolveNodeConfig(
  doc: StudioDocument,
  node: TopologyNode,
  mode: string
): NodeConfigView {
  const cid = node.config[mode]
  if (!cid) return { kind: "readonly", configId: null, config: null }
  const entry = doc.configs[cid]
  if (!entry) return { kind: "readonly", configId: null, config: null }
  if (entry.kind === "eq") return { kind: "eq", configId: cid, config: entry.value }
  if (entry.kind === "dynamic_eq") return { kind: "dynamic_eq", configId: cid, config: entry.value }
  if (entry.kind === "mdrc") return { kind: "mdrc", configId: cid, config: entry.value }
  if (entry.kind === "vbass") return { kind: "vbass", configId: cid, config: entry.value }
  return { kind: entry.kind, configId: cid, config: entry.value }
}

export function isNodeEditable(doc: StudioDocument, node: TopologyNode, mode: string): boolean {
  return resolveNodeConfig(doc, node, mode).config !== null
}

/**
 * Return the real bypass value only when the config carries an explicit 0/1.
 * Missing or non-binary raw values (legacy JSON or preserved unknown bytes)
 * must not be guessed or made switchable in the UI.
 */
export function editableBypassValue(config: unknown): 0 | 1 | null {
  if (!config || typeof config !== "object" || Array.isArray(config) || !("is_bypass" in config)) {
    return null
  }
  const bypass = (config as { is_bypass?: unknown }).is_bypass
  return bypass === 0 || bypass === 1 ? bypass : null
}

export type BaselineConfigView =
  | { kind: "eq"; configId: string; config: EqConfig }
  | { kind: "dynamic_eq"; configId: string; config: import("./dynamics").DynamicEQ }
  | { kind: import("./media-effects").MediaKind; configId: string; config: import("./media-effects").MediaValue }
  | { kind: "mdrc"; configId: string; config: import("./dynamics").MDRC }
  | { kind: "vbass"; configId: string; config: VBassConfig }
  | { kind: "none"; configId: null; config: null }

/** Resolve the baseline counterpart of a node's config (read-only reference). */
export function resolveBaselineNodeConfig(
  baseline: StudioDocument,
  nodeId: string,
  mode: string,
  preferredConfigId?: string | null
): BaselineConfigView {
  const baseNode = baseline.topology.nodes.find((node) => node.id === nodeId)
  const preferred = preferredConfigId && baseline.configs[preferredConfigId] ? preferredConfigId : null
  const cid =
    preferred ??
    baseNode?.config[mode] ??
    baseNode?.config[baseline.modes[0]] ??
    null
  const entry = cid ? baseline.configs[cid] : undefined
  if (!cid || !entry) return { kind: "none", configId: null, config: null }
  if (entry.kind === "eq") return { kind: "eq", configId: cid, config: entry.value }
  if (entry.kind === "dynamic_eq") return { kind: "dynamic_eq", configId: cid, config: entry.value }
  if (entry.kind === "mdrc") return { kind: "mdrc", configId: cid, config: entry.value }
  if (entry.kind === "vbass") return { kind: "vbass", configId: cid, config: entry.value }
  return { kind: entry.kind, configId: cid, config: entry.value }
}

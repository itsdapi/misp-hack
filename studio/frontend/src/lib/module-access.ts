import type { StudioDocument } from "./types"
import stock from "./demo-stock.json"

const profile = stock as unknown as StudioDocument
const catalog = new Map(profile.topology.nodes.map(node => [node.id, node]))
const visibleViews = new WeakMap<StudioDocument, StudioDocument>()
// Session-only metadata survives Immer edits but cannot be supplied by JSON.
const inherited = Symbol("inheritedConfigIds")
type Workspace = StudioDocument & { [inherited]?: Set<string> }

export function withModuleDefaults(doc: Workspace): StudioDocument {
  if (doc[inherited] || doc.device.model !== profile.device.model ||
      doc.device.profileId !== profile.device.profileId) return doc
  const ids = new Set<string>()
  const configs = { ...doc.configs }
  const nodes = doc.topology.nodes.map(node => {
    const ref = catalog.get(node.id)
    if (!ref || node.uuid !== ref.uuid || node.subid !== ref.subid ||
        node.protocolName !== ref.protocolName ||
        Object.entries(node.config).some(([mode, cid]) => ref.config[mode] !== cid)) return node
    let config = node.config
    for (const mode of doc.modes) {
      const cid = ref.config[mode]
      const entry = profile.configs[cid]
      if (node.config[mode] || !entry || doc.configs[cid] || entry.kind === "eq" || entry.kind === "vbass") continue
      ids.add(cid)
      configs[cid] = entry
      config = { ...config, [mode]: cid }
    }
    return config === node.config ? node : { ...node, config }
  })
  if (!ids.size) return doc
  const workspace: Workspace = { ...doc, configs, topology: { ...doc.topology, nodes }, [inherited]: ids }
  return workspace
}

function excluding(doc: StudioDocument, excluded: Set<string>): StudioDocument {
  if (!excluded.size) return doc
  const configs = { ...doc.configs }
  for (const id of excluded) delete configs[id]
  const nodes = doc.topology.nodes.map(node => {
    if (!Object.values(node.config).some(id => excluded.has(id))) return node
    const config = Object.fromEntries(Object.entries(node.config).filter(([, id]) => !excluded.has(id)))
    return { ...node, config }
  })
  return { ...doc, configs, topology: { ...doc.topology, nodes } }
}

// Omit untouched defaults from saves and device operations, including after
// undo/reset. Existing entries always belong to the project.
export function isReferenceValue(doc: Workspace, id: string) {
  return !!doc[inherited]?.has(id) &&
    JSON.stringify(doc.configs[id]) === JSON.stringify(profile.configs[id])
}

export function projectModules(doc: Workspace): StudioDocument {
  const ids = doc[inherited]
  if (!ids) return doc
  return excluding(doc, new Set([...ids].filter(id => isReferenceValue(doc, id))))
}

export function isUnverifiedKind(kind: string | undefined) {
  return kind === "vbass"
}

// Editor view only. Use projectModules for persistence and device operations.
export function visibleModules(doc: StudioDocument, unverified: boolean): StudioDocument {
  if (unverified) return doc
  const cached = visibleViews.get(doc)
  if (cached) return cached
  const excluded = new Set(Object.keys(doc.configs).filter(id => isUnverifiedKind(doc.configs[id].kind)))
  const view = excluding(doc, excluded)
  visibleViews.set(doc, view)
  return view
}

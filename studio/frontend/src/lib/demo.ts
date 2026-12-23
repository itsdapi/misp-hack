import { t } from "@/i18n"
import stockSnapshot from "@/lib/demo-stock.json"
import { DEMO_SHA256 } from "@/lib/types"
import type { Band, StudioDocument } from "@/lib/types"

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

/** Stock snapshot generated from the stock stream.bin via misp.worker.load_stream. */
const STOCK_DOCUMENT = stockSnapshot as unknown as StudioDocument

function nodeByProtocol(doc: StudioDocument, name: string) {
  return doc.topology.nodes.find((node) => node.protocolName === name) ?? null
}

function applyDemoEdits(doc: StudioDocument) {
  const editEq = (
    protocolName: string,
    mode: string,
    fn: (bands: Band[], value: { global_gain: number }) => void
  ) => {
    const node = nodeByProtocol(doc, protocolName)
    const cid = node?.config[mode]
    if (!cid) return
    const entry = doc.configs[cid]
    if (entry?.kind !== "eq") return
    fn(entry.value.bands, entry.value)
  }

  // EQ75Media：分模式配置，标准与 BASS 各自独立调整。
  editEq("EQ75Media", "standard", (bands) => {
    Object.assign(bands[0], { freq: 18000, gain_db: 4.2, q: 2.4 })
    Object.assign(bands[5], { gain_db: 1.8, q: 1.4 })
  })
  editEq("EQ75Media", "bass", (bands) => {
    Object.assign(bands[6], { freq: 3200, gain_db: 2.6, q: 1.6 })
    Object.assign(bands[8], { gain_db: -1.5, q: 1.8 })
  })

  // EQ74Media 与 EQ77Media：物理块共享，修改同时影响 standard / BASS。
  editEq("EQ74Media", "standard", (bands) => {
    Object.assign(bands[0], { gain_db: 2.5 })
  })
  editEq("EQ77Media", "standard", (bands) => {
    Object.assign(bands[1], { gain_db: -2.4, q: 2.0 })
  })

  // VBassMedia：普通配置项，开启虚拟低音试试。
  const vbassNode = nodeByProtocol(doc, "VBassMedia")
  const vbassCid = vbassNode?.config.standard
  const vbassEntry = vbassCid ? doc.configs[vbassCid] : undefined
  if (vbassEntry?.kind === "vbass") {
    vbassEntry.value.is_bypass = 0
    vbassEntry.value.ratio = 45
  }
}

export interface DemoProject {
  document: StudioDocument
  baseline: StudioDocument
}

export function createDemoProject(): DemoProject {
  const baseline = clone(STOCK_DOCUMENT)
  baseline.name = t("demo.baselineName")
  baseline.device = { ...baseline.device, sourceSha256: DEMO_SHA256 }

  const document = clone(baseline)
  document.name = t("demo.projectName")
  applyDemoEdits(document)

  return { document, baseline }
}

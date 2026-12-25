import { t } from "@/i18n"

import type { SnapshotSummary } from "@/lib/snapshots"

export const DOCUMENT_FORMAT = "misp-studio"
export const DOCUMENT_VERSION = 2
export const DEMO_SHA256 = "0".repeat(64)

export interface Band {
  freq: number
  gain_db: number
  q: number
  iir_type: number
}

export interface EqConfig {
  global_gain: number
  bands: Band[]
}

export interface VBassConfig {
  is_bypass: number
  ratio: number
  boost: number
  fc: number
  keep_low_freq: number
}

/** A configuration entry in Document.configs; kind selects value schema/editor. */
export type ConfigEntry =
  | { kind: "eq"; value: EqConfig }
  | { kind: "vbass"; value: VBassConfig }

export interface TopologyNode {
  /** Stable node instance ID; never used as a protocol/wire name. */
  id: string
  type: string
  /** Protocol (wire) name from firmware section 2; empty string for unnamed graph nodes. */
  protocolName?: string
  uuid?: number
  subid?: number
  /** Mode -> configId reference. Empty map means read-only in this Document. */
  config: Record<string, string>
}

export interface TopologyEdge {
  source: string
  target: string
  id?: string
  pipeline?: number
  sourcePort?: number
  targetPort?: number
  order?: number
}

export interface TopologyPipeline {
  id: string
  uuid: number
  label?: string
}

export interface DeviceInfo {
  model: string
  sourceSha256: string
  profileId?: string
  [key: string]: unknown
}

export interface StudioDocument {
  format: typeof DOCUMENT_FORMAT
  version: typeof DOCUMENT_VERSION
  name: string
  device: DeviceInfo
  modes: string[]
  topology: {
    nodes: TopologyNode[]
    edges: TopologyEdge[]
    pipelines?: TopologyPipeline[]
  }
  configs: Record<string, ConfigEntry>
}

export type BaselineKind = "firmware" | "snapshot" | "demo"
export type CompareMode = "A" | "B"
export type HardwareDialogMode = "extract" | "flash" | null

export type HardwareJobKind = "extract" | "flash"
export type HardwareStage = "preparing" | "elevating" | "running" | "finishing" | "done" | "error"

export interface HardwareTask {
  kind: HardwareJobKind
  stage: HardwareStage
  jobPath: string | null
  lines: string[]
  message: string
  error: string | null
  warnings: string[]
}

export interface FlashBuildSector {
  sector: number
  offset: number
  changedBytes: number
  sha256: string
  file: string
}

export interface FlashBuildResult {
  name: string
  artifactDir: string
  planPath: string
  planSha256: string
  manifestPath: string | null
  baseline: {
    path: string
    originalPath: string
    size: number
    sha256: string
    streamSha256: string
  }
  target: {
    path: string
    size: number
    sha256: string
  }
  stream: {
    path: string
    size: number
    sha256: string
    changedBytes: number
    sectors: number[]
  }
  sectors: FlashBuildSector[]
  changedBytes: number
  roundtrip: boolean
  verified: boolean
}

export interface LoadFirmwareResponse {
  document: StudioDocument
  source: {
    path: string
    kind: "image" | "stream"
    size: number
    sha256: string
  }
  baseline: {
    path: string
    size: number
    sha256: string
  } | null
  streamPath: string
}

export interface ExtractFinishResponse {
  document: StudioDocument
  source: {
    path: string
    kind: "image"
    size: number
    sha256: string
  }
  baseline: { path: string; size: number; sha256: string }
  streamPath: string
  backup1: string
  backup2: string
  jobPath: string
  logPath: string
  normalModeRestored: boolean | null
  warnings: string[]
}

export interface FlashFinishResponse {
  verified: boolean
  jobPath: string
  planPath: string
  artifactDir: string
  baselineSha256: string
  targetSha256: string
  sectors: { offset: number; sector: number }[]
  capturesDir: string
  logPath: string
  normalModeRestored: boolean | null
  warnings: string[]
}

export interface HardwareJobDescriptor {
  op: string
  jobPath: string
  jobDir: string
  progressPath: string
  resultPath: string
  backupDir?: string
  artifactDir?: string
  planPath?: string
  offsets?: number[]
  targetSha256?: string
}

export const SOUND_FLASH_SECTORS: number[] = [
  0x119000, 0x11a000, 0x11b000, 0x11c000, 0x11d000, 0x11e000,
]

export interface SoundFlashBuild {
  kind: "workspace" | "snapshot"
  snapshotId: string | null
  label: string
  targetImagePath: string
  targetSha256: string
  baselineImagePath: string
  /** Exact Document used to build (or snapshot provenance) — bound by reference/value. */
  document: StudioDocument
  baselineDocument: StudioDocument | null
  changedStreamBytes: number
  offsets: number[]
  sectorSize: number
}

export interface SoundFlashFinishResponse {
  verified: boolean
  jobPath: string
  jobDir: string
  targetSha256: string
  offsets: number[]
  sectorCount: number
  sectorSize: number
  logPath: string
  normalModeRestored: boolean | null
  warnings: string[]
  snapshotId: string | null
  snapshotSaved: boolean
}

export interface ViewedSnapshot {
  meta: SnapshotSummary
  document: StudioDocument
  baselineDocument: StudioDocument | null
  baselinePath: string
  sourcePath: string
  targetImagePath: string
}

export interface SnapshotLoadResponse {
  meta: SnapshotSummary
  document: StudioDocument
  baselineDocument: StudioDocument
  baselinePath: string
  sourcePath: string
  targetImagePath: string
}

export interface Point {
  x: number
  y: number
}

export interface UiState {
  selectedNodeId: string | null
  selectedBandIndex: number
  mode: string
  compare: CompareMode
  splitRatio: number
  nodeRailWidth: number
  nodeRailCollapsed: boolean
  nodePositions: Record<string, Point>
  showReference: boolean
  modSheetOpen: boolean
  snapshotDrawerOpen: boolean
  hardwareDialog: HardwareDialogMode
  previewNoticeOpen: boolean
}

export type UnsavedIntent =
  | { type: "close-project" }
  | { type: "close-window" }
  | { type: "load-demo" }
  | { type: "open-project"; label?: string }
  | { type: "import-firmware" }

export type PreviewStatus = "applied" | "partial" | "failed" | "noop"

export interface PreviewSkippedField {
  node: string
  type?: string
  fields: string[]
  reason: string
}

export interface PreviewNodeScope {
  id: string
  name?: string
  type: string
  configId: string
  fields: string[]
}

export interface PreviewBatches {
  total: number
  attempted: number
  applied: number
}

export interface PreviewDeviceInfo {
  protocolVer?: number | null
  sdkName?: string | null
  max_buffer_size?: number | null
  support_node_merge?: number | null
  comm_type?: string | null
}

export interface PreviewResponse {
  status: PreviewStatus
  mode: string
  recordCount: number
  nodes: PreviewNodeScope[]
  skipped: PreviewSkippedField[]
  readonlyNodeCount: number
  batches: PreviewBatches
  error: string | null
  warnings: string[]
  device?: PreviewDeviceInfo | null
}

export interface PreviewPending {
  mode: string
  side: "A" | "B"
}

export interface LastPreview extends PreviewResponse {
  at: number
  side: "A" | "B"
  stale: boolean
  staleReason?: string | null
}

export interface StudioResponse<T = unknown> {
  ok: boolean
  data?: T
  error?: string
  code?: string
}

export function modeLabel(mode: string) {
  if (mode === "standard") return t("mode.standard")
  if (mode === "bass") return t("mode.bass")
  return mode.toUpperCase()
}

export function baselineLabel(kind: BaselineKind) {
  if (kind === "firmware") return t("baseline.firmware")
  if (kind === "snapshot") return t("baseline.snapshot")
  return t("baseline.demo")
}

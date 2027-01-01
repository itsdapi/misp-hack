import { formatList, t, type MessageKey } from "../i18n/index.ts"
import type { StudioResponse } from "./types.ts"

export type ConnectionPhase =
  | "idle"
  | "probing"
  | "ready"
  | "not_found"
  | "multiple"
  | "busy"
  | "silent"
  | "error"
  | "browser"

export type ProbeState = "ready" | "not_found" | "multiple" | "busy" | "silent" | "error"

export interface SpeakerBasicInfo {
  protocolVer: number
  progCrc: string
  sdkName: string
  pid: string
  vid: string
  max_buffer_size: number
  support_node_merge: number
  comm_type: string
}

export interface HardwareConnection {
  phase: ConnectionPhase
  ports: string[]
  info: SpeakerBasicInfo | null
  error: string | null
}

export type UsbDeviceCheck =
  | { state: "normal-shared" | "normal"; busid?: string }
  | { state: "uboot" }
  | { state: "error"; error: string }

export function usbDeviceCheckDetail(check: UsbDeviceCheck | null): string {
  if (check?.state === "normal-shared" || check?.state === "normal") return t("hw.check.stateNormal", { busid: check.busid ?? "—" })
  if (check?.state === "uboot") return t("hw.check.stateUboot")
  if (check?.state === "error") return check.error
  return t("hw.check.hint")
}

export function speakerConnectionInstruction(): string {
  return t("hw.instruction.speaker")
}

export function readOnlyProbeNotice(): string {
  return t("hw.probe.readOnlyNotice")
}

const CONNECTION_LABEL_KEYS: Record<ConnectionPhase, MessageKey> = {
  idle: "hw.connLabel.idle",
  probing: "hw.connLabel.probing",
  ready: "hw.connLabel.ready",
  not_found: "hw.connLabel.not_found",
  multiple: "hw.connLabel.multiple",
  busy: "hw.connLabel.busy",
  silent: "hw.connLabel.silent",
  error: "hw.connLabel.error",
  browser: "hw.connLabel.browser",
}

export function emptyConnection(phase: ConnectionPhase = "idle"): HardwareConnection {
  return { phase, ports: [], info: null, error: null }
}

export function connectionLabel(phase: ConnectionPhase): string {
  return t(CONNECTION_LABEL_KEYS[phase])
}

export function connectionHint(connection: HardwareConnection): string {
  switch (connection.phase) {
    case "idle":
      return t("hw.connHint.idle")
    case "probing":
      return t("hw.connHint.probing")
    case "ready":
      return t("hw.connHint.ready")
    case "not_found":
      return t("hw.connHint.notFound")
    case "multiple":
      return t("hw.connHint.multiple", { ports: formatList(connection.ports) })
    case "busy":
      return t("hw.connHint.busy")
    case "silent":
      return t("hw.connHint.silent")
    case "error":
      return connection.error
        ? t("hw.connHint.error", { error: connection.error })
        : t("hw.connHint.errorGeneric")
    case "browser":
      return t("hw.connHint.browser")
  }
}

export function connectionBadgeVariant(
  phase: ConnectionPhase
): "success" | "warning" | "destructive" | "outline" | "amber" {
  if (phase === "ready") return "success"
  if (phase === "probing") return "amber"
  if (phase === "multiple" || phase === "busy" || phase === "silent") return "warning"
  if (phase === "error") return "destructive"
  return "outline"
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

function parseBasicInfo(value: unknown): SpeakerBasicInfo | null {
  if (!isRecord(value)) return null
  if (
    typeof value.protocolVer !== "number" ||
    typeof value.progCrc !== "string" ||
    typeof value.sdkName !== "string" ||
    typeof value.pid !== "string" ||
    typeof value.vid !== "string" ||
    typeof value.max_buffer_size !== "number" ||
    typeof value.support_node_merge !== "number" ||
    typeof value.comm_type !== "string"
  ) {
    return null
  }
  return {
    protocolVer: value.protocolVer,
    progCrc: value.progCrc,
    sdkName: value.sdkName,
    pid: value.pid,
    vid: value.vid,
    max_buffer_size: value.max_buffer_size,
    support_node_merge: value.support_node_merge,
    comm_type: value.comm_type,
  }
}

const PROBE_STATES: readonly ProbeState[] = [
  "ready",
  "not_found",
  "multiple",
  "busy",
  "silent",
  "error",
]

function isProbeState(value: unknown): value is ProbeState {
  return typeof value === "string" && (PROBE_STATES as readonly string[]).includes(value)
}

/** Route the worker's `probe_speaker` data into a UI-safe connection state. */
export function routeProbeResult(data: unknown): HardwareConnection {
  if (!isRecord(data) || !isProbeState(data.state)) {
    return {
      phase: "error",
      ports: [],
      info: null,
      error: t("hw.error.unrecognizedProbe"),
    }
  }
  const ports = Array.isArray(data.ports)
    ? data.ports.filter((port): port is string => typeof port === "string")
    : []
  const error = typeof data.error === "string" && data.error.trim() ? data.error.trim() : null
  if (data.state === "ready") {
    const info = parseBasicInfo(data.info)
    if (!info) {
      return {
        phase: "error",
        ports,
        info: null,
        error: t("hw.error.incompleteInfo"),
      }
    }
    return { phase: "ready", ports, info, error: null }
  }
  return { phase: data.state, ports, info: null, error }
}

export function classifyHardwareError(raw: string): string {
  const text = raw.trim() || t("hw.error.generic")
  const lower = text.toLowerCase()
  if (lower.includes("access denied") || lower.includes("access is denied") || lower.includes("permission")) {
    return t("hw.error.permission", { text })
  }
  if (lower.includes("device connection") || lower.includes("3654:4655")) {
    return t("hw.error.deviceConnection", { text })
  }
  if (
    lower.includes("differs") ||
    lower.includes("mismatch") ||
    lower.includes("pss") ||
    lower.includes("does not match") ||
    lower.includes("do not match") ||
    lower.includes("changed")
  ) {
    return t("hw.error.verification", { text })
  }
  return text
}

export function hardwareJobRunError(
  response: Pick<StudioResponse<unknown>, "ok" | "code" | "error">
): string | null {
  if (response.ok) return null
  if (response.code === "elevation_cancelled") return t("hw.error.uacCancelled")
  return response.error?.trim() || t("hw.error.launchElevated")
}

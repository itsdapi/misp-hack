import type { HardwareTask } from "@/lib/types"

/**
 * Device flow mutual exclusion (local RAM Preview vs elevated extract/flash).
 *
 * Unlike store flags (`previewRunning`, `hardwareTask`) that are set after file
 * pickers return, this synchronous lock is acquired on button click and held
 * across picker dialogs and offline build preparation so two hardware flows
 * cannot overlap. Pure module (no store import) to avoid dependency cycles.
 */
export type DeviceFlowKind = "preview" | "extract" | "flash"
export type DeviceBusyReason = "preview_running" | "hardware_running"

export interface DeviceFlowSnapshot {
  previewRunning: boolean
  hardwareTask: HardwareTask | null
  connectionPhase?: string
}

const ACTIVE_TASK_STAGES = new Set(["preparing", "elevating", "running", "finishing"])
let activeFlow: DeviceFlowKind | null = null

export function isHardwareTaskActive(task: HardwareTask | null): boolean {
  return Boolean(task && ACTIVE_TASK_STAGES.has(task.stage))
}

export function currentDeviceFlow(): DeviceFlowKind | null {
  return activeFlow
}

export function tryAcquireDeviceFlow(
  kind: DeviceFlowKind,
  state: DeviceFlowSnapshot
): DeviceBusyReason | null {
  if (activeFlow !== null || state.previewRunning) {
    return activeFlow === "preview" || state.previewRunning ? "preview_running" : "hardware_running"
  }
  if (isHardwareTaskActive(state.hardwareTask) || state.connectionPhase === "probing") {
    return "hardware_running"
  }
  activeFlow = kind
  return null
}

export function releaseDeviceFlow(kind: DeviceFlowKind): void {
  if (activeFlow === kind) activeFlow = null
}

export function canProbeConnection(state: {
  connectionPhase: string
  previewRunning: boolean
  hardwareTask: HardwareTask | null
}): boolean {
  if (activeFlow !== null || state.previewRunning) return false
  if (state.connectionPhase === "probing" || isHardwareTaskActive(state.hardwareTask)) return false
  return true
}

/** Test-only reset for isolated unit tests. */
export function resetDeviceFlowsForTests(): void {
  activeFlow = null
}

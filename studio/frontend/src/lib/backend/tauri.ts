import { t } from "@/i18n"
import type { StudioResponse } from "@/lib/types"
import type {
  DialogPick,
  DirectoryDialogOptions,
  HardwareJobProgress,
  HardwareJobRun,
  OpenDialogOptions,
  SaveDialogOptions,
  StudioBackend,
} from "@/lib/backend/types"

export function isTauriRuntime() {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window
}

/**
 * Calls the Tauri 2 command registered in studio/src-tauri:
 *   invoke('studio_request', { request: { op, payload } })
 * The Rust side resolves to { ok: true, data } or { ok: false, error }.
 */
export async function studioRequest<T = unknown>(
  op: string,
  payload: unknown
): Promise<StudioResponse<T>> {
  if (!isTauriRuntime()) {
    return { ok: false, error: t("backend.desktopOnly") }
  }
  try {
    const { invoke } = await import("@tauri-apps/api/core")
    const response = await invoke<StudioResponse<T>>("studio_request", {
      request: { op, payload },
    })
    if (!response || typeof response !== "object" || typeof response.ok !== "boolean") {
      return { ok: false, error: t("backend.invalidResponse") }
    }
    return response
  } catch (error) {
    return {
      ok: false,
      error: t("backend.commandFailed", {
        message: error instanceof Error ? error.message : String(error),
      }),
    }
  }
}

export async function chooseOpenFile(options: OpenDialogOptions): Promise<DialogPick> {
  if (!isTauriRuntime()) {
    return { cancelled: false, error: t("backend.fileDialogOnly") }
  }
  try {
    const { open } = await import("@tauri-apps/plugin-dialog")
    const selected = await open({
      title: options.title,
      multiple: false,
      directory: false,
      filters: options.filters,
    })
    if (selected === null || selected === undefined) return { cancelled: true }
    const path = Array.isArray(selected) ? selected[0] : selected
    if (!path) return { cancelled: true }
    return { cancelled: false, path: String(path) }
  } catch (error) {
    return {
      cancelled: false,
      error: t("backend.openFileDialogFailed", {
        message: error instanceof Error ? error.message : String(error),
      }),
    }
  }
}

export async function chooseSaveFile(options: SaveDialogOptions): Promise<DialogPick> {
  if (!isTauriRuntime()) {
    return { cancelled: false, error: t("backend.fileDialogOnly") }
  }
  try {
    const { save } = await import("@tauri-apps/plugin-dialog")
    const selected = await save({
      title: options.title,
      defaultPath: options.defaultPath,
      filters: options.filters,
    })
    if (!selected) return { cancelled: true }
    return { cancelled: false, path: String(selected) }
  } catch (error) {
    return {
      cancelled: false,
      error: t("backend.saveFileDialogFailed", {
        message: error instanceof Error ? error.message : String(error),
      }),
    }
  }
}

export async function chooseDirectory(options: DirectoryDialogOptions): Promise<DialogPick> {
  if (!isTauriRuntime()) {
    return { cancelled: false, error: t("backend.directoryDialogOnly") }
  }
  try {
    const { invoke } = await import("@tauri-apps/api/core")
    const acceptanceDirectory = await invoke<string | null>("hardware_e2e_extract_directory")
    if (acceptanceDirectory) return { cancelled: false, path: acceptanceDirectory }
    const { open } = await import("@tauri-apps/plugin-dialog")
    const selected = await open({
      title: options.title,
      multiple: false,
      directory: true,
    })
    if (selected === null || selected === undefined) return { cancelled: true }
    const path = Array.isArray(selected) ? selected[0] : selected
    if (!path) return { cancelled: true }
    return { cancelled: false, path: String(path) }
  } catch (error) {
    return {
      cancelled: false,
      error: t("backend.dirDialogFailed", {
        message: error instanceof Error ? error.message : String(error),
      }),
    }
  }
}

function parseEnvelope<T>(value: unknown): StudioResponse<T> {
  if (!value || typeof value !== "object") {
    return { ok: false, error: t("backend.invalidResponse") }
  }
  return value as StudioResponse<T>
}

async function invokeDesktop<T>(command: string, args: Record<string, unknown>): Promise<StudioResponse<T>> {
  if (!isTauriRuntime()) {
    return { ok: false, error: t("backend.desktopOnly") }
  }
  try {
    const { invoke } = await import("@tauri-apps/api/core")
    const response = await invoke<unknown>(command, args)
    return parseEnvelope<T>(response)
  } catch (error) {
    return {
      ok: false,
      error: t("backend.commandFailed", {
        message: error instanceof Error ? error.message : String(error),
      }),
    }
  }
}

export async function runHardwareJob(jobPath: string): Promise<StudioResponse<HardwareJobRun>> {
  return invokeDesktop<HardwareJobRun>("run_hardware_job", { jobPath })
}

export async function readJobProgress(jobPath: string): Promise<StudioResponse<HardwareJobProgress>> {
  return invokeDesktop<HardwareJobProgress>("read_job_progress", { jobPath })
}

export const tauriBackend: StudioBackend = {
  runtime: "tauri",
  request: studioRequest,
  pickOpen: chooseOpenFile,
  pickSave: chooseSaveFile,
  pickDirectory: chooseDirectory,
  runHardwareJob,
  readJobProgress,
}

import { t } from "@/i18n"
import type { StudioResponse } from "@/lib/types"

export interface DialogFilter {
  name: string
  extensions: string[]
}

export type DialogPick =
  | { cancelled: true }
  | { cancelled: false; path: string }
  | { cancelled: false; error: string }

export interface OpenDialogOptions {
  title: string
  filters?: DialogFilter[]
}

export interface SaveDialogOptions {
  title: string
  defaultPath?: string
  filters?: DialogFilter[]
}

export interface DirectoryDialogOptions {
  title: string
}

export interface HardwareJobRun {
  jobPath: string
  exitCode: number
}

export interface HardwareJobProgress {
  jobPath: string
  lines: string[]
  done: boolean
}

/**
 * Frontend runtime boundary. Tauri forwards `{op,payload}` to `studio_request`
 * (Python worker over stdio, no HTTP); browser only supports local file picks
 * and downloads, never firmware/stream IO.
 */
export interface StudioBackend {
  runtime: "browser" | "tauri"
  request<T = unknown>(op: string, payload: unknown): Promise<StudioResponse<T>>
  pickOpen(options: OpenDialogOptions): Promise<DialogPick>
  pickSave(options: SaveDialogOptions): Promise<DialogPick>
  pickDirectory(options: DirectoryDialogOptions): Promise<DialogPick>
  runHardwareJob(jobPath: string): Promise<StudioResponse<HardwareJobRun>>
  readJobProgress(jobPath: string): Promise<StudioResponse<HardwareJobProgress>>
}

export const JSON_FILTER: DialogFilter = {
  get name() {
    return t("dialog.filter.json")
  },
  extensions: ["json"],
}
export const FIRMWARE_FILTER: DialogFilter = {
  get name() {
    return t("dialog.filter.firmware")
  },
  extensions: ["bin", "img", "fw"],
}

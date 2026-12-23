import { browserBackend } from "@/lib/backend/browser"
import { isTauriRuntime, tauriBackend } from "@/lib/backend/tauri"
import type { StudioBackend } from "@/lib/backend/types"

export function getBackend(): StudioBackend {
  return isTauriRuntime() ? tauriBackend : browserBackend
}

export type {
  DialogFilter,
  DialogPick,
  DirectoryDialogOptions,
  HardwareJobProgress,
  HardwareJobRun,
  OpenDialogOptions,
  SaveDialogOptions,
  StudioBackend,
} from "@/lib/backend/types"
export { FIRMWARE_FILTER, JSON_FILTER } from "@/lib/backend/types"

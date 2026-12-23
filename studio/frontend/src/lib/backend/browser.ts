import { t } from "@/i18n"
import type { StudioResponse } from "@/lib/types"
import type {
  DialogPick,
  HardwareJobProgress,
  HardwareJobRun,
  StudioBackend,
} from "@/lib/backend/types"

export const browserBackend: StudioBackend = {
  runtime: "browser",
  async request<T = unknown>(_op: string, _payload: unknown): Promise<StudioResponse<T>> {
    return { ok: false, error: t("backend.desktopOnly") }
  },
  async pickOpen(): Promise<DialogPick> {
    return { cancelled: false, error: t("backend.fileDialogOnly") }
  },
  async pickSave(): Promise<DialogPick> {
    return { cancelled: false, error: t("backend.fileDialogOnly") }
  },
  async pickDirectory(): Promise<DialogPick> {
    return { cancelled: false, error: t("backend.directoryDialogOnly") }
  },
  async runHardwareJob(): Promise<StudioResponse<HardwareJobRun>> {
    return { ok: false, error: t("backend.desktopOnly") }
  },
  async readJobProgress(): Promise<StudioResponse<HardwareJobProgress>> {
    return { ok: false, error: t("backend.desktopOnly") }
  },
}

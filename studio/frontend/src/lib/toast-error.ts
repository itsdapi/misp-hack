import { CopyIcon } from "lucide-react"
import { createElement } from "react"
import { toast } from "sonner"

import { t } from "@/i18n"
import { isTauriRuntime } from "@/lib/backend/tauri"

function copyWithSelection(text: string) {
  const focused = document.activeElement
  const field = document.createElement("textarea")
  field.value = text
  field.readOnly = true
  field.style.position = "fixed"
  field.style.opacity = "0"
  document.body.append(field)
  try {
    field.select()
    return document.execCommand("copy")
  } catch {
    return false
  } finally {
    field.remove()
    if (focused instanceof HTMLElement && focused.isConnected) {
      focused.focus({ preventScroll: true })
    }
  }
}

export async function copyError(title: string, description?: string) {
  const text = description ? `${title}\n${description}` : title
  try {
    let copied = false
    if (isTauriRuntime()) {
      const { invoke } = await import("@tauri-apps/api/core")
      copied = await invoke<boolean>("write_clipboard_text", { text })
    }
    if (!copied) {
      try {
        await navigator.clipboard.writeText(text)
      } catch (error) {
        if (!copyWithSelection(text)) throw error
      }
    }
  } catch (error) {
    toast.error(t("toast.copyFailed"), { description: String(error) })
    return
  }
  toast.success(t("toast.errorCopied"))
}

export function toastError(title: string, options?: { description?: string; duration?: number }) {
  const { description, duration } = options ?? {}
  return toast.error(title, {
    description,
    duration,
    action: {
      label: createElement(CopyIcon, {
        className: "size-4",
        role: "img",
        "aria-label": t("toast.copyError"),
      }),
      onClick: (event) => {
        event.preventDefault()
        void copyError(title, description)
      },
    },
  })
}

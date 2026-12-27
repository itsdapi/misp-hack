import { useEffect, useRef, useState, type DragEvent } from "react"

import { CloseConfirmDialog } from "@/components/close-confirm-dialog"
import { HardwareDialog } from "@/components/hardware-dialog"
import { ModificationsSheet } from "@/components/modifications-sheet"
import { SnapshotDrawerHost } from "@/components/snapshot-drawer-host"
import { StatusBar } from "@/components/status-bar"
import { StudioWorkspace } from "@/components/studio-workspace"
import { Toolbar } from "@/components/toolbar"
import { TooltipProvider } from "@/components/ui/tooltip"
import { Toaster } from "@/components/ui/sonner"
import { UserGuideDialog } from "@/components/user-guide-dialog"
import { Welcome } from "@/components/welcome"
import {
  isNativeCloseAllowed,
  useProjectActions,
} from "@/hooks/use-project-actions"
import { useI18n } from "@/i18n"
import { getBackend } from "@/lib/backend"
import { isTauriRuntime } from "@/lib/backend/tauri"
import { registerJsonPicker } from "@/lib/json-picker"
import { selectIsDirty, useStudioStore } from "@/store/studio"

function hasDraggedFiles(event: DragEvent<HTMLElement>) {
  const types = event.dataTransfer?.types
  if (!types) return false
  for (let i = 0; i < types.length; i++) {
    if (types[i] === "Files") return true
  }
  return false
}

export default function App() {
  const { t } = useI18n()
  const hasDocument = useStudioStore((state) => state.document !== null)
  const autoUsbRefresh = useStudioStore((state) => state.autoUsbRefresh)
  const userGuideSeen = useStudioStore((state) => state.userGuideSeen)
  const actions = useProjectActions()
  const jsonInputRef = useRef<HTMLInputElement>(null)
  const [dragActive, setDragActive] = useState(false)
  const dragDepth = useRef(0)

  useEffect(() => registerJsonPicker(() => jsonInputRef.current?.click()), [])

  // Show the mandatory user guide the first time the editor workspace opens.
  useEffect(() => {
    if (!hasDocument || userGuideSeen) return
    useStudioStore.getState().openUserGuide()
  }, [hasDocument, userGuideSeen])

  useEffect(() => {
    if (!autoUsbRefresh || !isTauriRuntime()) return
    const refresh = () => void useStudioStore.getState().checkUsbDevice(true)
    refresh()
    const timer = window.setInterval(refresh, 5000)
    return () => window.clearInterval(timer)
  }, [autoUsbRefresh])

  // Browser dev preview has no filesystem worker: open straight into the stock demo.
  useEffect(() => {
    const store = useStudioStore.getState()
    if (!store.document && getBackend().runtime === "browser") {
      store.loadDemo()
    }
  }, [])

  // Keyboard shortcuts: Ctrl+S save, Ctrl+Shift+S save as, Ctrl+O open,
  // Ctrl+Z / Ctrl+Shift+Z / Ctrl+Y undo/redo. Text inputs keep native undo.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.altKey) return
      const key = event.key.toLowerCase()
      const target = event.target as HTMLElement | null
      const tag = target?.tagName
      const isTextEntry =
        tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(target?.isContentEditable)
      const state = useStudioStore.getState()
      if (state.unsavedIntent || state.ui.hardwareDialog || state.previewRunning || state.userGuideOpen) return

      if (key === "s") {
        event.preventDefault()
        if (event.repeat || !state.document) return
        if (event.shiftKey) void actions.saveProjectAs()
        else void actions.saveProject()
        return
      }
      if (key === "o") {
        event.preventDefault()
        if (event.repeat) return
        void actions.openJsonPicker()
        return
      }
      if (isTextEntry || !state.document) return
      if (key === "z") {
        event.preventDefault()
        if (event.shiftKey) state.redo()
        else state.undo()
      } else if (key === "y") {
        event.preventDefault()
        state.redo()
      }
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [actions])

  // Browser tab close / reload guard for unsaved edits.
  useEffect(() => {
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      if (!selectIsDirty(useStudioStore.getState())) return
      event.preventDefault()
      event.returnValue = ""
    }
    window.addEventListener("beforeunload", onBeforeUnload)
    return () => window.removeEventListener("beforeunload", onBeforeUnload)
  }, [])

  // Tauri: native window close guard + native file drag-drop paths.
  useEffect(() => {
    if (!isTauriRuntime()) return
    let disposed = false
    let unlistenClose: (() => void) | undefined
    let unlistenDrop: (() => void) | undefined
    void (async () => {
      try {
        const { getCurrentWindow } = await import("@tauri-apps/api/window")
        const unlisten = await getCurrentWindow().onCloseRequested((event) => {
          if (isNativeCloseAllowed()) return
          event.preventDefault()
          actions.requestCloseWindow()
        })
        if (disposed) unlisten()
        else unlistenClose = unlisten
      } catch {
        // Window close listener unavailable (permission/runtime); browser guard still applies.
      }
      try {
        const { getCurrentWebview } = await import("@tauri-apps/api/webview")
        const unlisten = await getCurrentWebview().onDragDropEvent((event) => {
          if (event.payload.type === "drop" && event.payload.paths.length > 0) {
            actions.handleDroppedPaths(event.payload.paths)
          }
        })
        if (disposed) unlisten()
        else unlistenDrop = unlisten
      } catch {
        // Native drag-drop listener unavailable; DOM drop remains active.
      }
    })()
    return () => {
      disposed = true
      unlistenClose?.()
      unlistenDrop?.()
    }
  }, [actions])

  const onDragEnter = (event: DragEvent<HTMLElement>) => {
    if (!hasDraggedFiles(event)) return
    event.preventDefault()
    dragDepth.current += 1
    setDragActive(true)
  }

  const onDragOver = (event: DragEvent<HTMLElement>) => {
    if (!hasDraggedFiles(event)) return
    event.preventDefault()
    event.dataTransfer.dropEffect = "copy"
  }

  const onDragLeave = (event: DragEvent<HTMLElement>) => {
    if (!hasDraggedFiles(event)) return
    dragDepth.current = Math.max(0, dragDepth.current - 1)
    if (dragDepth.current === 0) setDragActive(false)
  }

  const onDrop = (event: DragEvent<HTMLElement>) => {
    if (!hasDraggedFiles(event)) return
    event.preventDefault()
    dragDepth.current = 0
    setDragActive(false)
    actions.openDroppedFiles(Array.from(event.dataTransfer.files))
  }

  return (
    <TooltipProvider>
      <div
        className="flex h-screen min-h-0 flex-col overflow-hidden bg-background text-foreground"
        onDragEnter={onDragEnter}
        onDragOver={onDragOver}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
      >
        <Toolbar />
        <main className="flex min-h-0 flex-1 flex-col overflow-hidden">
          {hasDocument ? <StudioWorkspace /> : <Welcome />}
        </main>
        <StatusBar />

        <input
          ref={jsonInputRef}
          type="file"
          accept=".json,application/json"
          className="hidden"
          tabIndex={-1}
          aria-hidden="true"
          onChange={async (event) => {
            const file = event.target.files?.[0]
            event.target.value = ""
            if (file) await actions.openJsonFile(file)
          }}
        />

        {dragActive ? (
          <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-background/75 p-8 backdrop-blur-sm">
            <div className="flex flex-col items-center gap-1.5 rounded-xl border-2 border-dashed border-primary/60 bg-card/90 px-8 py-6 text-center shadow-2xl">
              <span className="text-sm font-semibold tracking-tight text-foreground">{t("app.dropTitle")}</span>
              <span className="text-xs text-muted-foreground">
                {t("app.dropDescription")}
              </span>
            </div>
          </div>
        ) : null}

        <ModificationsSheet />
        <SnapshotDrawerHost />
        <HardwareDialog />
        <CloseConfirmDialog />
        <UserGuideDialog />
        <Toaster />
      </div>
    </TooltipProvider>
  )
}

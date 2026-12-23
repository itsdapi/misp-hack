import { useState, type ReactNode } from "react"
import { EyeIcon, PencilIcon } from "lucide-react"

import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { useI18n } from "@/i18n"
import { formatSnapshotTime } from "@/lib/snapshots"
import { selectIsDirty, useStudioStore } from "@/store/studio"

/**
 * Wraps the editor body when a historical snapshot is opened read-only.
 * - Workspace `document` is never modified while viewing history.
 * - Clicking the banner button (or directly trying to drag/toggle a parameter)
 *   opens a simple 2-button overwrite confirmation when workspace has unsaved
 *   changes — never a "save JSON file" prompt.
 */
export function HistoryViewGuard({ children }: { children: ReactNode }) {
  const { t } = useI18n()
  const viewing = useStudioStore((s) => s.viewingSnapshot)
  const workspaceDirty = useStudioStore(selectIsDirty)
  const clearViewingSnapshot = useStudioStore((s) => s.clearViewingSnapshot)
  const replaceWorkspaceWithLoaded = useStudioStore((s) => s.replaceWorkspaceWithLoaded)
  const setSnapshotDrawerOpen = useStudioStore((s) => s.setSnapshotDrawerOpen)
  const [confirmOpen, setConfirmOpen] = useState(false)

  const applyReplace = () => {
    if (!viewing) return
    replaceWorkspaceWithLoaded({
      document: viewing.document,
      baselineDocument: viewing.baselineDocument,
      sourcePath: viewing.sourcePath,
      baselinePath: viewing.baselinePath,
    })
    setConfirmOpen(false)
  }

  const requestEdit = () => {
    if (!viewing) return
    if (workspaceDirty) setConfirmOpen(true)
    else applyReplace()
  }

  if (!viewing) return <>{children}</>

  const name = viewing.meta.note.trim()
    ? viewing.meta.note.trim()
    : formatSnapshotTime(viewing.meta.createdAt) || viewing.meta.id

  const onCapturePointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    const target = event.target as HTMLElement | null
    if (!target) return
    const hit = target.closest(
      '[role="slider"], [data-band-index], input, [role="combobox"], button[aria-pressed]'
    )
    if (!hit || hit.closest("[data-band-selector]")) return
    // Intercept the edit gesture before it reaches read-only controls.
    event.preventDefault()
    event.stopPropagation()
    requestEdit()
  }

  return (
    <>
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-primary/25 bg-primary/10 px-3 py-1.5 text-[11px]">
        <span className="flex min-w-0 items-center gap-1.5 text-foreground">
          <EyeIcon className="size-3.5 shrink-0 text-primary" />
          <span className="truncate">{t("history.bannerText", { name })}</span>
        </span>
        <div className="flex shrink-0 items-center gap-1.5">
          <Button type="button" variant="ghost" size="xs" onClick={clearViewingSnapshot}>
            {t("history.backToWorkspace")}
          </Button>
          <Button type="button" variant="outline" size="xs" onClick={() => setSnapshotDrawerOpen(true)}>
            {t("history.openList")}
          </Button>
          <Button type="button" size="xs" onClick={requestEdit}>
            <PencilIcon data-icon="inline-start" />
            {t("history.editThisVersion")}
          </Button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1 flex-col" onPointerDownCapture={onCapturePointerDown}>
        {children}
      </div>

      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("history.overwriteTitle")}</AlertDialogTitle>
            <AlertDialogDescription>{t("history.overwriteDesc")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel asChild>
              <Button type="button" variant="outline" size="sm">
                {t("history.cancel")}
              </Button>
            </AlertDialogCancel>
            <Button type="button" size="sm" onClick={applyReplace}>
              {t("history.overwriteConfirm")}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}

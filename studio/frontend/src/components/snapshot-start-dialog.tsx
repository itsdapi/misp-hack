import { useEffect, useState } from "react"
import { ArchiveIcon, ArrowRightIcon, BookmarkIcon, Trash2Icon, ZapIcon } from "lucide-react"

import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button, LoadingIcon } from "@/components/ui/button"
import { TooltipHint } from "@/components/ui/tooltip"
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuTrigger,
} from "@/components/ui/context-menu"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useSnapshotActions } from "@/hooks/use-snapshot-actions"
import { useI18n } from "@/i18n"
import { getBackend } from "@/lib/backend"
import {
  buildSnapshotRows,
  formatSnapshotTime,
  snapshotKindBadge,
  snapshotPrimaryLabel,
  snapshotSecondaryLabel,
  type SnapshotSummary,
} from "@/lib/snapshots"
import { useStudioStore } from "@/store/studio"

export interface SnapshotStartDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function SnapshotStartDialog({ open, onOpenChange }: SnapshotStartDialogProps) {
  const { t } = useI18n()
  const snapshots = useStudioStore((state) => state.snapshots)
  const actions = useSnapshotActions()
  const [loading, setLoading] = useState(false)
  const [startingId, setStartingId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<SnapshotSummary | null>(null)
  const [clearOpen, setClearOpen] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [clearing, setClearing] = useState(false)
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc")

  useEffect(() => {
    if (!open) {
      setStartingId(null)
      setDeleteTarget(null)
      setClearOpen(false)
      return
    }
    if (getBackend().runtime !== "tauri") return
    let cancelled = false
    setLoading(true)
    void actions
      .refreshSnapshots()
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [open, actions])

  const rows = buildSnapshotRows(snapshots).filter((row) => !row.isWorkspace)
  if (sortOrder === "desc") rows.reverse()
  const busy = startingId !== null || deletingId !== null || clearing

  const start = async (snapshotId: string) => {
    setStartingId(snapshotId)
    try {
      const ok = await actions.replaceWorkspaceFromSnapshot(snapshotId)
      if (ok) onOpenChange(false)
    } finally {
      setStartingId(null)
    }
  }

  const deleteSnapshot = async (snapshotId: string) => {
    setDeletingId(snapshotId)
    try {
      const ok = await actions.deleteSnapshot(snapshotId)
      if (ok) setDeleteTarget(null)
    } finally {
      setDeletingId(null)
    }
  }

  const clearSnapshots = async () => {
    setClearing(true)
    try {
      const ok = await actions.clearSnapshots()
      if (ok) setClearOpen(false)
    } finally {
      setClearing(false)
    }
  }

  const snapshotTitle = (snapshot: SnapshotSummary) =>
    formatSnapshotTime(snapshot.createdAt) || "—"

  const deleteTargetName = deleteTarget
    ? deleteTarget.note.trim() || snapshotTitle(deleteTarget)
    : ""

  const badgeLabels = {
    workspaceLabel: t("snap.workspaceLabel"),
    extractBadge: t("snap.extractBadge"),
    flashBadge: t("snap.flashBadge"),
    manualBadge: t("snap.manualBadge"),
  }

  return (
    <>
    <Dialog open={open} onOpenChange={(next) => { if (!busy) onOpenChange(next) }}>
      <DialogContent className="gap-0 overflow-hidden p-0 sm:max-w-xl" showCloseButton>
        <DialogHeader className="gap-1.5 border-b border-border px-5 py-4 pr-12">
          <DialogTitle>{t("snapshotStart.title")}</DialogTitle>
          <DialogDescription>{t("snapshotStart.description")}</DialogDescription>
        </DialogHeader>

        <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-2.5">
          <span className="text-[11px] text-muted-foreground">{t("snapshotStart.sortLabel")}</span>
          <div className="flex items-center gap-2">
            <Select
              value={sortOrder}
              onValueChange={(value) => setSortOrder(value as "asc" | "desc")}
            >
              <SelectTrigger size="sm" className="w-[128px]" aria-label={t("snapshotStart.sortLabel")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="asc">{t("snapshotStart.sortAsc")}</SelectItem>
                <SelectItem value="desc">{t("snapshotStart.sortDesc")}</SelectItem>
              </SelectContent>
            </Select>
            <TooltipHint content={t("snap.clearAll")}>
              <Button
                type="button"
                variant="outline"
                size="icon-sm"
                className="text-destructive hover:text-destructive"
                disabled={busy || loading || rows.length === 0}
                loading={clearing}
                aria-label={t("snap.clearAll")}
                onClick={() => setClearOpen(true)}
              >
                {!clearing && <Trash2Icon />}
              </Button>
            </TooltipHint>
          </div>
        </div>

        <div className="studio-scroll flex max-h-[min(55vh,460px)] flex-col gap-2 overflow-y-auto p-4">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-8 text-xs text-muted-foreground">
              <LoadingIcon className="size-4" />
              {t("ui.loading")}
            </div>
          ) : rows.length === 0 ? (
            <p className="rounded-md border border-dashed border-border/80 px-3 py-4 text-xs text-muted-foreground">
              {t("snap.emptyHint")}
            </p>
          ) : (
            rows.map((row) => {
              const snapshot = snapshots.find((item) => item.id === row.id)
              if (!snapshot) return null
              const starting = startingId === snapshot.id
              const deleting = deletingId === snapshot.id
              const title = snapshotPrimaryLabel(row.kind, snapshot.createdAt, snapshot.note, badgeLabels)
              const subtitle = snapshotSecondaryLabel(row.kind, snapshot.createdAt, snapshot.note)
              const rowButton = (
                <button
                  type="button"
                  disabled={busy || !row.valid}
                  aria-busy={starting || deleting}
                  onClick={() => void start(snapshot.id)}
                  className="flex w-full items-center gap-3 border border-border bg-background/35 px-3 py-2.5 text-left transition-colors outline-none hover:border-primary/50 hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring/60 disabled:cursor-not-allowed disabled:opacity-55"
                >
                  <span className="flex size-8 shrink-0 items-center justify-center border border-border bg-secondary text-muted-foreground">
                    {starting || deleting ? (
                      <LoadingIcon className="size-4" />
                    ) : row.kind === "extract" ? (
                      <ArchiveIcon className="size-4" />
                    ) : row.kind === "manual" ? (
                      <BookmarkIcon className="size-4" />
                    ) : (
                      <ZapIcon className="size-4" />
                    )}
                  </span>
                  <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span className="flex min-w-0 items-center gap-1.5">
                      <span className="truncate text-xs font-medium text-foreground">{title}</span>
                      <Badge variant="outline" className="shrink-0 text-[9px]">
                        {snapshotKindBadge(row.kind, badgeLabels)}
                      </Badge>
                      {!row.valid ? (
                        <Badge variant="destructive" className="text-[9px]">
                          {t("snap.invalidBadge")}
                        </Badge>
                      ) : null}
                    </span>
                    {subtitle ? (
                      <span className="truncate text-[10.5px] text-muted-foreground">{subtitle}</span>
                    ) : null}
                  </span>
                  <span className="flex shrink-0 items-center gap-1 text-[10.5px] font-medium text-primary">
                    {!starting && !deleting && <ArrowRightIcon className="size-3" />}
                  </span>
                </button>
              )
              return (
                <ContextMenu key={row.id}>
                  <ContextMenuTrigger asChild>{rowButton}</ContextMenuTrigger>
                  <ContextMenuContent>
                    <ContextMenuItem
                      variant="destructive"
                      disabled={busy || !row.canDelete}
                      onSelect={() => {
                        if (row.canDelete) setDeleteTarget(snapshot)
                      }}
                    >
                      <Trash2Icon />
                      {t("snap.deleteSnapshot")}
                    </ContextMenuItem>
                  </ContextMenuContent>
                </ContextMenu>
              )
            })
          )}
        </div>
      </DialogContent>
    </Dialog>

    <AlertDialog
      open={deleteTarget !== null}
      onOpenChange={(next) => {
        if (!next && deletingId === null) setDeleteTarget(null)
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t("snap.deleteConfirmTitle")}</AlertDialogTitle>
          <AlertDialogDescription>
            {t("snap.deleteConfirmDesc", { name: deleteTargetName })}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel asChild>
            <Button type="button" variant="outline" size="sm" disabled={deletingId !== null}>
              {t("snap.cancel")}
            </Button>
          </AlertDialogCancel>
          <Button
            type="button"
            variant="destructive"
            size="sm"
            loading={deletingId !== null}
            onClick={() => {
              if (deleteTarget) void deleteSnapshot(deleteTarget.id)
            }}
          >
            {t("snap.confirmDelete")}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>

    <AlertDialog
      open={clearOpen}
      onOpenChange={(next) => {
        if (!next && !clearing) setClearOpen(false)
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t("snap.clearConfirmTitle")}</AlertDialogTitle>
          <AlertDialogDescription>
            {t("snap.clearConfirmDesc", { count: rows.length })}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel asChild>
            <Button type="button" variant="outline" size="sm" disabled={clearing}>
              {t("snap.cancel")}
            </Button>
          </AlertDialogCancel>
          <Button
            type="button"
            variant="destructive"
            size="sm"
            loading={clearing}
            onClick={() => void clearSnapshots()}
          >
            {t("snap.clearConfirm")}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
    </>
  )
}

import { useEffect, useMemo, useState } from "react"
import {
  ArchiveIcon,
  BookmarkIcon,
  ChevronLeftIcon,
  CircleDotIcon,
  PlusIcon,
  Trash2Icon,
  XIcon,
  ZapIcon,
} from "lucide-react"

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
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuTrigger,
} from "@/components/ui/context-menu"
import { Input } from "@/components/ui/input"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { TooltipHint } from "@/components/ui/tooltip"
import {
  buildSnapshotRows,
  formatSnapshotTime,
  MAX_SNAPSHOT_NAME_LENGTH,
  needsOverwriteConfirm,
  snapshotDetailTitle,
  snapshotKindBadge,
  snapshotPrimaryLabel,
  snapshotSecondaryLabel,
  WORKSPACE_ROW_ID,
  type SnapshotLabels,
  type SnapshotRow,
  type SnapshotSummary,
} from "@/lib/snapshots"
import { cn } from "@/lib/utils"

export interface SnapshotDrawerProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  snapshots: SnapshotSummary[]
  /** Row id currently selected for viewing in the drawer; WORKSPACE_ROW_ID means the current workspace */
  selectedRowId: string
  loadingList: boolean
  pendingAction: true | string | undefined
  onSelectRow: (rowId: string) => void
  /** Whether the current workspace has unsaved changes not captured in a snapshot */
  workspaceDirty: boolean
  /** Number of changes in the current workspace relative to its baseline (for display) */
  workspaceChangeCount: number
  /** Optional note/hash detail map for viewing historical snapshots (id -> SnapshotSummary; look up from snapshots directly) */
  onReplaceWorkspaceWith: (snapshotId: string) => Promise<boolean>
  /** Pure local software snapshot save; never triggers hardware actions. */
  canCreateSnapshot: boolean
  onCreateSnapshot: (name: string) => Promise<boolean>
  onUpdateNote: (snapshotId: string, note: string) => void
  onDeleteSnapshot: (snapshotId: string) => Promise<boolean>
  onClearSnapshots: () => Promise<boolean>
  labels: SnapshotLabels
}

export function SnapshotDrawer({
  open,
  onOpenChange,
  snapshots,
  selectedRowId,
  loadingList,
  pendingAction,
  onSelectRow,
  workspaceDirty,
  workspaceChangeCount,
  onReplaceWorkspaceWith,
  canCreateSnapshot,
  onCreateSnapshot,
  onUpdateNote,
  onDeleteSnapshot,
  onClearSnapshots,
  labels,
}: SnapshotDrawerProps) {
  const rows = useMemo(() => buildSnapshotRows(snapshots), [snapshots])
  const workspaceRow = rows[rows.length - 1]
  const historyRows = rows.slice(0, -1)
  const selectedRow = rows.find((row) => row.id === selectedRowId) ?? workspaceRow
  const selectedSnapshot = selectedRow.isWorkspace
    ? undefined
    : snapshots.find((snapshot) => snapshot.id === selectedRow.id)

  const [overwriteOpen, setOverwriteOpen] = useState(false)
  const [deleteId, setDeleteId] = useState<string | null>(null)
  const [clearOpen, setClearOpen] = useState(false)
  const [noteDraft, setNoteDraft] = useState("")
  const [creating, setCreating] = useState(false)
  const [nameDraft, setNameDraft] = useState("")
  const busy = Boolean(pendingAction)

  useEffect(() => {
    setNoteDraft(selectedSnapshot?.note ?? "")
  }, [selectedRow.id, selectedSnapshot?.note])

  useEffect(() => {
    if (!open) {
      setCreating(false)
      setNameDraft("")
    }
  }, [open])

  const closeCreate = () => {
    setCreating(false)
    setNameDraft("")
  }

  const submitCreate = async () => {
    if (busy) return
    if (await onCreateSnapshot(nameDraft)) closeCreate()
  }

  const deleteTarget =
    deleteId === null ? undefined : snapshots.find((snapshot) => snapshot.id === deleteId)

  const renderRow = (row: SnapshotRow) => {
    const snapshot = row.isWorkspace
      ? undefined
      : snapshots.find((item) => item.id === row.id)
    const selected = row.id === selectedRow.id
    const loading = pendingAction === `view:${row.id}`
    const primaryLabel = snapshotPrimaryLabel(row.kind, snapshot?.createdAt, snapshot?.note, labels)
    const secondaryLabel = snapshotSecondaryLabel(row.kind, snapshot?.createdAt, snapshot?.note)

    const rowButton = (
      <button
        type="button"
        disabled={busy || (!row.isWorkspace && !row.valid)}
        aria-busy={loading}
        aria-pressed={selected}
        onClick={() => onSelectRow(row.id)}
        className={cn(
          "flex w-full flex-col gap-1 rounded-lg border px-3 py-2 text-left transition-colors",
          "disabled:cursor-not-allowed disabled:opacity-55",
          row.isWorkspace ? "border-primary/30 bg-primary/5" : "border-border bg-background/35",
          selected
            ? "border-primary/70 bg-accent/70"
            : "hover:border-muted-foreground/40 hover:bg-accent/40"
        )}
      >
        <span className="flex min-w-0 items-center gap-1.5">
          {loading ? (
            <LoadingIcon className="size-3.5 text-primary" />
          ) : row.isWorkspace ? (
            <CircleDotIcon className="size-3.5 shrink-0 text-primary" />
          ) : row.kind === "extract" ? (
            <ArchiveIcon className="size-3.5 shrink-0 text-muted-foreground" />
          ) : row.kind === "manual" ? (
            <BookmarkIcon className="size-3.5 shrink-0 text-muted-foreground" />
          ) : (
            <ZapIcon className="size-3.5 shrink-0 text-muted-foreground" />
          )}
          <span className="truncate text-xs font-medium text-foreground">
            {primaryLabel}
          </span>
          {!row.isWorkspace && (
            <Badge variant="outline" className="shrink-0 text-[9px]">
              {snapshotKindBadge(row.kind, labels)}
            </Badge>
          )}
          {!row.valid ? (
            <Badge variant="destructive" className="text-[9px]">
              {labels.invalidBadge}
            </Badge>
          ) : null}
          {selected ? (
            <Badge variant="amber" className="ml-auto text-[9px]">
              {labels.currentViewingBadge}
            </Badge>
          ) : null}
        </span>
        {secondaryLabel ? (
          <span className="truncate text-[10.5px] text-muted-foreground">{secondaryLabel}</span>
        ) : null}
      </button>
    )

    if (row.isWorkspace) return rowButton

    return (
      <ContextMenu key={row.id}>
        <ContextMenuTrigger asChild>{rowButton}</ContextMenuTrigger>
        <ContextMenuContent>
          <ContextMenuItem
            variant="destructive"
            disabled={busy || !row.canDelete}
            onSelect={() => {
              if (row.canDelete) setDeleteId(row.id)
            }}
          >
            <Trash2Icon />
            {labels.deleteSnapshot}
          </ContextMenuItem>
        </ContextMenuContent>
      </ContextMenu>
    )
  }

  return (
    <Sheet open={open} onOpenChange={(next) => { if (!busy) onOpenChange(next) }}>
      <SheetContent side="right" className="w-full gap-0 p-0 sm:max-w-[420px]">
        <SheetHeader>
          <SheetTitle>{labels.drawerTitle}</SheetTitle>
          <SheetDescription>{labels.drawerDescription}</SheetDescription>
        </SheetHeader>

        <div className="studio-scroll flex min-h-0 flex-1 flex-col overflow-y-auto">
          <section className="flex flex-col gap-2 p-4" aria-busy={loadingList}>
            {creating ? (
              <form
                className="flex items-center gap-1.5"
                onSubmit={(event) => {
                  event.preventDefault()
                  void submitCreate()
                }}
              >
                <Input
                  value={nameDraft}
                  onChange={(event) => setNameDraft(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Escape") {
                      event.preventDefault()
                      if (!busy) closeCreate()
                    }
                  }}
                  placeholder={labels.createNamePlaceholder}
                  aria-label={labels.snapshotNameLabel}
                  maxLength={MAX_SNAPSHOT_NAME_LENGTH}
                  disabled={pendingAction === "create"}
                  className="h-7 min-w-0 flex-1 text-xs"
                  autoFocus
                />
                <Button
                  type="submit"
                  size="sm"
                  className="shrink-0"
                  disabled={busy}
                  loading={pendingAction === "create"}
                >
                  {labels.saveSnapshot}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  className="shrink-0"
                  disabled={busy}
                  aria-label={labels.cancel}
                  title={labels.cancel}
                  onClick={closeCreate}
                >
                  <XIcon />
                </Button>
              </form>
            ) : (
              <TooltipHint
                content={!canCreateSnapshot ? labels.browserOnly : null}
                wrapperClassName="block w-full"
              >
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="w-full"
                  disabled={!canCreateSnapshot || busy || loadingList}
                  onClick={() => {
                    setNameDraft("")
                    setCreating(true)
                  }}
                >
                  <PlusIcon data-icon="inline-start" />
                  {labels.createSnapshot}
                </Button>
              </TooltipHint>
            )}
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 text-[10.5px] font-medium tracking-wide text-muted-foreground uppercase">
                {loadingList && <LoadingIcon className="size-3.5" />}
                {labels.selectHint}
              </span>
              <Button
                type="button"
                variant="outline"
                size="xs"
                className="shrink-0 text-destructive hover:text-destructive"
                disabled={busy || loadingList || historyRows.length === 0}
                loading={pendingAction === "clear"}
                onClick={() => setClearOpen(true)}
              >
                {pendingAction !== "clear" && <Trash2Icon data-icon="inline-start" />}
                {labels.clearSnapshots}
              </Button>
            </div>
            {historyRows.length === 0 && !loadingList ? (
              <p className="rounded-md border border-dashed border-border/80 px-3 py-2 text-[11px] text-muted-foreground">
                {labels.emptyHint}
              </p>
            ) : (
              <div className="flex flex-col gap-1.5">{historyRows.map(renderRow)}</div>
            )}
            <div className="mt-1 flex flex-col gap-1.5 border-t border-border pt-2">
              {renderRow(workspaceRow)}
            </div>
          </section>

          <section className="flex flex-col gap-3 border-t border-border p-4">
            {selectedRow.isWorkspace ? (
              <div className="flex flex-col gap-3">
                <div className="flex items-center gap-1.5">
                  <CircleDotIcon className="size-3.5 text-primary" />
                  <span className="text-xs font-semibold text-foreground">
                    {labels.workspaceLabel}
                  </span>
                </div>
                <p className="text-[11px] leading-relaxed text-muted-foreground">
                  {workspaceDirty
                    ? `${labels.workspaceChanges(workspaceChangeCount)} ${labels.workspaceDirtySuffix}`
                    : labels.workspaceClean}
                </p>
              </div>
            ) : selectedSnapshot ? (
              <div className="flex flex-col gap-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <span className="truncate text-xs font-semibold text-foreground">
                      {snapshotDetailTitle(
                        selectedRow.kind,
                        selectedSnapshot.createdAt,
                        selectedSnapshot.note,
                        labels
                      )}
                    </span>
                    <Badge variant="amber" className="text-[9px]">
                      {labels.currentViewingBadge}
                    </Badge>
                  </div>
                  <Button
                    type="button"
                    variant="ghost"
                    size="xs"
                    disabled={busy}
                    onClick={() => onSelectRow(WORKSPACE_ROW_ID)}
                  >
                    <ChevronLeftIcon data-icon="inline-start" />
                    {labels.backToWorkspace}
                  </Button>
                </div>

                <dl className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-3 gap-y-1 text-[11px]">
                  <dt className="text-muted-foreground">{labels.createdAtLabel}</dt>
                  <dd className="truncate text-right text-foreground tabular-nums">
                    {formatSnapshotTime(selectedSnapshot.createdAt) || "—"}
                  </dd>
                </dl>

                <label className="flex flex-col gap-1">
                  <span className="text-[11px] text-muted-foreground">
                    {selectedRow.kind === "manual" ? labels.snapshotNameLabel : labels.noteLabel}
                  </span>
                  <Input
                    value={noteDraft}
                    maxLength={MAX_SNAPSHOT_NAME_LENGTH}
                    placeholder={
                      selectedRow.kind === "manual" ? labels.createNamePlaceholder : labels.notePlaceholder
                    }
                    onChange={(event) => setNoteDraft(event.target.value)}
                    onBlur={() => {
                      if (noteDraft !== selectedSnapshot.note) {
                        onUpdateNote(selectedSnapshot.id, noteDraft)
                      }
                    }}
                    onKeyDown={(event) => {
                      if (event.key !== "Enter") return
                      event.preventDefault()
                      if (noteDraft !== selectedSnapshot.note) {
                        onUpdateNote(selectedSnapshot.id, noteDraft)
                      }
                    }}
                  />
                </label>

                <div className="flex flex-col gap-1.5">
                  <Button
                    type="button"
                    size="sm"
                    disabled={busy || !selectedRow.canEdit}
                    loading={pendingAction === "replace" && !overwriteOpen}
                    onClick={() => {
                      if (needsOverwriteConfirm(workspaceDirty)) {
                        setOverwriteOpen(true)
                      } else {
                        void onReplaceWorkspaceWith(selectedSnapshot.id)
                      }
                    }}
                  >
                    {labels.editThisVersion}
                  </Button>
                  {selectedRow.canDelete ? (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="text-destructive hover:text-destructive"
                      disabled={busy}
                      onClick={() => setDeleteId(selectedSnapshot.id)}
                    >
                      <Trash2Icon data-icon="inline-start" />
                      {labels.deleteSnapshot}
                    </Button>
                  ) : null}
                </div>
              </div>
            ) : null}
          </section>
        </div>

        <AlertDialog open={overwriteOpen} onOpenChange={(next) => { if (!busy) setOverwriteOpen(next) }}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{labels.overwriteTitle}</AlertDialogTitle>
              <AlertDialogDescription>{labels.overwriteDesc}</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel asChild>
                <Button type="button" variant="outline" size="sm" disabled={busy}>
                  {labels.cancel}
                </Button>
              </AlertDialogCancel>
              <Button
                type="button"
                size="sm"
                loading={pendingAction === "replace"}
                onClick={async () => {
                  if (selectedSnapshot && await onReplaceWorkspaceWith(selectedSnapshot.id)) setOverwriteOpen(false)
                }}
              >
                {labels.overwriteConfirm}
              </Button>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>

        <AlertDialog
          open={clearOpen}
          onOpenChange={(next) => {
            if (!next && !busy) setClearOpen(false)
          }}
        >
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{labels.clearConfirmTitle}</AlertDialogTitle>
              <AlertDialogDescription>
                {labels.clearConfirmDesc(historyRows.length)}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel asChild>
                <Button type="button" variant="outline" size="sm" disabled={busy}>
                  {labels.cancel}
                </Button>
              </AlertDialogCancel>
              <Button
                type="button"
                variant="destructive"
                size="sm"
                loading={pendingAction === "clear"}
                onClick={async () => {
                  if (await onClearSnapshots()) setClearOpen(false)
                }}
              >
                {labels.clearConfirm}
              </Button>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>

        <AlertDialog
          open={deleteId !== null}
          onOpenChange={(next) => {
            if (!next && !busy) setDeleteId(null)
          }}
        >
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{labels.deleteConfirmTitle}</AlertDialogTitle>
              <AlertDialogDescription>
                {labels.deleteConfirmDesc(
                  deleteTarget
                    ? snapshotDetailTitle(
                        deleteTarget.kind,
                        deleteTarget.createdAt,
                        deleteTarget.note,
                        labels
                      )
                    : (deleteId ?? "")
                )}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel asChild>
                <Button type="button" variant="outline" size="sm" disabled={busy}>
                  {labels.cancel}
                </Button>
              </AlertDialogCancel>
              <Button
                type="button"
                variant="destructive"
                size="sm"
                loading={pendingAction === "delete"}
                onClick={async () => {
                  if (deleteId !== null && await onDeleteSnapshot(deleteId)) setDeleteId(null)
                }}
              >
                {labels.confirmDelete}
              </Button>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </SheetContent>
    </Sheet>
  )
}

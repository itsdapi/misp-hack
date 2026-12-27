import { useEffect, useMemo, useState } from "react"
import {
  ArchiveIcon,
  ChevronLeftIcon,
  CircleDotIcon,
  SaveIcon,
  Trash2Icon,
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
import { Input } from "@/components/ui/input"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import {
  buildSnapshotRows,
  formatSnapshotTime,
  needsOverwriteConfirm,
  shortSha,
  snapshotDisplayName,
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
  onSaveWorkspaceAsSnapshot: () => void
  onReplaceWorkspaceWith: (snapshotId: string) => Promise<boolean>
  onUpdateNote: (snapshotId: string, note: string) => void
  onDeleteSnapshot: (snapshotId: string) => Promise<boolean>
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
  onSaveWorkspaceAsSnapshot,
  onReplaceWorkspaceWith,
  onUpdateNote,
  onDeleteSnapshot,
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
  const [noteDraft, setNoteDraft] = useState("")
  const busy = Boolean(pendingAction)

  useEffect(() => {
    setNoteDraft(selectedSnapshot?.note ?? "")
  }, [selectedRow.id, selectedSnapshot?.note])

  const deleteTarget =
    deleteId === null ? undefined : snapshots.find((snapshot) => snapshot.id === deleteId)

  const renderRow = (row: SnapshotRow) => {
    const snapshot = row.isWorkspace
      ? undefined
      : snapshots.find((item) => item.id === row.id)
    const selected = row.id === selectedRow.id
    const loading = pendingAction === `view:${row.id}`
    const time = snapshot ? formatSnapshotTime(snapshot.createdAt) : ""

    return (
      <button
        key={row.id}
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
          ) : row.kind === "initial" ? (
            <ArchiveIcon className="size-3.5 shrink-0 text-muted-foreground" />
          ) : (
            <ZapIcon className="size-3.5 shrink-0 text-muted-foreground" />
          )}
          <span className="truncate text-xs font-medium text-foreground">
            {row.isWorkspace
              ? labels.workspaceLabel
              : row.kind === "initial"
                ? labels.initialBadge
                : time || labels.flashBadge}
          </span>
          {row.kind === "flash" ? (
            <Badge variant="outline" className="text-[9px]">
              {labels.flashBadge}
            </Badge>
          ) : null}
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
        {snapshot?.note ? (
          <span className="truncate text-[10.5px] text-muted-foreground">{snapshot.note}</span>
        ) : null}
      </button>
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
            <span className="flex items-center gap-1.5 text-[10.5px] font-medium tracking-wide text-muted-foreground uppercase">
              {loadingList && <LoadingIcon className="size-3.5" />}
              {labels.selectHint}
            </span>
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
                <div className="flex flex-col gap-1.5">
                  <Button type="button" size="sm" disabled={busy} loading={pendingAction === "save"} onClick={onSaveWorkspaceAsSnapshot}>
                    {pendingAction !== "save" && <SaveIcon data-icon="inline-start" />}
                    {labels.saveWorkspaceAsSnapshot}
                  </Button>
                  <p className="text-[10.5px] leading-relaxed text-muted-foreground">
                    {labels.saveWorkspaceHint}
                  </p>
                </div>
              </div>
            ) : selectedSnapshot ? (
              <div className="flex flex-col gap-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <span className="truncate text-xs font-semibold text-foreground">
                      {snapshotDisplayName(
                        selectedRow.kind,
                        selectedSnapshot.createdAt,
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
                  <dt className="text-muted-foreground">{labels.targetShaLabel}</dt>
                  <dd
                    className="truncate text-right font-mono text-foreground"
                    title={selectedSnapshot.targetSha256}
                  >
                    {shortSha(selectedSnapshot.targetSha256)}
                  </dd>
                  <dt className="text-muted-foreground">{labels.baselineShaLabel}</dt>
                  <dd
                    className="truncate text-right font-mono text-foreground"
                    title={selectedSnapshot.baselineSha256}
                  >
                    {shortSha(selectedSnapshot.baselineSha256)}
                  </dd>
                </dl>

                <label className="flex flex-col gap-1">
                  <span className="text-[11px] text-muted-foreground">{labels.noteLabel}</span>
                  <Input
                    value={noteDraft}
                    placeholder={labels.notePlaceholder}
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
                  {selectedRow.kind === "flash" ? (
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
                    ? snapshotDisplayName("flash", deleteTarget.createdAt, labels)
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

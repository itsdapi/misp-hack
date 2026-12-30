import { useEffect, useState, useSyncExternalStore, type ComponentType } from "react"
import {
  ArchiveIcon,
  ArrowRightIcon,
  BookmarkIcon,
  FileJsonIcon,
  FileUpIcon,
  HistoryIcon,
  SparklesIcon,
  UsbIcon,
  XIcon,
  ZapIcon,
} from "lucide-react"
import { toast } from "sonner"

import { SnapshotStartDialog } from "@/components/snapshot-start-dialog"
import { LoadingIcon } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { useProjectActions } from "@/hooks/use-project-actions"
import { useSnapshotActions } from "@/hooks/use-snapshot-actions"
import { useStudioTasks } from "@/hooks/use-studio-tasks"
import { useI18n, type MessageKey } from "@/i18n"
import { getBackend } from "@/lib/backend"
import {
  baseNameOfPath,
  directoryOfPath,
  getRecentItemsSnapshot,
  recentHistoryStore,
  recentItemKey,
  subscribeRecentItems,
  type RecentItem,
} from "@/lib/recent-history"
import {
  formatSnapshotTime,
  snapshotKindBadge,
  snapshotPrimaryLabel,
  type SnapshotKind,
  type SnapshotSummary,
} from "@/lib/snapshots"
import { cn } from "@/lib/utils"
import { useStudioStore } from "@/store/studio"

/** Number of recent rows shown on Home; older entries remain in local storage. */
const RECENT_DISPLAY_LIMIT = 6

async function syncSnapshotLibraryForHome() {
  const backend = getBackend()
  if (backend.runtime !== "tauri") return
  try {
    const response = await backend.request<SnapshotSummary[]>("list_snapshots", {})
    if (!response.ok || !Array.isArray(response.data)) return
    useStudioStore.getState().setSnapshots(response.data)
    // Only prune after a confirmed list response, so a worker error never wipes history.
    recentHistoryStore.reconcileSnapshots(response.data)
  } catch {
    // Keep cached history metadata available when the local worker is unreachable.
  }
}

interface EntryRowProps {
  icon: ComponentType<{ className?: string }>
  title: string
  description: string
  recommended?: boolean
  loading?: boolean
  disabled?: boolean
  onClick: () => void
}

function EntryRow({ icon: Icon, title, description, recommended, loading, disabled, onClick }: EntryRowProps) {
  return (
    <button
      type="button"
      disabled={disabled || loading}
      aria-busy={loading}
      onClick={onClick}
      className={cn(
        "group welcome-entry flex min-h-[50px] w-full items-center gap-3.5 border bg-[#111313] px-3.5 py-1.5 text-left transition-colors outline-none",
        "hover:bg-accent/35 focus-visible:ring-2 focus-visible:ring-ring/60 disabled:cursor-not-allowed disabled:opacity-55",
        recommended
          ? "border-primary/30 hover:border-primary/60"
          : "border-border/80 hover:border-primary/35"
      )}
    >
      <span
        className={cn(
          "flex size-7 shrink-0 items-center justify-center border transition-colors",
          recommended
            ? "border-primary/30 bg-primary/12 text-primary"
            : "border-border bg-secondary/70 text-foreground/85 group-hover:border-primary/30 group-hover:text-primary"
        )}
      >
        {loading ? <LoadingIcon className="size-4" /> : <Icon className="size-4" />}
      </span>

      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="truncate text-[13px] leading-4 font-medium tracking-tight text-foreground">{title}</span>
        <span className="welcome-entry-desc truncate text-[11px] leading-4 text-muted-foreground">
          {description}
        </span>
      </span>

      <span
        className={cn(
          "flex size-4 shrink-0 items-center justify-center",
          recommended ? "text-primary" : "text-muted-foreground group-hover:text-primary"
        )}
      >
        {!loading && <ArrowRightIcon className="size-3.5 transition-transform group-hover:translate-x-0.5" />}
      </span>
    </button>
  )
}

function SnapshotKindIcon({ kind, className }: { kind: SnapshotKind; className?: string }) {
  if (kind === "extract") return <ArchiveIcon className={className} />
  if (kind === "flash") return <ZapIcon className={className} />
  return <BookmarkIcon className={className} />
}

const ACTION_LABEL_KEYS: Record<RecentItem["lastAction"], MessageKey> = {
  open: "welcome.actionOpen",
  save: "welcome.actionSave",
  create: "welcome.actionCreate",
  rename: "welcome.actionRename",
  view: "welcome.actionView",
}

interface RecentRowProps {
  item: RecentItem
  busy: boolean
  disabled?: boolean
  onOpen: () => void
  onRemove: () => void
}

function RecentRow({ item, busy, disabled, onOpen, onRemove }: RecentRowProps) {
  const { t } = useI18n()
  const isJson = item.kind === "json"
  const badgeLabels = {
    workspaceLabel: "",
    extractBadge: t("snap.extractBadge"),
    flashBadge: t("snap.flashBadge"),
    manualBadge: t("snap.manualBadge"),
  }
  const title = isJson
    ? baseNameOfPath(item.path)
    : snapshotPrimaryLabel(item.snapshotKind, item.createdAt, item.note, badgeLabels)
  const subtitle = isJson
    ? directoryOfPath(item.path) || item.path
    : item.snapshotKind === "manual"
      ? [item.model, item.note.trim() ? formatSnapshotTime(item.createdAt) : ""].filter(Boolean).join(" · ")
      : [item.note.trim(), item.model].filter(Boolean).join(" · ") || formatSnapshotTime(item.createdAt)
  const invalid = !isJson && !item.valid

  return (
    <div className="group flex items-center transition-colors hover:bg-accent/30 focus-within:bg-accent/25">
      <button
        type="button"
        disabled={disabled || busy || invalid}
        aria-busy={busy}
        aria-label={t("welcome.openRecent", { name: title })}
        title={isJson ? item.path : subtitle}
        onClick={onOpen}
        className="flex min-h-[44px] min-w-0 flex-1 items-center gap-3 px-3 py-1.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring/60 disabled:cursor-not-allowed disabled:opacity-50"
      >
        <span
          className={cn(
            "flex size-6 shrink-0 items-center justify-center text-muted-foreground transition-colors group-hover:text-primary",
            !isJson && item.snapshotKind === "manual" && "text-primary/90"
          )}
        >
          {busy ? (
            <LoadingIcon className="size-4" />
          ) : isJson ? (
            <FileJsonIcon className="size-4" />
          ) : (
            <SnapshotKindIcon kind={item.snapshotKind} className="size-4" />
          )}
        </span>

        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="flex min-w-0 items-center gap-1.5">
            <span className="truncate text-xs leading-4 font-medium text-foreground transition-colors group-hover:text-primary">
              {title}
            </span>
            {isJson ? (
              <Badge variant="outline" className="px-1.5 font-mono text-[9px]">
                JSON
              </Badge>
            ) : null}
            {!isJson && (
              <>
                <Badge variant="outline" className="px-1.5 text-[9px]">
                  {snapshotKindBadge(item.snapshotKind, badgeLabels)}
                </Badge>
                {!item.valid && (
                  <Badge variant="destructive" className="text-[9px]">
                    {t("snap.invalidBadge")}
                  </Badge>
                )}
              </>
            )}
          </span>
          {subtitle ? (
            <span className={cn("truncate text-[10px] leading-[14px] text-muted-foreground", isJson && "font-mono")}>
              {subtitle}
            </span>
          ) : null}
        </span>

        <span className="flex shrink-0 flex-col items-end gap-0.5 pl-2">
          <span className="font-mono text-[10px] tabular-nums text-foreground/80">
            {formatSnapshotTime(item.lastOperatedAt)}
          </span>
          <span className="text-[10px] text-muted-foreground group-hover:text-primary">
            {t(ACTION_LABEL_KEYS[item.lastAction])}
          </span>
        </span>

        <ArrowRightIcon className="size-3.5 shrink-0 text-muted-foreground/60 transition-transform group-hover:translate-x-0.5 group-hover:text-primary" />
      </button>

      <button
        type="button"
        disabled={disabled || busy}
        onClick={onRemove}
        title={t("welcome.removeRecent", { name: title })}
        aria-label={t("welcome.removeRecent", { name: title })}
        className="mr-1.5 flex size-7 shrink-0 items-center justify-center bg-transparent text-muted-foreground/60 opacity-75 transition-opacity hover:text-foreground focus-visible:opacity-100 focus-visible:ring-2 focus-visible:ring-ring/60 group-hover:opacity-100 disabled:opacity-30"
      >
        <XIcon className="size-3.5" />
      </button>
    </div>
  )
}

export function Welcome() {
  const { t } = useI18n()
  const actions = useProjectActions()
  const snapshotActions = useSnapshotActions()
  const openHardwareDialog = useStudioStore((state) => state.openHardwareDialog)
  const importing = useStudioTasks((state) => Boolean(state.importFirmware))
  const opening = useStudioTasks((state) => Boolean(state.openProject))
  const recentItems = useSyncExternalStore(
    subscribeRecentItems,
    getRecentItemsSnapshot,
    getRecentItemsSnapshot
  )
  const visibleRecent = recentItems.slice(0, RECENT_DISPLAY_LIMIT)
  const [snapshotDialogOpen, setSnapshotDialogOpen] = useState(false)
  const [recentBusyKey, setRecentBusyKey] = useState<string | null>(null)

  useEffect(() => {
    void syncSnapshotLibraryForHome()
  }, [])

  const openSnapshotStart = () => {
    if (getBackend().runtime !== "tauri") {
      toast.info(t("snap.browserOnly"))
      return
    }
    setSnapshotDialogOpen(true)
  }

  const openRecentItem = async (item: RecentItem) => {
    const key = recentItemKey(item)
    if (recentBusyKey) return
    setRecentBusyKey(key)
    try {
      if (item.kind === "json") {
        await actions.openProjectPath(item.path)
      } else {
        const ok = await snapshotActions.replaceWorkspaceFromSnapshot(item.snapshotId)
        if (!ok) await syncSnapshotLibraryForHome()
      }
    } catch {
      if (item.kind === "snapshot") await syncSnapshotLibraryForHome()
    } finally {
      setRecentBusyKey(null)
    }
  }

  const recentDisabled = Boolean(recentBusyKey) || importing || opening
  const renderRecentRow = (item: RecentItem) => {
    const key = recentItemKey(item)
    return (
      <RecentRow
        key={key}
        item={item}
        busy={recentBusyKey === key}
        disabled={recentDisabled}
        onOpen={() => void openRecentItem(item)}
        onRemove={() => recentHistoryStore.remove(key)}
      />
    )
  }

  return (
    <div className="welcome-surface studio-scroll relative flex min-h-0 flex-1 flex-col overflow-y-auto">
      <div className="welcome-shell m-auto flex w-full max-w-4xl flex-col gap-4 px-6 py-4 lg:px-8">
        <header className="flex flex-col items-center gap-2 border-b border-border/90 pb-4 text-center">
          <h1 className="welcome-hero-title text-[32px] leading-none font-semibold tracking-tight text-muted-foreground lg:text-[36px]">
            MISP Studio<span className="text-primary">.</span>
          </h1>
          <p className="text-xs leading-5 text-muted-foreground sm:text-sm">{t("welcome.subtitle")}</p>
        </header>

        {/* Vertical slim entry bars */}
        <section aria-label={t("welcome.subtitle")} className="flex flex-col gap-1.5">
          <EntryRow
            icon={UsbIcon}
            title={t("welcome.extractFirmware")}
            description={t("welcome.entryExtractDesc")}
            disabled={importing || opening}
            onClick={() => openHardwareDialog("extract")}
          />
          <EntryRow
            icon={FileUpIcon}
            title={t("welcome.importFirmware")}
            description={t("welcome.entryImportDesc")}
            loading={importing}
            disabled={opening}
            onClick={() => void actions.importFirmware()}
          />
          <EntryRow
            icon={FileJsonIcon}
            title={t("welcome.openStudioConfig")}
            description={t("welcome.entryOpenJsonDesc")}
            loading={opening}
            disabled={importing}
            onClick={() => actions.openJsonPicker()}
          />
          <EntryRow
            icon={HistoryIcon}
            title={t("welcome.startFromSnapshot")}
            description={t("welcome.entrySnapshotDesc")}
            disabled={importing || opening}
            onClick={openSnapshotStart}
          />
          <EntryRow
            icon={SparklesIcon}
            title={t("welcome.loadDemo")}
            description={t("welcome.entryDemoDesc")}
            recommended
            onClick={() => actions.loadDemo()}
          />
        </section>

        {/* Recent JSON projects and snapshots, ordered by last operation */}
        <section className="flex flex-col gap-2" aria-labelledby="welcome-recent-heading">
          <div className="flex items-end justify-between gap-4 px-0.5">
            <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
              <h2
                id="welcome-recent-heading"
                className="inline-flex items-center gap-2 text-xs font-semibold tracking-wide text-foreground"
              >
                <HistoryIcon className="size-3.5 text-primary" />
                {t("welcome.recentTitle")}
              </h2>
              <p className="text-[11px] text-muted-foreground">{t("welcome.recentSubtitle")}</p>
            </div>
            {recentItems.length > 0 && (
              <button
                type="button"
                onClick={() => recentHistoryStore.clear()}
                title={t("welcome.clearRecentHint")}
                className="shrink-0 px-1 text-[11px] text-muted-foreground transition-colors hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60"
              >
                {t("welcome.clearRecent")}
              </button>
            )}
          </div>

          {visibleRecent.length === 0 ? (
            <div className="flex items-center gap-3 px-1 py-3.5 text-muted-foreground">
              <HistoryIcon className="size-4 shrink-0 text-muted-foreground/60" />
              <div className="flex min-w-0 flex-col gap-0.5">
                <span className="text-xs font-medium text-foreground/85">{t("welcome.recentEmpty")}</span>
                <span className="text-[11px] text-muted-foreground">{t("welcome.recentEmptyHint")}</span>
              </div>
            </div>
          ) : (
            <div className="flex flex-col gap-0.5">
              {visibleRecent.map(renderRecentRow)}
              <Dialog>
                <DialogTrigger asChild>
                  <button
                    type="button"
                    className="mt-1 flex w-full items-center justify-center gap-1.5 border-t border-border py-2 text-xs text-muted-foreground transition-colors hover:bg-accent/30 hover:text-foreground focus-visible:ring-1 focus-visible:ring-primary"
                  >
                    {t("welcome.showAll")}
                    <ArrowRightIcon className="size-3.5" />
                  </button>
                </DialogTrigger>
                <DialogContent className="max-h-[85vh] grid-rows-[auto_minmax(0,1fr)] sm:max-w-3xl">
                  <DialogHeader className="border-b border-border pb-3 pr-8">
                    <DialogTitle className="flex items-center gap-2">
                      <HistoryIcon className="size-4 text-primary" />
                      {t("welcome.allRecent")}
                      <Badge variant="outline">{recentItems.length}</Badge>
                    </DialogTitle>
                    <DialogDescription>{t("welcome.recentSubtitle")}</DialogDescription>
                  </DialogHeader>
                  <div className="studio-scroll min-w-0 space-y-0.5 overflow-y-auto">
                    {recentItems.map(renderRecentRow)}
                  </div>
                </DialogContent>
              </Dialog>
            </div>
          )}
        </section>
      </div>
      <SnapshotStartDialog open={snapshotDialogOpen} onOpenChange={setSnapshotDialogOpen} />
    </div>
  )
}

import { useEffect, useMemo, useState } from "react"
import {
  ArchiveIcon,
  AudioWaveformIcon,
  ChevronDownIcon,
  DownloadIcon,
  FileJsonIcon,
  FileOutputIcon,
  FileUpIcon,
  FolderOpenIcon,
  HardDriveDownloadIcon,
  LoaderCircleIcon,
  PlayIcon,
  Redo2Icon,
  SaveIcon,
  SlidersHorizontalIcon,
  SparklesIcon,
  Undo2Icon,
  UsbIcon,
  XIcon,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuShortcut,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Separator } from "@/components/ui/separator"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { useHardwareActions } from "@/hooks/use-hardware-actions"
import { isHardwareTaskActive } from "@/lib/device-guard"
import { useProjectActions } from "@/hooks/use-project-actions"
import { useI18n } from "@/i18n"
import { diffDocuments, totalChangeRows } from "@/lib/diff"
import { modeLabel, type CompareMode } from "@/lib/types"
import { cn } from "@/lib/utils"
import {
  selectCanRedo,
  selectCanUndo,
  selectIsDirty,
  useStudioStore,
} from "@/store/studio"

export function Toolbar() {
  const { t } = useI18n()
  const actions = useProjectActions()
  const hardware = useHardwareActions()
  const doc = useStudioStore((state) => state.document)
  const baseline = useStudioStore((state) => state.baseline)
  const sourcePath = useStudioStore((state) => state.sourcePath)
  const projectPath = useStudioStore((state) => state.projectPath)
  const ui = useStudioStore((state) => state.ui)
  const isDirty = useStudioStore(selectIsDirty)
  const canUndo = useStudioStore(selectCanUndo)
  const canRedo = useStudioStore(selectCanRedo)
  const undo = useStudioStore((state) => state.undo)
  const redo = useStudioStore((state) => state.redo)
  const renameProject = useStudioStore((state) => state.renameProject)
  const setMode = useStudioStore((state) => state.setMode)
  const setCompare = useStudioStore((state) => state.setCompare)
  const openHardwareDialog = useStudioStore((state) => state.openHardwareDialog)
  const setModSheetOpen = useStudioStore((state) => state.setModSheetOpen)
  const setSnapshotDrawerOpen = useStudioStore((state) => state.setSnapshotDrawerOpen)
  const previewRunning = useStudioStore((state) => state.previewRunning)
  const hardwareTask = useStudioStore((state) => state.hardwareTask)
  const hardwareBusy = isHardwareTaskActive(hardwareTask)
  const lastPreview = useStudioStore((state) => state.lastPreview)

  const [draftName, setDraftName] = useState(doc?.name ?? "")
  useEffect(() => {
    setDraftName(doc?.name ?? "")
  }, [doc?.name])

  const changeCount = useMemo(() => {
    if (!doc || !baseline) return 0
    return totalChangeRows(diffDocuments(baseline, doc))
  }, [doc, baseline])

  const commitName = () => {
    if (!doc) return
    const trimmed = draftName.trim()
    if (!trimmed) {
      setDraftName(doc.name)
      return
    }
    if (trimmed !== doc.name) renameProject(trimmed)
    else setDraftName(doc.name)
  }

  const requestClose = () => {
    if (!doc) return
    actions.requestCloseProject()
  }

  if (!doc) {
    return (
      <header className="flex h-12 shrink-0 items-center gap-2 border-b border-border bg-card/75 px-3 backdrop-blur-sm">
        <div className="flex items-center gap-2">
          <div className="flex size-7 items-center justify-center rounded-md bg-primary text-primary-foreground shadow-sm">
            <AudioWaveformIcon className="size-4" />
          </div>
          <span className="text-[13px] font-semibold tracking-tight text-foreground">
            MISP Studio
          </span>
        </div>
        <Separator orientation="vertical" className="mx-1 h-5" />
        <span className="text-xs text-muted-foreground">{t("toolbar.startPage")}</span>
        <div className="flex-1" />
      </header>
    )
  }

  return (
    <header className="flex h-12 shrink-0 items-center gap-1.5 border-b border-border bg-card/75 px-3 backdrop-blur-sm">
      {/* Brand */}
      <button
        type="button"
        onClick={requestClose}
        title={t("toolbar.brandTitle")}
        className="flex shrink-0 items-center gap-2 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
      >
        <span className="flex size-7 items-center justify-center rounded-md bg-primary text-primary-foreground shadow-sm">
          <AudioWaveformIcon className="size-4" />
        </span>
        <span className="hidden text-[13px] font-semibold tracking-tight text-foreground xl:inline">
          MISP Studio
        </span>
      </button>

      <Separator orientation="vertical" className="mx-0.5 h-5" />

      {/* File menu */}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button type="button" variant="ghost" size="sm" className="text-foreground">
            <FolderOpenIcon data-icon="inline-start" />
            {t("toolbar.fileMenu")}
            <ChevronDownIcon data-icon="inline-end" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-64">
          <DropdownMenuGroup>
            <DropdownMenuLabel>{t("toolbar.openGroup")}</DropdownMenuLabel>
            <DropdownMenuItem onSelect={() => openHardwareDialog("extract")}>
              <UsbIcon />
              {t("toolbar.extractFirmware")}
              <span className="ml-auto text-[9.5px] text-muted-foreground">
                {t("toolbar.requiresHardware")}
              </span>
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => void actions.importFirmware()}>
              <FileUpIcon />
              {t("toolbar.importFirmware")}
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => actions.openJsonPicker()}>
              <FileJsonIcon />
              {t("toolbar.openStudioConfig")}
              <DropdownMenuShortcut>Ctrl O</DropdownMenuShortcut>
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => actions.loadDemo()}>
              <SparklesIcon />
              {t("toolbar.loadDemo")}
            </DropdownMenuItem>
          </DropdownMenuGroup>
          <DropdownMenuSeparator />
          <DropdownMenuGroup>
            <DropdownMenuLabel>{t("toolbar.saveGroup")}</DropdownMenuLabel>
            <DropdownMenuItem onSelect={() => void actions.saveProject()}>
              <SaveIcon />
              {t("toolbar.save")}
              <DropdownMenuShortcut>Ctrl S</DropdownMenuShortcut>
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => void actions.saveProjectAs()}>
              <DownloadIcon />
              {t("toolbar.saveAs")}
              <DropdownMenuShortcut>Ctrl Shift S</DropdownMenuShortcut>
            </DropdownMenuItem>
            <DropdownMenuItem
              disabled={!sourcePath}
              onSelect={() => void actions.buildFirmwareCopy()}
              title={
                sourcePath
                  ? t("toolbar.buildFirmwareCopyTitleReady")
                  : t("toolbar.buildFirmwareCopyTitleDisabled")
              }
            >
              <FileOutputIcon />
              {t("toolbar.buildFirmwareCopy")}
              <span className="ml-auto text-[9.5px] text-muted-foreground">
                {t("toolbar.localFileOnly")}
              </span>
            </DropdownMenuItem>
          </DropdownMenuGroup>
          <DropdownMenuSeparator />
          <DropdownMenuGroup>
            <DropdownMenuItem onSelect={requestClose}>
              <XIcon />
              {t("toolbar.closeProject")}
            </DropdownMenuItem>
          </DropdownMenuGroup>
        </DropdownMenuContent>
      </DropdownMenu>

      <Separator orientation="vertical" className="mx-0.5 h-5" />

      {/* Project name */}
      <div className="flex min-w-0 items-center gap-1.5">
        <span
          className={cn(
            "size-1.5 shrink-0 rounded-full transition-colors",
            isDirty ? "bg-primary" : "bg-muted-foreground/35"
          )}
          title={isDirty ? t("toolbar.hasUnsavedChanges") : t("toolbar.matchesSaved")}
          aria-label={isDirty ? t("toolbar.hasUnsavedChanges") : t("toolbar.saved")}
        />
        <Input
          value={draftName}
          onChange={(event) => setDraftName(event.target.value)}
          onBlur={commitName}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault()
              event.currentTarget.blur()
            } else if (event.key === "Escape") {
              setDraftName(doc.name)
              event.currentTarget.blur()
            }
          }}
          maxLength={80}
          aria-label={t("toolbar.projectNameAria")}
          title={t("toolbar.projectNameTitle", {
            path: projectPath ?? t("toolbar.notSavedToFile"),
          })}
          className="h-7 w-[118px] border-transparent bg-transparent px-1.5 text-xs font-medium shadow-none hover:border-border xl:w-[168px]"
        />
      </div>

      <div className="mx-0.5 flex shrink-0 items-center">
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              disabled={!canUndo}
              onClick={undo}
              aria-label={t("toolbar.undo")}
            >
              <Undo2Icon />
            </Button>
          </TooltipTrigger>
          <TooltipContent>{t("toolbar.undoTooltip")}</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              disabled={!canRedo}
              onClick={redo}
              aria-label={t("toolbar.redo")}
            >
              <Redo2Icon />
            </Button>
          </TooltipTrigger>
          <TooltipContent>{t("toolbar.redoTooltip")}</TooltipContent>
        </Tooltip>
      </div>

      {/* Mode */}
      <ToggleGroup
        type="single"
        variant="default"
        size="sm"
        value={ui.mode}
        aria-label={t("toolbar.modeAria")}
        onValueChange={(value) => {
          if (value) setMode(value)
        }}
      >
        {doc.modes.map((mode) => (
          <ToggleGroupItem
            key={mode}
            value={mode}
            title={t("toolbar.modeTitle", { mode: modeLabel(mode) })}
          >
            {modeLabel(mode)}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>

      {/* A/B compare */}
      <ToggleGroup
        type="single"
        variant="default"
        size="sm"
        value={ui.compare}
        aria-label={t("toolbar.compareAria")}
        onValueChange={(value) => {
          if (value) setCompare(value as CompareMode)
        }}
      >
        <ToggleGroupItem value="A" title={t("toolbar.compareATitle")}>
          A<span className="hidden xl:inline">{t("toolbar.compareALabel")}</span>
        </ToggleGroupItem>
        <ToggleGroupItem value="B" title={t("toolbar.compareBTitle")}>
          B<span className="hidden xl:inline">{t("toolbar.compareBLabel")}</span>
        </ToggleGroupItem>
      </ToggleGroup>

      <div className="min-w-0 flex-1" />

      {/* Modifications drawer */}
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="shrink-0"
        onClick={() => setModSheetOpen(true)}
        title={t("toolbar.modificationsTitle")}
      >
        <SlidersHorizontalIcon data-icon="inline-start" />
        <span className="hidden xl:inline">{t("toolbar.modifications")}</span>
        <span
          className={cn(
            "inline-flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[9.5px] font-semibold tabular-nums",
            changeCount > 0
              ? "bg-primary/15 text-primary"
              : "bg-muted text-muted-foreground"
          )}
        >
          {changeCount > 99 ? "99+" : changeCount}
        </span>
      </Button>

      {/* Snapshots drawer (pure local list; never flashes from drawer) */}
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="shrink-0"
        onClick={() => setSnapshotDrawerOpen(true)}
        title={t("toolbar.snapshotsTitle")}
      >
        <ArchiveIcon data-icon="inline-start" />
        <span className="hidden xl:inline">{t("toolbar.snapshots")}</span>
      </Button>

      {/* Save JSON */}
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="shrink-0"
            onClick={() => void actions.saveProject()}
            aria-label={t("toolbar.saveJsonAria")}
          >
            <SaveIcon data-icon="inline-start" />
            <span className="hidden xl:inline">{t("toolbar.save")}</span>
          </Button>
        </TooltipTrigger>
        <TooltipContent>
          {t("toolbar.saveTooltip", { path: projectPath ? ` · ${projectPath}` : "" })}
        </TooltipContent>
      </Tooltip>

      {/* Preview */}
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="shrink-0"
            disabled={previewRunning || hardwareBusy}
            onClick={() => void actions.preview()}
            aria-label={t("toolbar.previewAria")}
            title={
              hardwareBusy
                ? t("hw.error.deviceBusyDesc")
                : previewRunning
                  ? t("toolbar.previewRunningTitle")
                  : ui.compare === "A"
                    ? t("toolbar.previewSideATitle")
                    : t("toolbar.previewTitle")
            }
          >
            {previewRunning ? (
              <LoaderCircleIcon data-icon="inline-start" className="animate-spin" />
            ) : (
              <PlayIcon data-icon="inline-start" />
            )}
            {previewRunning ? t("toolbar.previewRunning") : t("toolbar.preview")}
          </Button>
        </TooltipTrigger>
        <TooltipContent>
          {hardwareBusy
            ? t("hw.error.deviceBusyDesc")
            : previewRunning
              ? t("toolbar.previewRunningTitle")
              : lastPreview?.stale
                ? t("toolbar.previewStaleTooltip", { mode: modeLabel(lastPreview.mode) })
                : t("toolbar.previewTooltip", {
                    suffix: ui.compare === "A" ? t("toolbar.previewTooltipASuffix") : "",
                  })}
        </TooltipContent>
      </Tooltip>

      {/* Flash */}
      <Button
        type="button"
        size="sm"
        className="shrink-0"
        disabled={previewRunning || hardwareBusy}
        onClick={() => void hardware.prepareFlash()}
        title={previewRunning || hardwareBusy ? t("hw.error.deviceBusyDesc") : t("toolbar.flashTitle")}
      >
        <HardDriveDownloadIcon data-icon="inline-start" />
        {t("toolbar.flash")}
      </Button>
    </header>
  )
}

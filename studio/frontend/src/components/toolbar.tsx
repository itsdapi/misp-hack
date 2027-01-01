import { useEffect, useMemo, useRef, useState } from "react"
import {
  ArrowRightLeftIcon,
  AudioWaveformIcon,
  DownloadIcon,
  FactoryIcon,
  FileJsonIcon,
  FileOutputIcon,
  FileUpIcon,
  HardDriveDownloadIcon,
  LoaderCircleIcon,
  PlayIcon,
  Redo2Icon,
  SaveIcon,
  Undo2Icon,
  UsbIcon,
  XIcon,
} from "lucide-react"
import { Popover } from "radix-ui"

import { Button, LoadingIcon } from "@/components/ui/button"
import { SettingsMenu } from "@/components/language-switcher"
import { ToolbarMenuTrigger } from "@/components/toolbar-menu-trigger"
import { ToolbarMenuContent } from "@/components/toolbar-menu-content"
import {
  DropdownMenu,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuShortcut,
} from "@/components/ui/dropdown-menu"
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuTrigger,
} from "@/components/ui/context-menu"
import { Input } from "@/components/ui/input"
import { Separator } from "@/components/ui/separator"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { TooltipHint } from "@/components/ui/tooltip"
import { useHardwareActions } from "@/hooks/use-hardware-actions"
import { isHardwareTaskActive } from "@/lib/device-guard"
import { useProjectActions } from "@/hooks/use-project-actions"
import { useStudioTasks } from "@/hooks/use-studio-tasks"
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
  const importing = useStudioTasks((state) => Boolean(state.importFirmware))
  const opening = useStudioTasks((state) => Boolean(state.openProject))
  const saving = useStudioTasks((state) => state.saveProject)
  const buildingCopy = useStudioTasks((state) => Boolean(state.buildCopy))
  const preparingFlash = useStudioTasks((state) => Boolean(state.prepareFlash))
  const doc = useStudioStore((state) => state.document)
  const baseline = useStudioStore((state) => state.baseline)
  const sourcePath = useStudioStore((state) => state.sourcePath)
  const projectPath = useStudioStore((state) => state.projectPath)
  const ui = useStudioStore((state) => state.ui)
  const canUndo = useStudioStore(selectCanUndo)
  const isDirty = useStudioStore(selectIsDirty)
  const canRedo = useStudioStore(selectCanRedo)
  const undo = useStudioStore((state) => state.undo)
  const redo = useStudioStore((state) => state.redo)
  const renameProject = useStudioStore((state) => state.renameProject)
  const setMode = useStudioStore((state) => state.setMode)
  const syncMode = useStudioStore((state) => state.syncMode)
  const viewingSnapshot = useStudioStore((state) => state.viewingSnapshot)
  const setCompare = useStudioStore((state) => state.setCompare)
  const openHardwareDialog = useStudioStore((state) => state.openHardwareDialog)
  const setModSheetOpen = useStudioStore((state) => state.setModSheetOpen)
  const setSnapshotDrawerOpen = useStudioStore((state) => state.setSnapshotDrawerOpen)
  const previewRunning = useStudioStore((state) => state.previewRunning)
  const previewPending = useStudioStore((state) => state.previewPending)
  const previewConfirmRequired = useStudioStore((state) => state.previewConfirmRequired)
  const isDemo = useStudioStore((state) => state.isDemo)
  const hardwareTask = useStudioStore((state) => state.hardwareTask)
  const hardwareBusy = isHardwareTaskActive(hardwareTask)
  const lastPreview = useStudioStore((state) => state.lastPreview)
  const previewSide = ui.compare === "A" ? "A" : "B"
  const previewPanel = useRef<HTMLDivElement>(null)
  const flashPanel = useRef<HTMLDivElement>(null)
  const [previewPopoverOpen, setPreviewPopoverOpen] = useState(false)

  useEffect(() => {
    if (!previewConfirmRequired) setPreviewPopoverOpen(false)
  }, [previewConfirmRequired])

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
      <header className="flex h-[55px] shrink-0 items-center gap-3 border-b border-border bg-[#0e1010] px-4">
        <div className="flex items-center gap-2">
          <div className="flex size-7 items-center justify-center bg-primary text-primary-foreground">
            <AudioWaveformIcon className="size-4" />
          </div>
          <span className="text-[13px] font-semibold tracking-tight text-foreground">
            MISP Studio
          </span>
        </div>
        <div className="flex-1" />
        <SettingsMenu labelText={t("toolbar.settings")} />
      </header>
    )
  }

  return (
    <header className="flex h-[55px] shrink-0 items-center gap-2 overflow-x-auto border-b border-border bg-[#0e1010] px-4 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
      {/* Brand */}
      <TooltipHint content={t("toolbar.brandTitle")}>
        <button
          type="button"
          onClick={requestClose}
          className="flex shrink-0 items-center gap-2 outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
        >
          <span className="flex size-7 items-center justify-center bg-transparent text-success">
            <AudioWaveformIcon className="size-4" />
          </span>
          <span className="text-[13px] font-semibold tracking-[0.06em] text-foreground">
            MISP Studio
          </span>
        </button>
      </TooltipHint>

      <Separator orientation="vertical" className="mx-1 h-full self-stretch" />

      {/* File menu */}
      <DropdownMenu>
        <ToolbarMenuTrigger busy={importing || opening || Boolean(saving) || buildingCopy}>
          {t("toolbar.fileMenu")}
        </ToolbarMenuTrigger>
        <ToolbarMenuContent>
          <DropdownMenuGroup>
            <DropdownMenuLabel>{t("toolbar.openGroup")}</DropdownMenuLabel>
            <DropdownMenuItem onSelect={() => openHardwareDialog("extract")}>
              <UsbIcon />
              {t("toolbar.extractFirmware")}
              <span className="ml-auto text-[9.5px] text-muted-foreground">
                {t("toolbar.requiresHardware")}
              </span>
            </DropdownMenuItem>
            <DropdownMenuItem disabled={importing || opening} aria-busy={importing} onSelect={() => void actions.importFirmware()}>
              {importing ? <LoadingIcon /> : <FileUpIcon />}
              {t("toolbar.importFirmware")}
            </DropdownMenuItem>
            <DropdownMenuItem disabled={importing || opening} aria-busy={opening} onSelect={() => actions.openJsonPicker()}>
              {opening ? <LoadingIcon /> : <FileJsonIcon />}
              {t("toolbar.openStudioConfig")}
              <DropdownMenuShortcut>Ctrl O</DropdownMenuShortcut>
            </DropdownMenuItem>
            <DropdownMenuItem disabled={importing || opening} onSelect={() => actions.loadFactoryTuning()}>
              <FactoryIcon />
              {t("toolbar.loadFactoryTuning")}
            </DropdownMenuItem>
          </DropdownMenuGroup>
          <DropdownMenuSeparator />
          <DropdownMenuGroup>
            <DropdownMenuLabel>{t("toolbar.saveGroup")}</DropdownMenuLabel>
            <DropdownMenuItem disabled={Boolean(saving)} aria-busy={saving === "save"} onSelect={() => void actions.saveProject()}>
              {saving === "save" ? <LoadingIcon /> : <SaveIcon />}
              {t("toolbar.save")}
              <DropdownMenuShortcut>Ctrl S</DropdownMenuShortcut>
            </DropdownMenuItem>
            <DropdownMenuItem disabled={Boolean(saving)} aria-busy={saving === "saveAs"} onSelect={() => void actions.saveProjectAs()}>
              {saving === "saveAs" ? <LoadingIcon /> : <DownloadIcon />}
              {t("toolbar.saveAs")}
              <DropdownMenuShortcut>Ctrl Shift S</DropdownMenuShortcut>
            </DropdownMenuItem>
            <TooltipHint
              content={
                sourcePath
                  ? t("toolbar.buildFirmwareCopyTitleReady")
                  : t("toolbar.buildFirmwareCopyTitleDisabled")
              }
              wrapperClassName="block w-full"
            >
              <DropdownMenuItem
                disabled={!sourcePath || buildingCopy}
                aria-busy={buildingCopy}
                onSelect={() => void actions.buildFirmwareCopy()}
              >
                {buildingCopy ? <LoadingIcon /> : <FileOutputIcon />}
                {t("toolbar.buildFirmwareCopy")}
                <span className="ml-auto text-[9.5px] text-muted-foreground">
                  {t("toolbar.localFileOnly")}
                </span>
              </DropdownMenuItem>
            </TooltipHint>
          </DropdownMenuGroup>
          <DropdownMenuSeparator />
          <DropdownMenuGroup>
            <DropdownMenuItem onSelect={requestClose}>
              <XIcon />
              {t("toolbar.closeProject")}
            </DropdownMenuItem>
          </DropdownMenuGroup>
        </ToolbarMenuContent>
      </DropdownMenu>

      <SettingsMenu labelText={t("toolbar.settings")} />

      <Separator orientation="vertical" className="mx-1 h-full self-stretch" />

      {/* Project name */}
      <div className="flex min-w-0 shrink items-center gap-1.5">
        <span className="flex w-2 shrink-0 items-center">
          {isDirty && (
            <TooltipHint content={t("status.unsaved")}>
              <span role="img" aria-label={t("status.unsaved")} className="size-2 rounded-full bg-primary" />
            </TooltipHint>
          )}
        </span>
        <TooltipHint
          content={t("toolbar.projectNameTitle", {
            path: projectPath ?? t("toolbar.notSavedToFile"),
          })}
        >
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
            className="h-8 w-[118px] border-transparent bg-transparent px-1.5 text-xs font-medium shadow-none hover:border-border xl:w-[168px]"
          />
        </TooltipHint>
      </div>

      <div className="flex h-full shrink-0 items-center self-stretch border-l border-border pl-1">
        <TooltipHint content={t("toolbar.undoTooltip")}>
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
        </TooltipHint>
        <TooltipHint content={t("toolbar.redoTooltip")}>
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
        </TooltipHint>
      </div>

      <div className="min-w-4 flex-1" />

      {/* Snapshots drawer (pure local list; never flashes from drawer) */}
      <TooltipHint content={t("toolbar.snapshotsTitle")}>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="shrink-0"
          onClick={() => setSnapshotDrawerOpen(true)}
        >
          <span>{t("toolbar.snapshots")}</span>
        </Button>
      </TooltipHint>

      {/* Modifications drawer */}
      <TooltipHint content={t("toolbar.modificationsTitle")}>
        <Button type="button" variant="ghost" size="sm" className="shrink-0" onClick={() => setModSheetOpen(true)}>
          <span>{t("toolbar.modifications")}</span>
          <span
            className={cn(
              "border-l border-border pl-1.5 text-[9.5px] font-medium tabular-nums",
              changeCount > 0
                ? "bg-primary/15 text-primary"
                : "bg-muted text-muted-foreground"
            )}
          >
            {changeCount > 99 ? "99+" : changeCount}
          </span>
        </Button>
      </TooltipHint>

      {/* Mode */}
      <ToggleGroup
        type="single"
        variant="default"
        size="sm"
        className="shrink-0 translate-y-0.5 border-b border-[#323835] rounded-none"
        value={ui.mode}
        aria-label={t("toolbar.modeAria")}
        onValueChange={(value) => {
          if (value) setMode(value)
        }}
      >
        {doc.modes.map((mode) => {
          const targetModes = doc.modes.filter((candidate) => candidate !== mode)
          return (
            <ContextMenu key={mode}>
              <ContextMenuTrigger asChild>
                <span className="inline-flex">
                  <TooltipHint content={t("toolbar.modeTitle", { mode: modeLabel(mode) })}>
                    <ToggleGroupItem value={mode}>
                      {modeLabel(mode)}
                    </ToggleGroupItem>
                  </TooltipHint>
                </span>
              </ContextMenuTrigger>
              {targetModes.length > 0 ? (
                <ContextMenuContent>
                  {targetModes.map((targetMode) => (
                    <ContextMenuItem
                      key={targetMode}
                      disabled={Boolean(viewingSnapshot) || ui.compare === "A"}
                      onSelect={() => syncMode(mode, targetMode)}
                    >
                      <ArrowRightLeftIcon />
                      {t("toolbar.syncModeTo", { mode: modeLabel(targetMode) })}
                    </ContextMenuItem>
                  ))}
                </ContextMenuContent>
              ) : null}
            </ContextMenu>
          )
        })}
      </ToggleGroup>

      {/* A/B compare */}
      <ToggleGroup
        type="single"
        variant="default"
        size="sm"
        className="shrink-0 translate-y-0.5 border-b border-[#323835] rounded-none"
        value={ui.compare}
        aria-label={t("toolbar.compareAria")}
        onValueChange={(value) => {
          if (value) setCompare(value as CompareMode)
        }}
      >
        <TooltipHint content={t("toolbar.compareATitle")}>
          <ToggleGroupItem value="A">
            A<span className="hidden xl:inline">{t("toolbar.compareALabel")}</span>
          </ToggleGroupItem>
        </TooltipHint>
        <TooltipHint content={t("toolbar.compareBTitle")}>
          <ToggleGroupItem value="B">
            B<span className="hidden xl:inline">{t("toolbar.compareBLabel")}</span>
          </ToggleGroupItem>
        </TooltipHint>
      </ToggleGroup>

      {/* Save JSON */}
      <TooltipHint
        content={t("toolbar.saveTooltip", { path: projectPath ? ` · ${projectPath}` : "" })}
      >
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-8 shrink-0 rounded-none border border-[#414844] border-b-2 border-b-[#79bd87] bg-transparent px-3 text-[#b4e7be] hover:bg-accent"
          onClick={() => void actions.saveProject()}
          loading={Boolean(saving)}
          aria-label={t("toolbar.saveJsonAria")}
        >
          {!saving && <SaveIcon data-icon="inline-start" />}
          <span className="hidden xl:inline">{t("toolbar.save")}</span>
        </Button>
      </TooltipHint>

      {/* Flash */}
      <Popover.Root>
        <TooltipHint
          content={
            isDemo
              ? null
              : preparingFlash
                ? t("toolbar.flashPrepare")
                : previewRunning || hardwareBusy
                  ? t("hw.error.deviceBusyDesc")
                  : t("toolbar.flashTitle")
          }
          disabled={isDemo || previewRunning || hardwareBusy}
        >
          <Popover.Trigger asChild>
            <Button
              type="button"
              size="sm"
              className="h-8 shrink-0 rounded-none border border-[#414844] border-b-2 border-b-[#7a612a] bg-transparent px-3 text-[#f1c55a] hover:bg-accent"
              disabled={isDemo || previewRunning || hardwareBusy}
              loading={preparingFlash}
            >
              {!preparingFlash && <HardDriveDownloadIcon data-icon="inline-start" />}
              {t(preparingFlash ? "toolbar.flashPrepare" : "toolbar.flash")}
            </Button>
          </Popover.Trigger>
        </TooltipHint>
        <Popover.Portal>
          <Popover.Content
            ref={flashPanel}
            side="bottom"
            align="end"
            sideOffset={8}
            collisionPadding={12}
            aria-label={t("toolbar.flash")}
            tabIndex={-1}
            onOpenAutoFocus={(event) => {
              event.preventDefault()
              flashPanel.current?.focus()
            }}
            className="z-50 w-72 max-w-[calc(100vw-24px)] origin-(--radix-popover-content-transform-origin) space-y-2.5 rounded-md border border-border bg-popover p-3 text-xs text-popover-foreground shadow-lg data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 data-[side=bottom]:slide-in-from-top-2 data-[side=top]:slide-in-from-bottom-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2"
          >
            <p className="font-semibold">{t("toolbar.flash")}</p>
            <p className="text-muted-foreground">{t("toolbar.flashPrepareDesc")}</p>
            <div className="flex justify-end">
              <Popover.Close asChild>
                <Button
                  type="button"
                  size="sm"
                  disabled={isDemo || previewRunning || hardwareBusy}
                  loading={preparingFlash}
                  onClick={() => void hardware.prepareFlash()}
                >
                  {t("toolbar.flashPrepare")}
                </Button>
              </Popover.Close>
            </div>
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
      {/* Preview */}
      <Popover.Root
        open={previewConfirmRequired && previewPopoverOpen}
        onOpenChange={(open) => setPreviewPopoverOpen(previewConfirmRequired && open)}
      >
        <TooltipHint
          content={
            isDemo
              ? null
              : hardwareBusy
                ? t("hw.error.deviceBusyDesc")
                : previewRunning
                  ? t("toolbar.previewRunningTitle")
                  : !previewConfirmRequired
                    ? t("toolbar.previewInstantTitle")
                    : ui.compare === "A"
                      ? t("toolbar.previewSideATitle")
                      : t("toolbar.previewTitle")
          }
          disabled={isDemo || hardwareBusy || preparingFlash}
        >
          <Popover.Trigger asChild>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-8 shrink-0 rounded-none border-[#547a5b] bg-[#91d7a0] px-3 font-semibold text-[#111711] hover:bg-[#a9e6b4]"
              disabled={isDemo || hardwareBusy || preparingFlash}
              aria-busy={previewRunning}
              aria-label={t("toolbar.previewAria")}
              onClick={() => {
                if (!previewConfirmRequired) void actions.preview()
              }}
            >
              {previewRunning ? (
                <LoaderCircleIcon data-icon="inline-start" className="animate-spin" />
              ) : (
                <PlayIcon data-icon="inline-start" />
              )}
              {previewRunning ? t("toolbar.previewRunning") : t("toolbar.preview")}
            </Button>
          </Popover.Trigger>
        </TooltipHint>
        <Popover.Portal>
          <Popover.Content
            ref={previewPanel}
            side="bottom"
            align="end"
            sideOffset={8}
            collisionPadding={12}
            aria-label={t("toolbar.preview")}
            tabIndex={-1}
            onOpenAutoFocus={(event) => {
              event.preventDefault()
              previewPanel.current?.focus()
            }}
            className="z-50 w-72 max-w-[calc(100vw-24px)] origin-(--radix-popover-content-transform-origin) space-y-2.5 rounded-md border border-border bg-popover p-3 text-xs text-popover-foreground shadow-lg data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 data-[side=bottom]:slide-in-from-top-2 data-[side=top]:slide-in-from-bottom-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2"
          >
            <p className="font-semibold">{t("toolbar.preview")}</p>
            {previewRunning ? (
              <p className="flex items-start gap-2 text-muted-foreground" role="status">
                <LoaderCircleIcon className="mt-0.5 size-3.5 shrink-0 animate-spin" />
                <span>
                  {t("preview.status.sending")}
                  {previewPending ? ` · ${modeLabel(previewPending.mode)} · ${previewPending.side}` : ""}
                </span>
              </p>
            ) : (
              <>
                <p className="text-muted-foreground">
                  {modeLabel(ui.mode)} · {t(previewSide === "A" ? "preview.targetA" : "preview.targetB")}
                </p>
                <p className="text-muted-foreground">{t("preview.desc.idle")}</p>
                {lastPreview ? (
                  <div className="space-y-1 border-t border-border pt-2 text-muted-foreground" role="status">
                    <p>{t("preview.lastResult", {
                      mode: modeLabel(lastPreview.mode),
                      side: lastPreview.side,
                      status: t(`preview.status.${lastPreview.status}`),
                    })}</p>
                    {lastPreview.error ? (
                      <p tabIndex={0} className="max-h-24 select-text overflow-y-auto whitespace-pre-wrap wrap-anywhere text-destructive">
                        {lastPreview.error}
                      </p>
                    ) : null}
                  </div>
                ) : null}
                <div className="flex justify-end">
                  <Button type="button" size="sm" disabled={isDemo || hardwareBusy || preparingFlash} onClick={() => void actions.preview()}>
                    {t("preview.confirm")}
                  </Button>
                </div>
              </>
            )}
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>

    </header>
  )
}

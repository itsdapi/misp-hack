import { MediaEditor } from "./media-editor"
import { isMediaKind } from "@/lib/media-effects"
import { useEffect, useMemo, useRef } from "react"
import {
  AlignVerticalJustifyCenterIcon,
  Link2Icon,
  LockIcon,
  Power,
  RotateCcwIcon,
} from "lucide-react"
import { Popover } from "radix-ui"

import { BandInspector, BandSelector } from "@/components/band-inspector"
import { isReferenceValue, isUnverifiedKind } from "@/lib/module-access"
import { DynamicsEditor } from "./dynamics-editor"
import { VBassEditor } from "@/components/vbass-editor"
import { EqGraph } from "@/components/eq-graph"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty"
import { Separator } from "@/components/ui/separator"
import { useI18n } from "@/i18n"
import { isSharedNode, type NodeDiff } from "@/lib/diff"
import { modificationSelectors } from "@/lib/mod-target"
import {
  editableBypassValue,
  isNodeEditable,
  nodeLabel,
  nodeMetaFor,
  resolveBaselineNodeConfig,
  resolveNodeConfig,
} from "@/lib/nodes"
import { LIMITS, resetEqToFlat } from "@/lib/eq"
import { modeLabel } from "@/lib/types"
import { cn } from "@/lib/utils"
import { selectDisplayedBaseline, selectDisplayedDocument, useStudioStore } from "@/store/studio"
import { HistoryViewGuard } from "@/components/viewing-history-banner"

function ConfigRefRow({ label, configId }: { label: string; configId: string | undefined }) {
  const { t } = useI18n()
  return (
    <div className="flex items-center justify-between gap-3 rounded-md border border-border/70 bg-background/40 px-2.5 py-1.5">
      <span className="text-[11px] text-muted-foreground">{label}</span>
      <code className="truncate font-mono text-[10.5px] text-foreground/85">
        {configId ?? t("eq.configRefMissing")}
      </code>
    </div>
  )
}

export function EqEditor({ diffs }: { diffs: NodeDiff[] }) {
  const { t } = useI18n()
  const doc = useStudioStore(selectDisplayedDocument)
  const baseline = useStudioStore(selectDisplayedBaseline)
  const viewingSnapshot = useStudioStore((state) => state.viewingSnapshot)
  const isViewingHistory = viewingSnapshot !== null
  const workspaceBaselineKind = useStudioStore((state) => state.baselineKind)
  const baselineKind = isViewingHistory ? "firmware" : workspaceBaselineKind
  const ui = useStudioStore((state) => state.ui)
  const applyConfigEdit = useStudioStore((state) => state.applyConfigEdit)
  const toggleModule = useStudioStore((state) => state.toggleModule)
  const resetNodeToInitial = useStudioStore((state) => state.resetNodeToInitial)
  const selectNode = useStudioStore((state) => state.selectNode)
  const modificationFocus = useStudioStore((state) => state.modificationFocus)
  const editorContainerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!modificationFocus) return
    let timer: ReturnType<typeof setTimeout> | undefined

    const clearHighlight = () => {
      editorContainerRef.current?.querySelectorAll('[data-mod-highlight="true"]').forEach((el) => {
        el.removeAttribute("data-mod-highlight")
      })
    }

    const attempt = (retriesLeft: number) => {
      const root = editorContainerRef.current
      if (!root) return
      let matched: HTMLElement[] = []
      for (const selector of modificationSelectors(modificationFocus.kind, modificationFocus.field, modificationFocus.bandIndex)) {
        if (selector === "[data-mod-editor-root]") continue
        const found = Array.from(root.querySelectorAll<HTMLElement>(selector))
        if (found.length > 0) {
          matched = found
          break
        }
      }
      if (matched.length === 0) {
        if (retriesLeft > 0) {
          timer = setTimeout(() => attempt(retriesLeft - 1), 80)
          return
        }
        matched = [root]
      }

      clearHighlight()
      for (const el of matched) el.setAttribute("data-mod-highlight", "true")
      const primary = matched[0]
      const reduceMotion = typeof window !== "undefined" && Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches)
      primary.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "nearest", inline: "center" })
      const focusTarget = (
        primary.matches("button, input, [role='slider']")
          ? primary
          : primary.querySelector<HTMLElement>("button:not(:disabled), input:not(:disabled), [role='slider'][tabindex='0']")
      ) as (HTMLElement & { disabled?: boolean }) | null
      if (focusTarget && !focusTarget.disabled) focusTarget.focus({ preventScroll: true })

      timer = setTimeout(() => {
        for (const el of matched) el.removeAttribute("data-mod-highlight")
      }, 2000)
    }

    // Wait for the Modifications sheet close transition before scrolling/focusing.
    timer = setTimeout(() => attempt(8), 220)
    return () => {
      if (timer) clearTimeout(timer)
      clearHighlight()
    }
  }, [modificationFocus])

  const disabledBySetting = useStudioStore(state => {
    if (state.unverifiedModules) return false
    const source = state.viewingSnapshot?.document ?? state.document
    const id = source?.topology.nodes.find(n => n.id === ui.selectedNodeId)?.config[ui.mode]
    const kind = id && source?.configs[id]?.kind
    return isUnverifiedKind(kind)
  })

  const activeNode = useMemo(() => {
    if (!doc) return null
    return (
      doc.topology.nodes.find((node) => node.id === ui.selectedNodeId) ??
      doc.topology.nodes[0] ??
      null
    )
  }, [doc, ui.selectedNodeId])

  const editableNodes = useMemo(() => {
    if (!doc) return []
    return doc.topology.nodes.filter((node) => isNodeEditable(doc, node, ui.mode))
  }, [doc, ui.mode])

  if (!doc || !activeNode) return null

  const view = resolveNodeConfig(doc, activeNode, ui.mode)
  const editable = view.config !== null
  const eqConfigId = view.kind === "eq" ? view.configId : null
  const vbassConfigId = view.kind === "vbass" ? view.configId : null
  const eqConfig = view.kind === "eq" ? view.config : null
  const baselineView = baseline
    ? resolveBaselineNodeConfig(baseline, activeNode.id, ui.mode, view.configId)
    : ({ kind: "none", configId: null, config: null } as const)
  const baselineEq = baselineView.kind === "eq" ? baselineView.config : null
  const baselineVBass = baselineView.kind === "vbass" ? baselineView.config : null
  const vbassValue =
    view.kind === "vbass" ? (ui.compare === "A" && !isViewingHistory ? (baselineVBass ?? view.config) : view.config) : null
  const readOnly = ui.compare === "A" || isViewingHistory
  const viewConfig = isViewingHistory ? eqConfig : eqConfig && readOnly && baselineEq ? baselineEq : eqConfig
  const eqBypass = editableBypassValue(viewConfig)
  const referenceConfig = isViewingHistory ? baselineEq : readOnly ? eqConfig : baselineEq
  const meta = nodeMetaFor(activeNode)
  const label = nodeLabel(activeNode)
  const shared = isSharedNode(activeNode, doc.modes)
  const nodeDiffs = diffs.filter((diff) => diff.nodeId === activeNode.id)
  const changeRows = nodeDiffs.reduce((sum, diff) => sum + diff.rows.length, 0)
  const hasBaseline = baselineView.kind === view.kind

  return (
    <div ref={editorContainerRef} data-mod-editor-root="true" className="flex min-h-0 flex-1 flex-col bg-background">
      {/* Editor header */}
      <div className="flex h-[42px] shrink-0 items-center justify-between gap-3 border-b border-border bg-[#0a0b0b] px-3">
        <div className="flex min-w-0 items-center gap-2">
          <div
            className={cn(
              "flex size-7 shrink-0 items-center justify-center border",
              editable
                ? "border-[#684579] bg-transparent text-primary"
                : "border-border bg-muted text-muted-foreground"
            )}
          >
            {editable ? (
              <span className="font-mono text-[9px] font-semibold">{isMediaKind(view.kind) ? view.kind.slice(0, 3).toUpperCase() : view.kind === "mdrc" ? "DRC" : view.kind === "dynamic_eq" ? "DEQ" : view.kind === "vbass" ? "VB" : "EQ"}</span>
            ) : (
              <LockIcon className="size-3.5" />
            )}
          </div>
          <div className="flex min-w-0 items-baseline gap-2">
            <span className="truncate text-[13px] font-semibold tracking-tight text-foreground">
              {label}
            </span>
            <span className="hidden truncate text-[9px] text-muted-foreground md:inline">
              {meta.role} · {modeLabel(ui.mode)}
            </span>
          </div>
          <Separator orientation="vertical" className="mx-0.5 h-4" />
          {shared ? (
            <Badge variant="amber">
              <Link2Icon />
              {t("eq.sharedBadge")}
            </Badge>
          ) : null}
          {view.configId && isReferenceValue((readOnly && baseline) || doc, view.configId) && (
            <Badge variant="outline">{t("eq.referenceDefault")}</Badge>
          )}
          {readOnly && !isViewingHistory ? <Badge variant="outline">{t("eq.baselineBadge")}</Badge> : null}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {editable ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={readOnly || !eqConfigId || eqConfig?.bands.length !== LIMITS.maxBands}
              title={t(shared ? "eq.resetFlatShared" : "eq.resetFlatCurrent")}
              onClick={() => eqConfigId && applyConfigEdit(eqConfigId, resetEqToFlat)}
            >
              <AlignVerticalJustifyCenterIcon data-icon="inline-start" />
              {t("eq.resetFlat")}
            </Button>
          ) : null}
          {editable ? (
            <Popover.Root>
              <Popover.Trigger asChild>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={readOnly || !hasBaseline || changeRows === 0}
                >
                  <RotateCcwIcon data-icon="inline-start" />
                  {t("eq.resetInitial")}
                </Button>
              </Popover.Trigger>
              <Popover.Portal>
                <Popover.Content
                  side="bottom"
                  align="end"
                  sideOffset={8}
                  collisionPadding={12}
                  aria-label={t("eq.resetInitial")}
                  tabIndex={-1}
                  className="z-50 w-72 max-w-[calc(100vw-24px)] origin-(--radix-popover-content-transform-origin) space-y-2.5 rounded-md border border-border bg-popover p-3 text-xs text-popover-foreground shadow-lg data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 data-[side=bottom]:slide-in-from-top-2 data-[side=top]:slide-in-from-bottom-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2"
                >
                  <p className="font-semibold">{t("eq.resetInitial")}</p>
                  <p className="text-muted-foreground">
                    {baselineKind === "firmware"
                      ? t("eq.resetInitialTooltip")
                      : t("eq.resetInitialSnapshotTooltip")}
                  </p>
                  <div className="flex justify-end">
                    <Popover.Close asChild>
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => resetNodeToInitial(activeNode.id)}
                      >
                        {t("eq.resetInitialConfirm")}
                      </Button>
                    </Popover.Close>
                  </div>
                </Popover.Content>
              </Popover.Portal>
            </Popover.Root>
          ) : null}
        </div>
      </div>

      {/* Editor body */}
      <HistoryViewGuard>
      {view.kind === "gain" || view.kind === "harmonic" || view.kind === "stereo" || view.kind === "volume" ? (
        <MediaEditor key={view.kind} kind={view.kind} id={view.configId} readOnly={readOnly}
          value={readOnly && !isViewingHistory && baselineView.kind === view.kind ? baselineView.config : view.config} />
      ) : view.kind === "dynamic_eq" || view.kind === "mdrc" ? (
        <DynamicsEditor key={view.kind} id={view.configId} readOnly={readOnly}
          value={readOnly && !isViewingHistory && (baselineView.kind === "dynamic_eq" || baselineView.kind === "mdrc")
            ? baselineView.config : view.config} />
      ) : view.kind === "vbass" ? (
        vbassValue && vbassConfigId ? (
          <VBassEditor configId={vbassConfigId} label={label} readOnly={readOnly} value={vbassValue} />
        ) : (
          <div className="eq-surface flex min-h-0 flex-1 items-center justify-center overflow-y-auto p-5 studio-scroll">
            <Empty className="max-w-lg border-border/80 bg-card/40">
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <LockIcon />
                </EmptyMedia>
                <EmptyTitle>{label}</EmptyTitle>
                <EmptyDescription>{t("eq.noVBassConfig")}</EmptyDescription>
              </EmptyHeader>
            </Empty>
          </div>
        )
      ) : view.kind === "eq" && viewConfig && eqConfigId ? (
        <div className="flex min-h-0 flex-1 flex-col">
          <div data-mod-header="true" className="flex shrink-0 items-center gap-x-3 whitespace-nowrap border-b border-border bg-[#101212] px-3 py-1.5">
            <button
              type="button"
              data-mod-field="is_bypass"
              aria-pressed={eqBypass === 0}
              disabled={readOnly || eqBypass === null}
              onClick={() => toggleModule(eqConfigId)}
              className="flex h-6 items-center gap-1.5 border border-border bg-card px-2 text-[10px] font-medium text-muted-foreground disabled:opacity-50 aria-pressed:border-[#91d7a0] aria-pressed:bg-[#91d7a0] aria-pressed:text-[#111711]"
            >
              <Power size={12} />
              EQ · {eqBypass === null ? t("rail.noBypass") : t(eqBypass ? "vbass.off" : "vbass.on")}
            </button>
          </div>
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <EqGraph
              configId={eqConfigId}
              config={viewConfig}
              baselineConfig={referenceConfig}
              selectedBandIndex={ui.selectedBandIndex}
              readOnly={readOnly}
              showReference={ui.showReference}
            />
            {viewConfig.bands.length ? (
              <div data-band-selector="true" className="shrink-0 border-t border-border/70 bg-[#101212] px-0 py-0">
                <BandSelector config={viewConfig} baselineConfig={isViewingHistory ? baselineEq : readOnly ? viewConfig : baselineEq} selectedBandIndex={ui.selectedBandIndex} />
              </div>
            ) : null}
          </div>
          <BandInspector
            configId={eqConfigId}
            config={viewConfig}
            baselineConfig={readOnly ? viewConfig : baselineEq}
            selectedBandIndex={ui.selectedBandIndex}
            readOnly={readOnly}
          />
        </div>
      ) : (
        <div className="eq-surface flex min-h-0 flex-1 items-center justify-center overflow-y-auto p-5 studio-scroll">
          <Empty className="max-w-lg border-border/80 bg-card/40">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <LockIcon />
              </EmptyMedia>
              <EmptyTitle>{label}</EmptyTitle>
              <EmptyDescription>{t(disabledBySetting ? "settings.unverifiedHint" : "eq.noEditableConfig")}</EmptyDescription>
            </EmptyHeader>
            <EmptyContent className="max-w-lg gap-3">
              <div className="flex w-full flex-col gap-1.5 text-left">
                {doc.modes.map((mode) => (
                  <ConfigRefRow
                    key={mode}
                    label={t("eq.modeConfigRef", { mode: modeLabel(mode) })}
                    configId={activeNode.config[mode]}
                  />
                ))}
              </div>
              {editableNodes.length > 0 ? (
                <div className="flex flex-col items-center gap-1.5 pt-1">
                  <span className="text-[10px] tracking-wide text-muted-foreground">
                    {t("eq.chooseEditableNode")}
                  </span>
                  <div className="flex flex-wrap justify-center gap-1.5">
                    {editableNodes.map((node) => (
                      <Button
                        key={node.id}
                        type="button"
                        variant="outline"
                        size="xs"
                        onClick={() => selectNode(node.id)}
                      >
                        {nodeLabel(node)}
                      </Button>
                    ))}
                  </div>
                </div>
              ) : (
                <p className="text-[11px] text-muted-foreground">{t("eq.noEditableNodes")}</p>
              )}
            </EmptyContent>
          </Empty>
        </div>
      )}
      </HistoryViewGuard>
    </div>
  )
}

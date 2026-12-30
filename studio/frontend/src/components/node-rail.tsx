import { isMediaKind } from "@/lib/media-effects"
import { useEffect, useMemo, useState } from "react"
import { ChevronRightIcon, ChevronsLeftIcon, ChevronsRightIcon, LockIcon, Power } from "lucide-react"

import { TooltipHint } from "@/components/ui/tooltip"
import { useI18n } from "@/i18n"
import { isSharedNode, type NodeDiff } from "@/lib/diff"
import { modeLabel } from "@/lib/types"
import { isNodeEditable, nodeLabel, nodeMetaFor, resolveNodeConfig } from "@/lib/nodes"
import { cn } from "@/lib/utils"
import { useStudioStore, selectDisplayedBaseline, selectDisplayedDocument } from "@/store/studio"
import type { TopologyNode } from "@/lib/types"

interface RailItemProps {
  node: TopologyNode
  editable: boolean
  shared: boolean
  selected: boolean
  modifiedRows: number
  collapsed: boolean
  view?: import("@/lib/nodes").NodeConfigView
  onSelect: () => void
}

function RailItem({ node, editable, shared, selected, modifiedRows, collapsed, view, onSelect }: RailItemProps) {
  const { t } = useI18n()
  const meta = nodeMetaFor(node)
  const protocol = node.protocolName || node.id
  const modifiedTitle = modifiedRows > 0 ? t("rail.modifiedRowsTitle", { count: modifiedRows }) : null
  const hint = modifiedTitle ? `${protocol}\n${modifiedTitle}` : protocol
  const locked = useStudioStore(s => !!s.viewingSnapshot || s.ui.compare === "A" || !!s.pending)
  const toggle = useStudioStore(s => s.toggleModule)
  const configId = view?.configId
  const bypass = view?.config && "is_bypass" in view.config ? view.config.is_bypass : undefined
  const switchable = bypass === 0 || bypass === 1
  const kind = view?.kind
  const shortName = isMediaKind(kind) ? kind.slice(0, 3).toUpperCase()
    : kind === "mdrc" ? "DRC" : kind === "dynamic_eq" ? "DEQ" : kind === "eq" ? "EQ" : "VB"
  return (
    <div className={cn(
      "relative flex h-[42px] w-full shrink-0 items-center border-l-2 transition-colors",
      collapsed && "flex-col justify-center",
      selected ? "border-l-primary bg-[#1b1d1d]" : "border-l-transparent hover:bg-accent/55"
    )}>
      {editable && (
        <TooltipHint content={protocol + " · " + (switchable ? t(bypass ? "vbass.off" : "vbass.on") : t("rail.noBypass"))} side="right">
          <button type="button" aria-label={protocol + " · " + t("dyn.is_bypass")}
            aria-pressed={switchable ? bypass === 0 : undefined} disabled={locked || !switchable}
            onClick={() => configId && toggle(configId)}
            className={cn(
              "flex size-[23px] shrink-0 items-center justify-center bg-transparent text-muted-foreground transition-colors enabled:hover:brightness-125 focus-visible:ring-2 focus-visible:ring-ring/50 disabled:opacity-50",
              !switchable && "disabled:opacity-25",
              "aria-pressed:text-primary",
              !collapsed && "ml-1.5"
            )}>
            <Power className="size-4" strokeWidth={bypass === 0 ? 2.5 : 1.75} />
          </button>
        </TooltipHint>
      )}
      <TooltipHint content={hint} side="right">
        <button
          type="button"
          aria-label={collapsed ? protocol : undefined}
          aria-pressed={selected}
          data-node-protocol={protocol}
          onClick={onSelect}
          className={cn(
            "flex min-w-0 items-center gap-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
            collapsed ? "w-full justify-center" : "h-full flex-1 pr-1.5",
            !collapsed && (editable ? "pl-2" : "pl-1.5"),
            selected ? "text-primary" : "text-muted-foreground"
          )}
        >
          {!editable ? (
            <span className="flex size-[23px] shrink-0 items-center justify-center"><LockIcon className="size-3.5" /></span>
          ) : collapsed ? <span className="w-full text-center font-mono text-[9px] leading-4">{shortName}</span> : null}
          {!collapsed ? <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="flex items-center gap-1.5">
              <span
                className={cn(
                  "truncate text-[12px] leading-tight font-medium",
                  selected ? "text-primary" : "text-foreground/90"
                )}
              >
                {nodeLabel(node)}
              </span>
            </span>
            <span className="flex w-full items-center gap-1 text-[9.5px] leading-tight text-muted-foreground">
              <span className="truncate">{meta.role}</span>
              {editable ? (
                <span
                  className={cn(
                    "ml-auto shrink-0 rounded-sm border px-1 py-px text-[8.5px] leading-none",
                    shared
                      ? "border-primary/30 text-primary/90"
                      : "border-border text-muted-foreground"
                  )}
                >
                  {shared ? t("rail.shared") : t("rail.perMode")}
                </span>
              ) : null}
            </span>
          </span> : null}
          {modifiedTitle ? <span className="pointer-events-none absolute top-1 right-1 size-1.5 rounded-full bg-primary" aria-label={modifiedTitle} /> : null}
        </button>
      </TooltipHint>
    </div>
  )
}

export function NodeRail({ diffs }: { diffs: NodeDiff[] }) {
  const { t } = useI18n()
  const doc = useStudioStore(selectDisplayedDocument)
  const baseline = useStudioStore(selectDisplayedBaseline)
  const ui = useStudioStore((state) => state.ui)
  const selectNode = useStudioStore((state) => state.selectNode)
  const [readOnlyOpen, setReadOnlyOpen] = useState(false)
  const collapsed = useStudioStore((state) => state.ui.nodeRailCollapsed)
  const setCollapsed = useStudioStore((state) => state.setNodeRailCollapsed)
  const railWidth = useStudioStore((state) => state.ui.nodeRailWidth)

  const groups = useMemo(() => {
    if (!doc) return { editable: [] as TopologyNode[], readOnly: [] as TopologyNode[] }
    const editable: TopologyNode[] = []
    const readOnly: TopologyNode[] = []
    for (const node of doc.topology.nodes) {
      if (isNodeEditable(doc, node, ui.mode)) editable.push(node)
      else readOnly.push(node)
    }
    return { editable, readOnly }
  }, [doc, ui.mode])

  const selectedIsReadOnly = useMemo(() => {
    if (!doc || !ui.selectedNodeId) return false
    const node = doc.topology.nodes.find((item) => item.id === ui.selectedNodeId)
    if (!node) return false
    return !isNodeEditable(doc, node, ui.mode)
  }, [doc, ui.mode, ui.selectedNodeId])

  useEffect(() => {
    if (selectedIsReadOnly) setReadOnlyOpen(true)
  }, [selectedIsReadOnly])

  if (!doc) return null
  const display = ui.compare === "A" && baseline ? baseline : doc

  const rowsFor = (nodeId: string) =>
    diffs.reduce((sum, diff) => (diff.nodeId === nodeId ? sum + diff.rows.length : sum), 0)

  return (
    <aside style={{ width: collapsed ? 46 : railWidth }} className="flex shrink-0 flex-col border-r border-border bg-[#0e1010]">
      <div className="flex h-[42px] shrink-0 items-center justify-between border-b border-border/70 px-2">
        {!collapsed ? <span className="text-[9px] font-semibold tracking-[0.16em] text-muted-foreground uppercase">{t("rail.nodes")}</span> : null}
        <TooltipHint content={collapsed ? t("rail.expandChain") : t("rail.collapseChain")} side="right">
          <button type="button" aria-label={collapsed ? t("rail.expandChain") : t("rail.collapseChain")} aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)} className="ml-auto rounded-sm p-1 text-muted-foreground hover:bg-accent hover:text-foreground">{collapsed ? <ChevronsRightIcon className="size-3.5" /> : <ChevronsLeftIcon className="size-3.5" />}</button>
        </TooltipHint>
      </div>

      <div className={cn("studio-scroll flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto", collapsed ? "p-1" : "p-1.5")}>
        {!collapsed ? <>
        <div className="px-1 pt-0.5 pb-1 text-[9.5px] tracking-wide text-muted-foreground/75">
          {modeLabel(ui.mode)}
        </div>
        {groups.editable.length === 0 ? (
          <div className="rounded-md border border-dashed border-border px-2 py-3 text-center text-[10.5px] leading-relaxed text-muted-foreground">
            {t("rail.noEditable")}
          </div>
        ) : (
          groups.editable.map((node) => (
            <RailItem
              key={node.id}
              node={node}
              editable
              shared={isSharedNode(node, doc.modes)}
              selected={node.id === ui.selectedNodeId}
              modifiedRows={rowsFor(node.id)}
              collapsed={collapsed}
              view={resolveNodeConfig(display, node, ui.mode)}
              onSelect={() => selectNode(node.id)}
            />
          ))
        )}

        </> : groups.editable.map((node) => <RailItem key={node.id} node={node} editable shared={isSharedNode(node, doc.modes)} selected={node.id === ui.selectedNodeId} modifiedRows={rowsFor(node.id)} collapsed view={resolveNodeConfig(display, node, ui.mode)} onSelect={() => selectNode(node.id)} />)}
        {collapsed && groups.readOnly.length > 0 ? <div className="mt-1 border-t border-border pt-1"><TooltipHint content={t("rail.readOnlyNodes", { count: groups.readOnly.length })} side="right"><button type="button" aria-label={t("rail.readOnlyNodes", { count: groups.readOnly.length })} aria-expanded={readOnlyOpen} onClick={() => setReadOnlyOpen((open) => !open)} className="flex size-8 items-center justify-center text-muted-foreground hover:bg-accent"><LockIcon className="size-3.5" /></button></TooltipHint>{readOnlyOpen && groups.readOnly.map((node) => <RailItem key={node.id} node={node} editable={false} shared={false} selected={node.id === ui.selectedNodeId} modifiedRows={rowsFor(node.id)} collapsed onSelect={() => selectNode(node.id)} />)}</div> : null}
        {!collapsed && groups.readOnly.length > 0 ? (
          <div className="mt-2 border-t border-border/60 pt-1.5">
            <button
              type="button"
              aria-expanded={readOnlyOpen}
              onClick={() => setReadOnlyOpen((open) => !open)}
              className="flex w-full items-center gap-1 rounded-md px-1 py-1 text-[9.5px] tracking-wide text-muted-foreground/80 outline-none hover:bg-accent/50 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50"
            >
              <ChevronRightIcon
                className={cn("size-3 transition-transform", readOnlyOpen && "rotate-90")}
              />
              {t("rail.readOnlyNodes", { count: groups.readOnly.length })}
            </button>
            {readOnlyOpen ? (
              <div className="mt-0.5 flex flex-col gap-0.5">
                {groups.readOnly.map((node) => (
                  <RailItem
                    key={node.id}
                    node={node}
                    editable={false}
                    shared={false}
                    selected={node.id === ui.selectedNodeId}
                    modifiedRows={rowsFor(node.id)}
                    collapsed={collapsed}
                    onSelect={() => selectNode(node.id)}
                  />
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
      </div>

    </aside>
  )
}

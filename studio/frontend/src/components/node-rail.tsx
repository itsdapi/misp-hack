import { useEffect, useMemo, useState } from "react"
import { ChevronRightIcon, LockIcon, SlidersHorizontalIcon } from "lucide-react"

import { useI18n } from "@/i18n"
import { isSharedNode, type NodeDiff } from "@/lib/diff"
import { modeLabel } from "@/lib/types"
import { isNodeEditable, nodeLabel, nodeMetaFor } from "@/lib/nodes"
import { cn } from "@/lib/utils"
import { useStudioStore, selectDisplayedDocument } from "@/store/studio"
import type { TopologyNode } from "@/lib/types"

interface RailItemProps {
  node: TopologyNode
  editable: boolean
  shared: boolean
  selected: boolean
  modifiedRows: number
  onSelect: () => void
}

function RailItem({ node, editable, shared, selected, modifiedRows, onSelect }: RailItemProps) {
  const { t } = useI18n()
  const meta = nodeMetaFor(node)
  return (
    <button
      type="button"
      aria-pressed={selected}
      title={node.protocolName || node.id}
      onClick={onSelect}
      className={cn(
        "group flex w-full items-start gap-2 rounded-md border px-1.5 py-1.5 text-left transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
        selected
          ? "border-primary/30 bg-primary/10"
          : "border-transparent hover:border-border/70 hover:bg-accent/55"
      )}
    >
      <span
        className={cn(
          "mt-px flex size-6 shrink-0 items-center justify-center rounded",
          selected
            ? "bg-primary/15 text-primary"
            : editable
              ? "bg-secondary text-foreground/75"
              : "bg-muted text-muted-foreground/70"
        )}
      >
        {editable ? (
          <SlidersHorizontalIcon className="size-3" />
        ) : (
          <LockIcon className="size-3" />
        )}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="flex items-center gap-1.5">
          <span
            className={cn(
              "truncate text-[12px] leading-tight font-medium",
              selected ? "text-primary" : "text-foreground/90"
            )}
          >
            {nodeLabel(node)}
          </span>
          {modifiedRows > 0 ? (
            <span
              className="size-1.5 shrink-0 rounded-full bg-primary"
              title={t("rail.modifiedRowsTitle", { count: modifiedRows })}
            />
          ) : null}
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
      </span>
    </button>
  )
}

export function NodeRail({ diffs }: { diffs: NodeDiff[] }) {
  const { t } = useI18n()
  const doc = useStudioStore(selectDisplayedDocument)
  const ui = useStudioStore((state) => state.ui)
  const selectNode = useStudioStore((state) => state.selectNode)
  const [readOnlyOpen, setReadOnlyOpen] = useState(false)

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

  const rowsFor = (nodeId: string) =>
    diffs.reduce((sum, diff) => (diff.nodeId === nodeId ? sum + diff.rows.length : sum), 0)

  return (
    <aside className="flex w-[188px] shrink-0 flex-col border-r border-border bg-card/45">
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-border/70 px-2.5">
        <span className="text-[10px] font-semibold tracking-[0.16em] text-muted-foreground uppercase">
          {t("rail.nodes")}
        </span>
      </div>

      <div className="studio-scroll flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto p-1.5">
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
              onSelect={() => selectNode(node.id)}
            />
          ))
        )}

        {groups.readOnly.length > 0 ? (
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

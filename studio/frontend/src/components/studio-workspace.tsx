import { useMemo, useRef, useState } from "react"

import { EqEditor } from "@/components/eq-editor"
import { NodeRail } from "@/components/node-rail"
import { SignalFlow } from "@/components/signal-flow"
import { useI18n } from "@/i18n"
import { diffDocuments } from "@/lib/diff"
import { cn } from "@/lib/utils"
import { NODE_RAIL_DEFAULT_WIDTH, NODE_RAIL_MAX_WIDTH, NODE_RAIL_MIN_WIDTH, selectDisplayedBaseline, selectDisplayedDocument, useStudioStore } from "@/store/studio"

export function StudioWorkspace() {
  const { t } = useI18n()
  const doc = useStudioStore(selectDisplayedDocument)
  const baseline = useStudioStore(selectDisplayedBaseline)
  const splitRatio = useStudioStore((state) => state.ui.splitRatio)
  const setSplitRatio = useStudioStore((state) => state.setSplitRatio)
  const railWidth = useStudioStore((state) => state.ui.nodeRailWidth)
  const railCollapsed = useStudioStore((state) => state.ui.nodeRailCollapsed)
  const setRailWidth = useStudioStore((state) => state.setNodeRailWidth)
  const containerRef = useRef<HTMLDivElement>(null)
  const flowCollapsed = useStudioStore((state) => state.ui.flowCollapsed)
  const setFlowCollapsed = useStudioStore((state) => state.setFlowCollapsed)
  const [dragging, setDragging] = useState(false)
  const [railDragging, setRailDragging] = useState(false)
  const railDragStart = useRef<{ x: number; width: number } | null>(null)

  const diffs = useMemo(() => {
    if (!doc || !baseline) return []
    return diffDocuments(baseline, doc)
  }, [doc, baseline])

  if (!doc || !baseline) return null

  const updateFromPointer = (clientY: number) => {
    const rect = containerRef.current?.getBoundingClientRect()
    if (!rect || rect.height <= 0) return
    setSplitRatio((clientY - rect.top) / rect.height)
  }
  const updateRailFromPointer = (clientX: number) => {
    if (!railDragStart.current) return
    setRailWidth(railDragStart.current.width + clientX - railDragStart.current.x)
  }

  return (
    <div ref={containerRef} className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <div className="flex min-h-0 flex-1 overflow-hidden">
      <NodeRail diffs={diffs} />
      {!railCollapsed ? <div
        role="separator"
        aria-orientation="vertical"
        aria-label={t("workspace.railSplitterAria")}
        aria-valuemin={NODE_RAIL_MIN_WIDTH}
        aria-valuemax={NODE_RAIL_MAX_WIDTH}
        aria-valuenow={Math.round(railWidth)}
        tabIndex={0}
        onPointerDown={(event) => {
          if (event.button !== 0) return
          event.preventDefault()
          try { event.currentTarget.setPointerCapture(event.pointerId) } catch { /* best effort */ }
          railDragStart.current = { x: event.clientX, width: railWidth }
          setRailDragging(true)
        }}
        onPointerMove={(event) => { if (railDragging) updateRailFromPointer(event.clientX) }}
        onPointerUp={(event) => { setRailDragging(false); railDragStart.current = null; setRailWidth(railWidth, true); try { event.currentTarget.releasePointerCapture(event.pointerId) } catch { /* ignore */ } }}
        onPointerCancel={() => { setRailDragging(false); railDragStart.current = null; setRailWidth(railWidth, true) }}
        onDoubleClick={() => setRailWidth(NODE_RAIL_DEFAULT_WIDTH, true)}
        onKeyDown={(event) => {
          if (event.key === "ArrowLeft") { event.preventDefault(); setRailWidth(railWidth - 8, true) }
          else if (event.key === "ArrowRight") { event.preventDefault(); setRailWidth(railWidth + 8, true) }
          else if (event.key === "Home") { event.preventDefault(); setRailWidth(NODE_RAIL_MIN_WIDTH, true) }
          else if (event.key === "End") { event.preventDefault(); setRailWidth(NODE_RAIL_MAX_WIDTH, true) }
        }}
        className={cn("group relative z-10 w-1.5 shrink-0 cursor-col-resize touch-none bg-border/80 transition-colors outline-none hover:bg-primary/50 focus-visible:bg-primary/60", railDragging && "bg-primary/70")}
      ><span className={cn("pointer-events-none absolute top-1/2 left-1/2 h-12 w-1 -translate-x-1/2 -translate-y-1/2 bg-muted-foreground/35 transition-colors group-hover:bg-primary group-focus-visible:bg-primary", railDragging && "bg-primary")} /></div> : null}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
      <section
        aria-label={t("workspace.editorAria")}
        className="flex min-h-0 shrink-0 overflow-hidden"
        style={{ flex: flowCollapsed ? "1 1 0%" : `0 0 ${splitRatio * 100}%` }}
      >
        <EqEditor diffs={diffs} />
      </section>

      {!flowCollapsed && <div
        role="separator"
        aria-orientation="horizontal"
        aria-label={t("workspace.splitterAria")}
        aria-valuemin={30}
        aria-valuemax={80}
        aria-valuenow={Math.round(splitRatio * 100)}
        tabIndex={0}
        onPointerDown={(event) => {
          if (event.button !== 0) return
          event.preventDefault()
          try {
            event.currentTarget.setPointerCapture(event.pointerId)
          } catch {
            // best effort
          }
          setDragging(true)
          updateFromPointer(event.clientY)
        }}
        onPointerMove={(event) => {
          if (!dragging) return
          updateFromPointer(event.clientY)
        }}
        onPointerUp={(event) => {
          setDragging(false)
          setSplitRatio(splitRatio, true)
          try {
            event.currentTarget.releasePointerCapture(event.pointerId)
          } catch {
            // ignore
          }
        }}
        onPointerCancel={() => { setDragging(false); setSplitRatio(splitRatio, true) }}
        onDoubleClick={() => setSplitRatio(0.65, true)}
        onKeyDown={(event) => {
          if (event.key === "ArrowUp") {
            event.preventDefault()
            setSplitRatio(splitRatio - 0.02, true)
          } else if (event.key === "ArrowDown") {
            event.preventDefault()
            setSplitRatio(splitRatio + 0.02, true)
          } else if (event.key === "Home") {
            event.preventDefault()
            setSplitRatio(0.65, true)
          }
        }}
        className={cn(
          "group relative h-1.5 shrink-0 cursor-row-resize touch-none bg-border/80 transition-colors outline-none",
          "hover:bg-primary/50 focus-visible:bg-primary/60",
          dragging && "bg-primary/70"
        )}
      >
        <span
          className={cn(
            "pointer-events-none absolute top-1/2 left-1/2 h-1 w-12 -translate-x-1/2 -translate-y-1/2 rounded-full bg-muted-foreground/35 transition-colors",
            "group-hover:bg-primary group-focus-visible:bg-primary",
            dragging && "bg-primary"
          )}
        />
      </div>}

      <section
        aria-label={t("workspace.flowAria")}
        className={cn("flex min-h-0 flex-col overflow-hidden", flowCollapsed ? "flex-none border-t border-border" : "flex-1")}
      >
        <SignalFlow diffs={diffs} collapsed={flowCollapsed} onToggle={() => setFlowCollapsed(!flowCollapsed)} />
      </section>
      </div>
      </div>
    </div>
  )
}

import { useMemo, useRef, useState } from "react"

import { EqEditor } from "@/components/eq-editor"
import { NodeRail } from "@/components/node-rail"
import { SignalFlow } from "@/components/signal-flow"
import { useI18n } from "@/i18n"
import { diffDocuments } from "@/lib/diff"
import { cn } from "@/lib/utils"
import { selectDisplayedBaseline, selectDisplayedDocument, useStudioStore } from "@/store/studio"

export function StudioWorkspace() {
  const { t } = useI18n()
  const doc = useStudioStore(selectDisplayedDocument)
  const baseline = useStudioStore(selectDisplayedBaseline)
  const splitRatio = useStudioStore((state) => state.ui.splitRatio)
  const setSplitRatio = useStudioStore((state) => state.setSplitRatio)
  const containerRef = useRef<HTMLDivElement>(null)
  const [dragging, setDragging] = useState(false)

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

  return (
    <div ref={containerRef} className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <section
        aria-label={t("workspace.editorAria")}
        className="flex min-h-0 shrink-0 overflow-hidden"
        style={{ flexBasis: `${splitRatio * 100}%` }}
      >
        <NodeRail diffs={diffs} />
        <EqEditor diffs={diffs} />
      </section>

      <div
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
          try {
            event.currentTarget.releasePointerCapture(event.pointerId)
          } catch {
            // ignore
          }
        }}
        onPointerCancel={() => setDragging(false)}
        onDoubleClick={() => setSplitRatio(0.65)}
        onKeyDown={(event) => {
          if (event.key === "ArrowUp") {
            event.preventDefault()
            setSplitRatio(splitRatio - 0.02)
          } else if (event.key === "ArrowDown") {
            event.preventDefault()
            setSplitRatio(splitRatio + 0.02)
          } else if (event.key === "Home") {
            event.preventDefault()
            setSplitRatio(0.65)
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
      </div>

      <section aria-label={t("workspace.flowAria")} className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <SignalFlow diffs={diffs} />
      </section>
    </div>
  )
}

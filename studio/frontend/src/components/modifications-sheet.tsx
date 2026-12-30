import { useMemo } from "react"
import { ArrowRightIcon, CheckCircle2Icon, RotateCcwIcon } from "lucide-react"
import { Popover } from "radix-ui"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { TooltipHint } from "@/components/ui/tooltip"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { useI18n } from "@/i18n"
import { diffDocuments, totalChangeRows, type ChangeField, type NodeDiff } from "@/lib/diff"
import { filterTypeInfo } from "@/lib/eq"
import { formatFreq, formatGain, formatQ } from "@/lib/format"
import { baselineLabel, modeLabel } from "@/lib/types"
import { cn } from "@/lib/utils"
import { useStudioStore } from "@/store/studio"

type TFunction = ReturnType<typeof useI18n>["t"]

function fieldLabel(t: TFunction, field: ChangeField, bandIndex: number | null) {
  if (field.startsWith("dyn.")) {
    const parts = field.split(".")
    if (parts[1].startsWith("level_")) return t("media.level", { n: parts[1].slice(6) })
    const label = t(`dyn.${parts.at(-1)}` as import("@/i18n").MessageKey)
    return [bandIndex === null ? "" : t("dyn.band", { n: bandIndex + 1 }),
      parts[1] === "thresholds" ? t("dyn.point", { n: Number(parts[2]) + 1 }) : "", label].filter(Boolean).join(" · ")
  }
  if (field === "is_bypass") return t("field.is_bypass")
  if (field === "keep_low_freq") return t("field.keep_low_freq")
  if (field === "ratio") return t("field.ratio")
  if (field === "boost") return t("field.boost")
  if (field === "fc") return t("field.fc")
  if (field === "global_gain") return t("field.global_gain")
  if (field === "band_count") return t("field.band_count")
  const names: Record<string, string> = {
    freq: t("field.freq"),
    gain_db: t("field.gain_db"),
    q: t("field.q"),
    iir_type: t("field.iir_type"),
  }
  return t("mods.bandField", {
    band: String((bandIndex ?? 0) + 1).padStart(2, "0"),
    field: names[field] ?? field,
  })
}

function formatValue(t: TFunction, field: ChangeField, value: number | null) {
  if (value === null) return "—"
  if (field === "is_bypass" || field === "dyn.is_bypass" || field === "dyn.bypass") return value ? t("mods.valueOff") : t("mods.valueOn")
  if (field === "dyn.reverse_phase" || field === "keep_low_freq") return value ? t("mods.valueOn") : t("mods.valueOff")
  if (field === "ratio") return `${value}%`
  if (field === "boost") return `${value > 0 ? "+" : ""}${value} dB`
  if (field === "fc") return `${value} Hz`
  if (field === "global_gain" || field === "gain_db") return formatGain(value, 1)
  if (field === "freq") return formatFreq(value)
  if (field === "q") return formatQ(value)
  if (field === "iir_type") return `${value} · ${filterTypeInfo(value).label}`
  return String(value)
}

function DiffGroup({ diff }: { diff: NodeDiff }) {
  const { t } = useI18n()
  const revealModification = useStudioStore((state) => state.revealModification)
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center gap-1.5">
        <code className="rounded-sm bg-background/70 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
          {diff.configId}
        </code>
        {diff.modes.map((mode) => (
          <Badge key={mode} variant={diff.modes.length > 1 ? "amber" : "outline"} className="text-[9px]">
            {modeLabel(mode)}
          </Badge>
        ))}
        {diff.modes.length > 1 ? (
          <span className="text-[9.5px] text-primary/90">{t("mods.sharedImpact")}</span>
        ) : null}
      </div>
      <div className="flex flex-col gap-1 rounded-md border border-border/70 bg-background/35 px-2 py-1.5">
        {diff.rows.map((row) => (
          <button
            key={row.key}
            type="button"
            title={t("mods.clickToJump")}
            onClick={() =>
              revealModification({
                nodeId: diff.nodeId,
                configId: diff.configId,
                modes: diff.modes,
                field: row.field,
                bandIndex: row.bandIndex,
              })
            }
            className="group -mx-1.5 grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-0.5 rounded px-1.5 py-1 text-left text-[11px] transition-colors hover:bg-accent/70 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
          >
            <span className="truncate text-muted-foreground transition-colors group-hover:text-foreground">{fieldLabel(t, row.field, row.bandIndex)}</span>
            <span className="flex items-center gap-1.5 text-right tabular-nums">
              <span className="text-muted-foreground/85">{formatValue(t, row.field, row.before)}</span>
              <ArrowRightIcon className="size-2.5 shrink-0 text-muted-foreground/60" />
              <span className="font-medium text-foreground">{formatValue(t, row.field, row.after)}</span>
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}

export function ModificationsSheet() {
  const { t } = useI18n()
  const open = useStudioStore((state) => state.ui.modSheetOpen)
  const doc = useStudioStore((state) => state.document)
  const baseline = useStudioStore((state) => state.baseline)
  const baselineKind = useStudioStore((state) => state.baselineKind)
  const setModSheetOpen = useStudioStore((state) => state.setModSheetOpen)
  const resetAllToBaseline = useStudioStore((state) => state.resetAllToBaseline)

  const diffs = useMemo(() => {
    if (!doc || !baseline) return []
    return diffDocuments(baseline, doc)
  }, [doc, baseline])

  const grouped = useMemo(() => {
    const map = new Map<string, NodeDiff[]>()
    for (const diff of diffs) {
      const list = map.get(diff.nodeId)
      if (list) list.push(diff)
      else map.set(diff.nodeId, [diff])
    }
    return [...map.entries()]
  }, [diffs])

  const total = totalChangeRows(diffs)
  const baselineText = baselineKind ? baselineLabel(baselineKind) : "—"

  return (
    <Sheet open={open} onOpenChange={setModSheetOpen}>
      <SheetContent side="right" className="w-full gap-0 p-0 sm:max-w-[460px]">
        <SheetHeader>
          <SheetTitle>{t("mods.title")}</SheetTitle>
          <SheetDescription>{t("mods.baseline", { baseline: baselineText })}</SheetDescription>
        </SheetHeader>

        <div className="studio-scroll flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
          {total === 0 || grouped.length === 0 ? (
            <Empty className="my-auto border-border/70">
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <CheckCircle2Icon />
                </EmptyMedia>
                <EmptyTitle>{t("mods.emptyTitle")}</EmptyTitle>
                <EmptyDescription>{t("mods.emptyDesc")}</EmptyDescription>
              </EmptyHeader>
            </Empty>
          ) : (
            <>
            <p className="text-[10.5px] text-muted-foreground">{t("mods.clickToJumpHint")}</p>
            {grouped.map(([nodeId, nodeDiffs]) => {
              const modes = [...new Set(nodeDiffs.flatMap((diff) => diff.modes))]
              const rows = nodeDiffs.reduce((sum, diff) => sum + diff.rows.length, 0)
              return (
                <section
                  key={nodeId}
                  className="flex flex-col gap-2.5 rounded-lg border border-border bg-muted/20 p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-1.5">
                      <span className="truncate text-xs font-semibold text-foreground">{nodeId}</span>
                      <Badge variant="outline" className="text-[9px]">
                        {nodeDiffs[0]?.nodeType}
                      </Badge>
                    </div>
                    <span
                      className={cn(
                        "shrink-0 text-[10.5px] font-medium tabular-nums",
                        rows > 0 ? "text-primary" : "text-muted-foreground"
                      )}
                    >
                      {t("mods.rowsCount", { count: rows })}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1 text-[10px] text-muted-foreground">
                    <span>{t("mods.affectedModes")}</span>
                    {modes.map((mode) => (
                      <Badge key={mode} variant="secondary" className="text-[9px]">
                        {modeLabel(mode)}
                      </Badge>
                    ))}
                  </div>
                  <div className="flex flex-col gap-2.5">
                    {nodeDiffs.map((diff) => (
                      <DiffGroup key={diff.configId} diff={diff} />
                    ))}
                  </div>
                </section>
              )
            })}
            </>
          )}
        </div>

        <SheetFooter className="flex-row items-center justify-between gap-2">
          <span className="text-[10.5px] text-muted-foreground tabular-nums">{t("mods.totalCount", { count: total })}</span>
          <Popover.Root>
            <TooltipHint content={t("mods.resetAllTitle")} disabled={total === 0}>
              <Popover.Trigger asChild>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={total === 0}
                >
                  <RotateCcwIcon data-icon="inline-start" />
                  {t("mods.resetAll")}
                </Button>
              </Popover.Trigger>
            </TooltipHint>
            <Popover.Portal>
              <Popover.Content
                side="top"
                align="end"
                sideOffset={8}
                collisionPadding={12}
                aria-label={t("mods.resetAll")}
                tabIndex={-1}
                className="z-50 w-72 max-w-[calc(100vw-24px)] origin-(--radix-popover-content-transform-origin) space-y-2.5 rounded-md border border-border bg-popover p-3 text-xs text-popover-foreground shadow-lg data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 data-[side=bottom]:slide-in-from-top-2 data-[side=top]:slide-in-from-bottom-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2"
              >
                <p className="font-semibold">{t("mods.resetAll")}</p>
                <p className="text-muted-foreground">{t("mods.resetAllTitle")}</p>
                <div className="flex justify-end">
                  <Popover.Close asChild>
                    <Button type="button" size="sm" onClick={() => resetAllToBaseline()}>
                      {t("mods.resetAllConfirm")}
                    </Button>
                  </Popover.Close>
                </div>
              </Popover.Content>
            </Popover.Portal>
          </Popover.Root>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  )
}

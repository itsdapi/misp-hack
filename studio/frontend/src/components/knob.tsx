import * as React from "react"
import { useEffect, useMemo, useRef, useState } from "react"

import { cn, clamp } from "@/lib/utils"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { useI18n } from "@/i18n"

const START_DEG = -135
const END_DEG = 135
const SWEEP_DEG = END_DEG - START_DEG

function polar(cx: number, cy: number, radius: number, deg: number) {
  const rad = (deg * Math.PI) / 180
  return { x: cx + radius * Math.sin(rad), y: cy - radius * Math.cos(rad) }
}

function arcPath(cx: number, cy: number, radius: number, fromDeg: number, toDeg: number) {
  const start = Math.min(fromDeg, toDeg)
  const end = Math.max(fromDeg, toDeg)
  const p0 = polar(cx, cy, radius, start)
  const p1 = polar(cx, cy, radius, end)
  const largeArc = end - start > 180 ? 1 : 0
  return `M ${p0.x.toFixed(2)} ${p0.y.toFixed(2)} A ${radius} ${radius} 0 ${largeArc} 1 ${p1.x.toFixed(2)} ${p1.y.toFixed(2)}`
}

function decimalsForStep(step: number) {
  if (step >= 1) return 0
  return Math.min(4, Math.max(0, Math.ceil(-Math.log10(step) - 1e-9)))
}

function snapToStep(value: number, min: number, max: number, step: number) {
  const clamped = clamp(value, min, max)
  if (step >= 1) return Math.round(clamped / step) * step
  const decimals = decimalsForStep(step)
  return Number((Math.round(clamped / step) * step).toFixed(decimals))
}

export interface KnobProps {
  label: string
  value: number
  min: number
  max: number
  step: number
  log?: boolean
  bipolar?: boolean
  unit?: string
  format: (value: number) => string
  defaultValue: number
  disabled?: boolean
  modified?: boolean
  size?: number
  onBegin: () => void
  onLive: (value: number) => void
  onEnd: () => void
  onReset: () => void
  title?: string
  ariaLabel?: string
}

export function Knob({
  label,
  value,
  min,
  max,
  step,
  log = false,
  bipolar = false,
  unit,
  format,
  defaultValue,
  disabled = false,
  modified = false,
  size = 58,
  onBegin,
  onLive,
  onEnd,
  onReset,
  title,
  ariaLabel,
}: KnobProps) {
  const { t } = useI18n()
  const [dragging, setDragging] = useState(false)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState("")
  const inputRef = useRef<HTMLInputElement>(null)
  const editingRef = useRef(false)
  const dragRef = useRef<{
    startY: number
    startNorm: number
    moved: boolean
    lastValue: number
  } | null>(null)

  const safeValue = Number.isFinite(value) ? value : defaultValue
  const norm = useMemo(() => {
    if (log && min > 0 && max > min) {
      return clamp(Math.log(clamp(safeValue, min, max) / min) / Math.log(max / min), 0, 1)
    }
    return clamp((clamp(safeValue, min, max) - min) / (max - min), 0, 1)
  }, [safeValue, min, max, log])

  const fromNorm = (n: number) => {
    const clamped = clamp(n, 0, 1)
    if (log && min > 0) return snapToStep(min * Math.pow(max / min, clamped), min, max, step)
    return snapToStep(min + clamped * (max - min), min, max, step)
  }

  const angle = START_DEG + norm * SWEEP_DEG

  useEffect(() => {
    if (!editing) return
    const input = inputRef.current
    if (!input) return
    input.focus()
    input.select()
  }, [editing])

  const beginEdit = () => {
    if (disabled) return
    setDraft(String(Number(safeValue.toFixed(4))))
    editingRef.current = true
    setEditing(true)
  }

  const cancelEdit = () => {
    editingRef.current = false
    setEditing(false)
  }

  const commitEdit = () => {
    if (!editingRef.current) return
    editingRef.current = false
    const parsed = Number(draft.trim().replace(",", ".").replace("−", "-"))
    setEditing(false)
    if (!Number.isFinite(parsed)) return
    const next = snapToStep(parsed, min, max, step)
    if (Math.abs(next - safeValue) < 1e-12) return
    onBegin()
    onLive(next)
    onEnd()
  }

  const handlePointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (disabled || editing || event.button !== 0) return
    event.preventDefault()
    event.currentTarget.focus({ preventScroll: true })
    try {
      event.currentTarget.setPointerCapture(event.pointerId)
    } catch {
      // pointer capture is best-effort
    }
    dragRef.current = {
      startY: event.clientY,
      startNorm: norm,
      moved: false,
      lastValue: safeValue,
    }
  }

  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current
    if (!drag) return
    const fine = event.shiftKey ? 0.25 : 1
    const deltaNorm = ((drag.startY - event.clientY) / 170) * fine
    const next = fromNorm(clamp(drag.startNorm + deltaNorm, 0, 1))
    if (Math.abs(next - drag.lastValue) < 1e-12) return
    if (!drag.moved) {
      drag.moved = true
      setDragging(true)
      onBegin()
    }
    drag.lastValue = next
    onLive(next)
  }

  const finishDrag = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current
    if (!drag) return
    dragRef.current = null
    setDragging(false)
    try {
      event.currentTarget.releasePointerCapture(event.pointerId)
    } catch {
      // ignore
    }
    if (drag.moved) onEnd()
  }

  const handleKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (disabled) return
    let next: number | null = null
    const fine = event.shiftKey ? 0.1 : 1
    if (event.key === "ArrowUp" || event.key === "ArrowRight") {
      next = log ? fromNorm(norm + 0.02 * fine) : snapToStep(safeValue + step * fine, min, max, step)
    } else if (event.key === "ArrowDown" || event.key === "ArrowLeft") {
      next = log ? fromNorm(norm - 0.02 * fine) : snapToStep(safeValue - step * fine, min, max, step)
    } else if (event.key === "PageUp") {
      next = fromNorm(norm + 0.08)
    } else if (event.key === "PageDown") {
      next = fromNorm(norm - 0.08)
    } else if (event.key === "Home") {
      next = snapToStep(min, min, max, step)
    } else if (event.key === "End") {
      next = snapToStep(max, min, max, step)
    } else if (event.key === "Enter") {
      event.preventDefault()
      beginEdit()
      return
    }
    if (next === null) return
    event.preventDefault()
    if (Math.abs(next - safeValue) < 1e-12) return
    onBegin()
    onLive(next)
    onEnd()
  }

  const activeFrom = bipolar ? 0 : START_DEG
  const showActiveArc = Math.abs(angle - activeFrom) > 0.4
  const ticks = [-135, -108, -81, -54, -27, 0, 27, 54, 81, 108, 135]

  return (
    <div className={cn("flex min-w-0 flex-col items-center gap-0.5", disabled && "opacity-50")}>
      <Tooltip>
        <TooltipTrigger asChild>
          <div
            role="slider"
            tabIndex={disabled ? -1 : 0}
            aria-label={ariaLabel ?? label}
            aria-valuemin={min}
            aria-valuemax={max}
            aria-valuenow={safeValue}
            aria-valuetext={`${format(safeValue)}${unit ? ` ${unit}` : ""}`}
            aria-disabled={disabled || undefined}
            className={cn(
              "relative touch-none rounded-full outline-none select-none focus-visible:ring-2 focus-visible:ring-ring/60",
              disabled ? "cursor-not-allowed" : dragging ? "cursor-grabbing" : "cursor-ns-resize"
            )}
            style={{ width: size, height: size }}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={finishDrag}
            onPointerCancel={finishDrag}
            onDoubleClick={(event) => {
              if (disabled) return
              event.preventDefault()
              onReset()
            }}
            onKeyDown={handleKeyDown}
          >
            <svg
              viewBox="0 0 72 72"
              className="size-full overflow-visible"
              aria-hidden="true"
            >
              {ticks.map((tickDeg) => {
                const major = tickDeg === -135 || tickDeg === 0 || tickDeg === 135
                const p0 = polar(36, 36, major ? 30.5 : 31.5, tickDeg)
                const p1 = polar(36, 36, major ? 34 : 33.2, tickDeg)
                return (
                  <line
                    key={tickDeg}
                    x1={p0.x}
                    y1={p0.y}
                    x2={p1.x}
                    y2={p1.y}
                    stroke="var(--border)"
                    strokeWidth={major ? 1.2 : 0.9}
                    strokeLinecap="round"
                  />
                )
              })}
              <path
                d={arcPath(36, 36, 25, START_DEG, END_DEG)}
                fill="none"
                stroke="var(--border)"
                strokeWidth={4}
                strokeLinecap="round"
              />
              {showActiveArc && (
                <path
                  d={arcPath(36, 36, 25, activeFrom, angle)}
                  fill="none"
                  stroke="var(--primary)"
                  strokeWidth={4}
                  strokeLinecap="round"
                />
              )}
              <circle cx={36} cy={36} r={16.5} fill="var(--muted)" stroke="var(--border)" strokeWidth={1} />
              <circle cx={36} cy={36} r={11.5} fill="none" stroke="var(--border)" strokeOpacity={0.55} strokeWidth={0.8} />
              <line
                x1={polar(36, 36, 4, angle).x}
                y1={polar(36, 36, 4, angle).y}
                x2={polar(36, 36, 14.5, angle).x}
                y2={polar(36, 36, 14.5, angle).y}
                stroke={disabled ? "var(--muted-foreground)" : "var(--primary)"}
                strokeWidth={2.2}
                strokeLinecap="round"
              />
            </svg>
          </div>
        </TooltipTrigger>
        <TooltipContent side="top" className="text-center">
          <div className="font-medium text-foreground">{label}</div>
          <div>{title ?? t("knob.dragHint")}</div>
        </TooltipContent>
      </Tooltip>

      <div className="flex h-5 min-w-0 items-center justify-center">
        {editing ? (
          <input
            ref={inputRef}
            value={draft}
            inputMode="decimal"
            aria-label={t("knob.editValueAria", { label })}
            className="h-5 w-[62px] rounded-sm border border-ring bg-background px-1 text-center font-mono text-[11px] font-medium tabular-nums text-foreground ring-2 ring-ring/25 outline-none"
            onChange={(event) => setDraft(event.target.value)}
            onBlur={commitEdit}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault()
                commitEdit()
              } else if (event.key === "Escape") {
                event.preventDefault()
                cancelEdit()
              }
              event.stopPropagation()
            }}
            onDoubleClick={(event) => event.stopPropagation()}
          />
        ) : (
          <button
            type="button"
            tabIndex={-1}
            disabled={disabled}
            title={t("knob.doubleClickEdit")}
            className={cn(
              "inline-flex h-5 items-center gap-1 rounded-sm px-1.5 text-[11px] font-semibold tabular-nums transition-colors outline-none",
              "text-foreground hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring/50",
              disabled && "pointer-events-none"
            )}
            onDoubleClick={(event) => {
              event.stopPropagation()
              beginEdit()
            }}
            onClick={(event) => event.stopPropagation()}
          >
            <span>{format(safeValue)}</span>
            {unit ? <span className="text-[9px] font-medium text-muted-foreground">{unit}</span> : null}
          </button>
        )}
      </div>

      <div className="flex items-center gap-1 text-[10px] leading-none font-medium tracking-wide text-muted-foreground">
        <span>{label}</span>
        {modified ? (
          <span className="size-1.5 rounded-full bg-primary" aria-label={t("knob.modifiedAria")} />
        ) : null}
      </div>
    </div>
  )
}

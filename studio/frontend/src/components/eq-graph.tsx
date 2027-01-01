import { useCallback, useEffect, useId, useMemo, useRef } from "react"
import { EyeIcon, EyeOffIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  GRAPH_DB_MAX,
  GRAPH_DB_MIN,
  GRAPH_F_MAX,
  GRAPH_F_MIN,
  bandResponseDb,
  compositeResponseDb,
  SAMPLE_RATE,
  dbToNorm,
  filterTypeInfo,
  freqToNorm,
  hasResponseModel,
  logFrequencies,
  quantizeFreq,
  quantizeGain,
  quantizeOrder,
  quantizeQ,
  UI_RANGES,
} from "@/lib/eq"
import { useI18n } from "@/i18n"
import { formatFreqShort, formatSigned } from "@/lib/format"
import type { Band, EqConfig } from "@/lib/types"
import { clamp, cn } from "@/lib/utils"
import { useElementSize } from "@/hooks/use-element-size"
import { useStudioStore } from "@/store/studio"

const MARGIN = { top: 16, right: 16, bottom: 36, left: 46 }

const FREQ_MAJOR = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]
const FREQ_MINOR = [30, 40, 60, 70, 80, 90, 300, 400, 600, 700, 800, 900, 3000, 4000, 6000, 7000, 8000, 9000]
const DB_LINES = [-24, -18, -12, -6, 0, 6, 12, 18, 24]
const DB_LABELS = [-24, -12, 0, 12, 24]

interface DragState {
  bandIndex: number
  startX: number
  startY: number
  startFreq: number
  startGain: number
  /** 0 = gain ignored (HP/LP), 1 = Bell/order, 2 = shelf (handle sits at half gain). */
  gainDragScale: number
  gainIsOrder: boolean
  plotW: number
  plotH: number
  moved: boolean
}

function bandHandleDb(band: Band) {
  if (!hasResponseModel(band)) return band.gain_db
  const [db] = bandResponseDb(band, [band.freq])
  return Number.isFinite(db) ? db : band.gain_db
}

export interface EqGraphProps {
  configId: string
  config: EqConfig
  baselineConfig: EqConfig | null
  selectedBandIndex: number
  readOnly: boolean
  showReference: boolean
}

export function EqGraph({
  configId,
  config,
  baselineConfig,
  selectedBandIndex,
  readOnly,
  showReference,
}: EqGraphProps) {
  const { t } = useI18n()
  const showEqBandLabel = useStudioStore((state) => state.showEqBandLabel)
  const [measureRef, size] = useElementSize<HTMLDivElement>()
  const graphRef = useRef<HTMLDivElement | null>(null)
  const attachRef = useCallback(
    (node: HTMLDivElement | null) => {
      graphRef.current = node
      measureRef(node)
    },
    [measureRef]
  )
  const dragRef = useRef<DragState | null>(null)
  const wheelTimer = useRef<number | null>(null)
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, "")

  const width = Math.max(1, Math.floor(size.width || 800))
  const height = Math.max(1, Math.floor(size.height || 240))
  const plotW = Math.max(48, width - MARGIN.left - MARGIN.right)
  const plotH = Math.max(48, height - MARGIN.top - MARGIN.bottom)

  const freqs = useMemo(() => logFrequencies(420), [])
  const xForFreq = (freq: number) => MARGIN.left + freqToNorm(freq) * plotW
  const yForDb = (db: number) => MARGIN.top + (1 - dbToNorm(db)) * plotH

  const currentDb = useMemo(
    () => compositeResponseDb(config, freqs, SAMPLE_RATE),
    [config, freqs]
  )
  const baselineDb = useMemo(
    () => (baselineConfig ? compositeResponseDb(baselineConfig, freqs, SAMPLE_RATE) : null),
    [baselineConfig, freqs]
  )
  const selectedBand = config.bands[selectedBandIndex] ?? null
  const selectedBandDb = useMemo(() => {
    if (!selectedBand || !hasResponseModel(selectedBand)) return null
    return bandResponseDb(selectedBand, freqs)
  }, [selectedBand, freqs])

  const buildLine = (values: number[]) => {
    let d = ""
    for (let i = 0; i < values.length; i++) {
      const x = xForFreq(freqs[i]).toFixed(1)
      const y = yForDb(values[i]).toFixed(1)
      d += `${i === 0 ? "M" : "L"}${x} ${y}`
    }
    return d
  }

  const currentLine = useMemo(
    () => buildLine(currentDb),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [currentDb, plotW, plotH]
  )
  const baselineLine = useMemo(
    () => (baselineDb ? buildLine(baselineDb) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [baselineDb, plotW, plotH]
  )
  const selectedLine = useMemo(
    () => (selectedBandDb ? buildLine(selectedBandDb) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [selectedBandDb, plotW, plotH]
  )
  const areaPath = useMemo(() => {
    const zeroY = yForDb(0).toFixed(1)
    const firstX = xForFreq(freqs[0]).toFixed(1)
    const lastX = xForFreq(freqs[freqs.length - 1]).toFixed(1)
    return `${currentLine}L${lastX} ${zeroY}L${firstX} ${zeroY}Z`
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentLine, plotW, plotH])

  /* ---------- wheel over band handle: adjust Q (scrubbed on a debounce) ---------- */
  useEffect(() => {
    const node = graphRef.current
    if (!node) return
    const onWheel = (event: WheelEvent) => {
      const target = event.target as Element | null
      const handle = target?.closest?.("[data-band-index]")
      if (!handle) return
      event.preventDefault()
      if (readOnly) return
      const bandIndex = Number(handle.getAttribute("data-band-index"))
      const store = useStudioStore.getState()
      const activeEntry = store.document?.configs[configId]
      const band = activeEntry?.kind === "eq" ? activeEntry.value.bands[bandIndex] : undefined
      if (!band) return
      // Advanced HP/LP ignore Q; preserve its raw stored value.
      if (!filterTypeInfo(band.iir_type).usesQ) return
      const factor = Math.exp(-event.deltaY * 0.0014)
      const nextQ = quantizeQ(band.q * factor)
      if (Math.abs(nextQ - band.q) < 1e-12) return
      store.selectBand(bandIndex)
      store.beginEdit()
      store.liveUpdateConfig(configId, (draft) => {
        const targetBand = draft.bands[bandIndex]
        if (targetBand) targetBand.q = nextQ
      })
      if (wheelTimer.current !== null) window.clearTimeout(wheelTimer.current)
      wheelTimer.current = window.setTimeout(() => {
        wheelTimer.current = null
        useStudioStore.getState().commitEdit()
      }, 420)
    }
    node.addEventListener("wheel", onWheel, { passive: false })
    return () => {
      node.removeEventListener("wheel", onWheel)
      if (wheelTimer.current !== null) {
        window.clearTimeout(wheelTimer.current)
        wheelTimer.current = null
        useStudioStore.getState().commitEdit()
      }
    }
  }, [configId, readOnly])

  /* ---------- handle drag: frequency (x) and gain (y) ---------- */
  const handlePointerDown = (event: React.PointerEvent<SVGGElement>, bandIndex: number) => {
    if (readOnly || event.button !== 0) return
    const band = config.bands[bandIndex]
    if (!band) return
    event.preventDefault()
    event.stopPropagation()
    try {
      event.currentTarget.setPointerCapture(event.pointerId)
    } catch {
      // best effort
    }
    const info = filterTypeInfo(band.iir_type)
    dragRef.current = {
      bandIndex,
      startX: event.clientX,
      startY: event.clientY,
      startFreq: band.freq,
      startGain: band.gain_db,
      gainDragScale: !info.usesGain
        ? 0
        : band.iir_type >= 3 && band.iir_type <= 6
          ? 2
          : 1,
      gainIsOrder: info.gainMode === "order",
      plotW,
      plotH,
      moved: false,
    }
    const store = useStudioStore.getState()
    store.selectBand(bandIndex)
    store.beginEdit()
  }

  const handlePointerMove = (event: React.PointerEvent<SVGGElement>) => {
    const drag = dragRef.current
    if (!drag) return
    const fine = event.shiftKey ? 0.25 : 1
    const dxNorm = ((event.clientX - drag.startX) / drag.plotW) * fine
    const freqSpan = Math.log(GRAPH_F_MAX / GRAPH_F_MIN)
    const nextFreq = quantizeFreq(
      clamp(drag.startFreq * Math.exp(dxNorm * freqSpan), UI_RANGES.freqMin, UI_RANGES.freqMax)
    )
    const dyNorm = ((event.clientY - drag.startY) / drag.plotH) * fine
    const nextGain = drag.gainDragScale === 0
      ? drag.startGain
      : drag.gainIsOrder
        ? quantizeOrder(
            clamp(
              drag.startGain - dyNorm * (UI_RANGES.orderMax - UI_RANGES.orderMin) * drag.gainDragScale,
              UI_RANGES.orderMin,
              UI_RANGES.orderMax
            )
          )
        : quantizeGain(
            clamp(
              drag.startGain - dyNorm * (GRAPH_DB_MAX - GRAPH_DB_MIN) * drag.gainDragScale,
              UI_RANGES.gainMin,
              UI_RANGES.gainMax
            )
          )
    const store = useStudioStore.getState()
    const currentEntry = store.document?.configs[configId]
    const currentBand = currentEntry?.kind === "eq" ? currentEntry.value.bands[drag.bandIndex] : undefined
    if (!currentBand) return
    if (currentBand.freq === nextFreq && currentBand.gain_db === nextGain) return
    drag.moved = true
    store.liveUpdateConfig(configId, (draft) => {
      const band = draft.bands[drag.bandIndex]
      if (!band) return
      band.freq = nextFreq
      band.gain_db = nextGain
    })
  }

  const finishDrag = (event: React.PointerEvent<SVGGElement>) => {
    const drag = dragRef.current
    if (!drag) return
    dragRef.current = null
    try {
      event.currentTarget.releasePointerCapture(event.pointerId)
    } catch {
      // ignore
    }
    useStudioStore.getState().commitEdit()
  }

  const handleDoubleClick = (event: React.MouseEvent<SVGGElement>, bandIndex: number) => {
    if (readOnly) return
    event.preventDefault()
    event.stopPropagation()
    const baseBand = baselineConfig?.bands[bandIndex]
    const defaultFreq = baseBand ? baseBand.freq : 1000
    const defaultGain = baseBand ? baseBand.gain_db : 0
    const store = useStudioStore.getState()
    store.selectBand(bandIndex)
    store.applyConfigEdit(configId, (draft) => {
      const band = draft.bands[bandIndex]
      if (!band) return
      band.freq = quantizeFreq(defaultFreq)
      band.gain_db = filterTypeInfo(band.iir_type).gainMode === "order"
        ? quantizeOrder(defaultGain)
        : quantizeGain(defaultGain)
    })
  }

  const computedBands = config.bands
    .map((band, index) => ({ band, index }))
    .filter(({ band }) => hasResponseModel(band))

  return (
    <div
      ref={attachRef}
      className="eq-surface relative min-h-0 flex-1 overflow-hidden"
      data-testid="eq-graph"
    >
      <svg
        className="absolute inset-0 size-full select-none"
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        width={width}
        height={height}
        role="img"
        aria-label={t("eq.graphAria")}
      >
        <defs>
          <clipPath id={`clip-${uid}`}>
            <rect
              x={MARGIN.left}
              y={MARGIN.top - 2}
              width={plotW}
              height={plotH + 4}
            />
          </clipPath>
          <linearGradient id={`stroke-${uid}`} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="var(--chart-2)" />
            <stop offset="48%" stopColor="var(--primary)" />
            <stop offset="100%" stopColor="var(--primary)" />
          </linearGradient>
          <linearGradient id={`fill-${uid}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--primary)" stopOpacity="0.28" />
            <stop offset="55%" stopColor="var(--primary)" stopOpacity="0.09" />
            <stop offset="100%" stopColor="var(--primary)" stopOpacity="0.015" />
          </linearGradient>
        </defs>

        {/* Plot backdrop */}
        <rect
          x={MARGIN.left}
          y={MARGIN.top}
          width={plotW}
          height={plotH}
          fill="var(--background)"
          fillOpacity="0.28"
        />

        {/* Log frequency grid */}
        <g pointerEvents="none">
          {FREQ_MINOR.map((freq) => {
            const x = xForFreq(freq)
            return (
              <line
                key={`minor-f-${freq}`}
                x1={x}
                x2={x}
                y1={MARGIN.top}
                y2={MARGIN.top + plotH}
                stroke="var(--border)"
                strokeOpacity="0.34"
                strokeWidth="1"
              />
            )
          })}
          {FREQ_MAJOR.map((freq) => {
            const x = xForFreq(freq)
            return (
              <line
                key={`major-f-${freq}`}
                x1={x}
                x2={x}
                y1={MARGIN.top}
                y2={MARGIN.top + plotH}
                stroke="var(--border)"
                strokeOpacity="0.78"
                strokeWidth="1"
              />
            )
          })}
          {DB_LINES.map((db) => {
            const y = yForDb(db)
            const isZero = db === 0
            return (
              <line
                key={`db-${db}`}
                x1={MARGIN.left}
                x2={MARGIN.left + plotW}
                y1={y}
                y2={y}
                stroke={isZero ? "var(--muted-foreground)" : "var(--border)"}
                strokeOpacity={isZero ? 0.55 : 0.55}
                strokeWidth={isZero ? 1.2 : 1}
                strokeDasharray={isZero ? "3 4" : undefined}
              />
            )
          })}
          {/* Frequency axis labels */}
          {FREQ_MAJOR.map((freq, index) => {
            const x = xForFreq(freq)
            const anchor = index === 0 ? "start" : index === FREQ_MAJOR.length - 1 ? "end" : "middle"
            return (
              <text
                key={`flabel-${freq}`}
                x={x}
                y={height - 16}
                textAnchor={anchor}
                fontSize={9.5}
                fill="var(--muted-foreground)"
                className="tabular-nums"
              >
                {freq >= 1000 ? `${freq / 1000}k` : freq}
              </text>
            )
          })}
          <text
            x={MARGIN.left + plotW}
            y={height - 2}
            textAnchor="end"
            fontSize={8.5}
            letterSpacing="0.08em"
            fill="var(--muted-foreground)"
            fillOpacity="0.7"
          >
            Hz
          </text>
          {/* dB axis labels */}
          {DB_LABELS.map((db) => {
            const y = yForDb(db)
            const label = db === 0 ? "0" : db > 0 ? `+${db}` : `−${Math.abs(db)}`
            return (
              <text
                key={`dlabel-${db}`}
                x={MARGIN.left - 8}
                y={y + 3.2}
                textAnchor="end"
                fontSize={9.5}
                fill={db === 0 ? "var(--foreground)" : "var(--muted-foreground)"}
                fillOpacity={db === 0 ? 0.85 : 0.85}
                className="tabular-nums"
              >
                {label}
              </text>
            )
          })}
          <text
            x={MARGIN.left - 8}
            y={MARGIN.top - 5}
            textAnchor="end"
            fontSize={8.5}
            letterSpacing="0.08em"
            fill="var(--muted-foreground)"
            fillOpacity="0.7"
          >
            dB
          </text>
        </g>

        <g clipPath={`url(#clip-${uid})`}>
          {areaPath ? <path d={areaPath} fill={`url(#fill-${uid})`} pointerEvents="none" /> : null}

          {/* Baseline reference curve */}
          {baselineLine && showReference ? (
            <path
              d={baselineLine}
              fill="none"
              stroke="var(--muted-foreground)"
              strokeOpacity="0.62"
              strokeWidth="1.4"
              strokeDasharray="5 5"
              strokeLinecap="round"
              pointerEvents="none"
            />
          ) : null}

          {/* Selected band contribution */}
          {selectedLine ? (
            <path
              d={selectedLine}
              fill="none"
              stroke="var(--chart-2)"
              strokeOpacity="0.55"
              strokeWidth="1.2"
              strokeDasharray="2 3"
              pointerEvents="none"
            />
          ) : null}

          {/* Composite response */}
          <path
            d={currentLine}
            fill="none"
            stroke="#c77be0"
            strokeWidth="2.4"
            strokeLinecap="round"
            strokeLinejoin="round"
            pointerEvents="none"
          />
        </g>

        {/* Band handles */}
        <g>
          {computedBands.map(({ band, index }) => {
            const x = xForFreq(band.freq)
            const y = yForDb(bandHandleDb(band))
            const selected = index === selectedBandIndex
            const info = filterTypeInfo(band.iir_type)
            const title = info.gainMode === "order"
              ? t("eq.graphBandTitleOrder", {
                  index: index + 1,
                  freq: formatFreqShort(band.freq),
                  order: Math.round(band.gain_db),
                })
              : t("eq.graphBandTitle", {
                  index: index + 1,
                  freq: formatFreqShort(band.freq),
                  gain: formatSigned(band.gain_db),
                  qLabel: info.qIsSlope ? t("eq.slopeLabel") : t("eq.qLabel"),
                  q: band.q,
                })
            return (
              <g
                key={index}
                data-band-index={index}
                className={cn(
                  "touch-none",
                  readOnly ? "cursor-default" : "cursor-grab active:cursor-grabbing"
                )}
                onPointerDown={(event) => handlePointerDown(event, index)}
                onPointerMove={handlePointerMove}
                onPointerUp={finishDrag}
                onPointerCancel={finishDrag}
                onDoubleClick={(event) => handleDoubleClick(event, index)}
              >
                <title>
                  {title + " · " + t("ui.doubleClickReset")}
                </title>
                <circle cx={x} cy={y} r={14} fill="transparent" pointerEvents="all" />
                {selected ? (
                  <circle
                    cx={x}
                    cy={y}
                    r={10.5}
                    fill="none"
                    stroke="var(--primary)"
                    strokeOpacity={0.38}
                    strokeWidth={1.5}
                    pointerEvents="none"
                  />
                ) : null}
                <circle
                  cx={x}
                  cy={y}
                  r={selected ? 6.4 : 4.6}
                  fill={selected ? "var(--primary)" : "var(--background)"}
                  stroke="var(--primary)"
                  strokeWidth={selected ? 0 : 1.8}
                  className={cn(
                    "transition-[r,fill] duration-100",
                    !selected && "hover:fill-primary/30"
                  )}
                  pointerEvents="none"
                />
                {selected ? (
                  <text
                    x={x}
                    y={y + 3.1}
                    textAnchor="middle"
                    fontSize={8.5}
                    fontWeight={800}
                    fill="var(--primary-foreground)"
                    pointerEvents="none"
                    className="tabular-nums"
                  >
                    {index + 1}
                  </text>
                ) : null}
              </g>
            )
          })}
          {showEqBandLabel && selectedBand && hasResponseModel(selectedBand) ? (
            (() => {
              const x = xForFreq(selectedBand.freq)
              const y = yForDb(bandHandleDb(selectedBand))
              const info = filterTypeInfo(selectedBand.iir_type)
              const gainLabel = info.gainMode === "order"
                ? t("eq.orderValue", { order: Math.round(selectedBand.gain_db) })
                : `${formatSigned(selectedBand.gain_db)} dB`
              const label = `${formatFreqShort(selectedBand.freq)} Hz · ${gainLabel}`
              const pillW = 114
              const pillH = 19
              const px = clamp(x - pillW / 2, MARGIN.left + 2, MARGIN.left + plotW - pillW - 2)
              const canFitAbove = y - 16 - pillH >= MARGIN.top
              const canFitBelow = y + 16 + pillH <= MARGIN.top + plotH
              const preferAbove = selectedBand.gain_db >= 0
              const above =
                preferAbove
                  ? canFitAbove || !canFitBelow
                  : !canFitBelow && canFitAbove
              const py = above ? y - 16 - pillH : y + 16
              return (
                <g
                  pointerEvents="none"
                  className="transition-transform duration-100 ease-out"
                  style={{ transform: `translate(${px}px, ${py}px)` }}
                >
                  <g className="animate-in fade-in-0 duration-150">
                    <rect
                      x={0}
                      y={0}
                      width={pillW}
                      height={pillH}
                      fill="var(--primary)"
                    />
                    <text
                      x={pillW / 2}
                      y={12.6}
                      textAnchor="middle"
                      fontSize={9.2}
                      fontWeight={750}
                      fill="var(--primary-foreground)"
                      className="tabular-nums"
                    >
                      {label}
                    </text>
                  </g>
                </g>
              )
            })()
          ) : null}
        </g>
      </svg>

      {/* Legend / status overlays */}
      <div className="pointer-events-none absolute top-2 left-[52px] right-[150px] z-10 flex flex-wrap items-center gap-1">
        {readOnly ? (
          <span className="border border-border bg-[#0a0b0b]/90 px-2 py-1 text-[9px] font-medium text-foreground">
            {t("eq.graphReadOnlyNotice")}
          </span>
        ) : null}
        <span className="inline-flex items-center gap-1.5 border border-border/70 bg-[#0a0b0b]/90 px-2 py-1 text-[9px] text-muted-foreground">
          <span className="h-0.5 w-4 rounded-full bg-primary" />
          {readOnly ? t("eq.graphResponseBaselineA") : t("eq.graphResponseCurrent")}
        </span>
        {baselineConfig && showReference ? (
          <span className="inline-flex items-center gap-1.5 border border-border/70 bg-[#0a0b0b]/90 px-2 py-1 text-[9px] text-muted-foreground">
            <span className="h-0 w-4 border-t border-dashed border-muted-foreground" />
            {readOnly ? t("eq.graphReferenceCurrentB") : t("eq.graphReferenceBaseline")}
          </span>
        ) : null}
      </div>

      {baselineConfig ? (
        <Button
          type="button"
          variant="secondary"
          size="xs"
          className="absolute top-2 right-2 z-10 h-7 rounded-none border border-border bg-[#111313] px-2 text-[9px]"
          aria-pressed={showReference}
          onClick={() => useStudioStore.getState().setShowReference(!showReference)}
        >
          {showReference ? (
            <EyeIcon data-icon="inline-start" />
          ) : (
            <EyeOffIcon data-icon="inline-start" />
          )}
          {t("eq.graphReferenceToggle")}
        </Button>
      ) : null}
    </div>
  )
}

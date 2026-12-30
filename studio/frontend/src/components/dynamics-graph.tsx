import { useId, useRef, type PointerEvent } from "react"
import { useElementSize } from "@/hooks/use-element-size"
import { useI18n } from "@/i18n"
import type { Dynamics, DynamicEQ } from "@/lib/dynamics"
import { compositeResponseDb, freqToNorm, normToFreq } from "@/lib/eq"
import { clamp } from "@/lib/utils"
import { applyDynamicsDrag, createDynamicsDragOrigin, type DynamicsDragOrigin } from "@/lib/dynamics-drag"
import { useStudioStore } from "@/store/studio"
import { resetDynamicEqBandPoint, resetDynamicEqRangeHandle, resetMdrcThresholdPoint } from "@/lib/point-reset"

export const bandColors = ["#c77be0", "#56b6f5", "#ffa23f", "#91d7a0"]
const frequencies = Array.from({ length: 481 }, (_, i) => normToFreq(i / 480, 10, 24000))
const raw = (v: number) => (v + 1.6) / 160

function response(bands: DynamicEQ["bands"], dynamic: boolean) {
  return compositeResponseDb({
    global_gain: 0,
    bands: bands.filter(b => !b.bypass).map(b => ({
      freq: b.fc, gain_db: b.gain_db + (dynamic ? b.range2 : 0), q: b.q, iir_type: b.type,
    })),
  }, frequencies, 48000)
}

type Props = {
  id: string
  value: Dynamics
  baseline?: Dynamics
  readOnly: boolean
  index: number
  point: number
  select: (i: number) => void
  selectPoint: (i: number) => void
}

export function DynamicsGraph({ id, value, baseline, readOnly, index, point, select, selectPoint }: Props) {
  const { t } = useI18n()
  const [measure, size] = useElementSize<HTMLDivElement>()
  const uid = useId()
  const drag = useRef<DynamicsDragOrigin | null>(null)
  const edit = useStudioStore(s => s.editDynamics)
  const commit = useStudioStore(s => s.commitEdit)
  const cancel = useStudioStore(s => s.cancelEdit)
  const eq = "n_section" in value
  const bands = eq ? value.bands.slice(0, value.n_section) : []
  const active = bands[index]
  const color = bandColors[index]
  const w = Math.max(1, size.width - 72)
  const h = Math.max(1, size.height - 64)
  const x = (n: number) => 46 + w * n
  const y = (n: number) => 19 + h * (1 - n)
  const dbY = (db: number) => y(clamp((db + 24) / 48, 0, 1))
  const dots = eq
    ? bands.map(b => [x(freqToNorm(b.fc, 10, 24000)), dbY(b.gain_db)])
    : value.bands[index].thresholds.map(p => [x(raw(p.in)), y(raw(p.out))])
  const path = (dynamic: boolean) => response(bands, dynamic).map((v, i) => [x(i / 480), dbY(v)])
  const normal = eq ? path(false) : dots
  const limit = eq ? path(true) : [[x(0), y(0)], [x(1), y(1)]]
  const ticks = eq ? [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 24000] : [-1.6, 20, 40, 60, 80, 100, 120, 140, 158.4]
  const levels = eq ? [-24, -18, -12, -6, 0, 6, 12, 18, 24] : ticks
  const start = (e: PointerEvent<SVGGElement>, i: number, range = false) => {
    if (e.button !== 0 || !e.isPrimary) return
    if (eq) select(i)
    else selectPoint(i)
    if (readOnly) return
    const origin = createDynamicsDragOrigin(value, eq ? i : index, eq ? 0 : i, range, e.clientX, e.clientY)
    if (!origin) return
    drag.current = origin
    try {
      e.currentTarget.ownerSVGElement?.setPointerCapture(e.pointerId)
    } catch {
      // pointer capture is best-effort
    }
  }
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const d = drag.current
    if (readOnly || !d || !e.currentTarget.hasPointerCapture(e.pointerId)) return
    edit(id, config => {
      applyDynamicsDrag(config, d, e.clientX, e.clientY, w, h)
    }, true)
  }
  const resetDot = (i: number) => {
    if (readOnly) return
    edit(id, config => {
      if ("n_section" in config) {
        if (eq) resetDynamicEqBandPoint(config.bands[i], baseline && "n_section" in baseline ? baseline.bands[i] : undefined)
      } else {
        resetMdrcThresholdPoint(config, index, i, baseline && !("n_section" in baseline) ? baseline : undefined)
      }
    })
  }
  const resetRange = () => {
    if (readOnly || !active) return
    edit(id, config => {
      if (!("n_section" in config)) return
      resetDynamicEqRangeHandle(config.bands[index], baseline && "n_section" in baseline ? baseline.bands[index] : undefined)
    })
  }
  // Pointer capture lives on the <svg>, so native dblclick targets the <svg> rather
  // than inner <g> handles. Resolve the handle under the double-click coordinates.
  const doubleClick = (e: React.MouseEvent<SVGSVGElement>) => {
    if (readOnly) return
    const rect = e.currentTarget.getBoundingClientRect()
    const px = e.clientX - rect.left
    const py = e.clientY - rect.top
    if (active && Math.hypot(px - rangeX, py - rangeY) <= 16) {
      e.preventDefault()
      resetRange()
      return
    }
    let hit = -1
    let best = 16
    dots.forEach(([dx, dy], i) => {
      const dist = Math.hypot(px - dx, py - dy)
      if (dist <= best) {
        best = dist
        hit = i
      }
    })
    if (hit >= 0) {
      e.preventDefault()
      resetDot(hit)
    }
  }
  const dotTitle = (i: number) => eq
    ? `${t("dyn.band", { n: i + 1 })} · ${value.bands[i].fc} Hz · ${value.bands[i].gain_db} dB · ${t("ui.doubleClickReset")}`
    : `${t("dyn.point", { n: i + 1 })} · ${value.bands[index].thresholds[i]?.in ?? 0} → ${value.bands[index].thresholds[i]?.out ?? 0} · ${t("ui.doubleClickReset")}`
  const selectedIndex = eq ? index : point
  const [cx, cy] = dots[selectedIndex]
  const rangeY = active ? dbY(active.gain_db + active.range2) : 0
  const rangeX = cx + (cx > x(.9) ? -24 : 24)
  return <div ref={measure} className="eq-surface relative min-w-0 flex-1">
    <svg className="absolute inset-0 size-full touch-none select-none font-mono text-[10px]"
      aria-label={t(eq ? "dyn.response" : "dyn.curve")} onPointerMove={move} onDoubleClick={doubleClick}
      onPointerCancel={() => { if (drag.current) cancel(); drag.current = null }}
      onLostPointerCapture={() => { if (drag.current) commit(); drag.current = null }}>
      <defs>
        <linearGradient id={uid} x2="0" y2="1">
          <stop stopColor={color} stopOpacity=".32" />
          <stop offset="1" stopColor={color} stopOpacity=".1" />
        </linearGradient>
      </defs>
      {ticks.map((tick, i) => {
        const pos = x(eq ? freqToNorm(tick, 10, 24000) : raw(tick))
        return <g key={tick}>
          <path d={`M${pos} 19V${y(0)}`} stroke="#242828" />
          {(w > 430 || !(i % 2)) && <text x={pos} y={y(0) + 18} textAnchor="middle" fill="#949d9d">
            {tick >= 1000 ? tick / 1000 + "k" : tick}
          </text>}
        </g>
      })}
      {levels.map((tick, i) => {
        const pos = eq ? dbY(tick) : y(raw(tick))
        return <g key={tick}>
          <path d={`M46 ${pos}H${x(1)}`} stroke={tick === 0 ? "#515858" : "#242828"} />
          {(h > 180 || i % (h < 90 ? 4 : 2) === 0) && <text x={36} y={pos + 3} textAnchor="end" fill="#949d9d">{tick}</text>}
        </g>
      })}
      <text x="36" y="11" textAnchor="end" fill="#949d9d" fontSize="8.5" letterSpacing="0.08em" opacity=".78">dB</text>
      <text x={x(1)} y={y(0) + 31} textAnchor="end" fill="#949d9d" fontSize="8.5" letterSpacing="0.08em" opacity=".78">{eq ? "Hz" : "dB"}</text>
      <polygon points={[...normal, ...limit.slice().reverse()].join(" ")} fill={`url(#${uid})`} />
      <polyline points={limit.join(" ")} fill="none" stroke={eq ? color : "#87908e"} strokeDasharray="4 4" />
      <polyline points={normal.join(" ")} fill="none" stroke="#c77be0" strokeWidth="2" />
      <path d={`M${cx} 19V${y(0)}`} stroke={color} opacity=".5" strokeDasharray="2 4" />
      {active && <g data-dyn-range="true" onPointerDown={e => start(e, index, true)}
        className={readOnly ? "" : "cursor-ns-resize"}>
        <title>{t("dyn.dragRange")} · {active.range2} dB · {t("ui.doubleClickReset")}</title>
        <path d={`M${cx} ${cy}H${rangeX}V${rangeY}H${cx}`} fill="none" stroke={color} strokeDasharray="3 2" />
        <circle cx={rangeX} cy={rangeY} r="10" fill="transparent" />
        <path d={`M${rangeX} ${rangeY - 6}l6 6 -6 6 -6 -6Z`} fill={color} stroke="#111313" />
      </g>}
      {dots.map((_, i) => i).sort((a, b) => Number(a === selectedIndex) - Number(b === selectedIndex)).map(i => {
        const [px, py] = dots[i]
        const selected = i === selectedIndex
        const ink = eq ? bandColors[i] : color
        return <g key={i} data-dyn-point={i} transform={`translate(${px} ${py})`} opacity={bands[i]?.bypass ? .55 : 1}
          className={readOnly ? "" : "cursor-grab active:cursor-grabbing"} onPointerDown={e => start(e, i)}>
          <title>{dotTitle(i)}</title>
          <circle r="14" fill="transparent" />
          {selected && <circle r="13" stroke={ink} fill="none" opacity=".6" />}
          <circle r="9" fill={selected ? ink : "#101212"} stroke={ink} />
          <text textAnchor="middle" y="3.5" fill={selected ? "#0a0b0b" : ink}>{i + 1}</text>
        </g>
      })}
    </svg>
  </div>
}

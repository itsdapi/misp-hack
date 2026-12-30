import { useId, useRef, type PointerEvent } from "react"
import { useElementSize } from "@/hooks/use-element-size"
import { useI18n } from "@/i18n"
import type { Dynamics, DynamicEQ } from "@/lib/dynamics"
import { compositeResponseDb, freqToNorm, normToFreq } from "@/lib/eq"
import { clamp } from "@/lib/utils"
import { useStudioStore } from "@/store/studio"

export const bandColors = ["#c77be0", "#56b6f5", "#ffa23f", "#91d7a0"]
const hz = (n: number) => normToFreq(n, 10, 24000)
const frequencies = Array.from({ length: 481 }, (_, i) => hz(i / 480))
const raw = (v: number) => (v + 1.6) / 160
const round = (n: number) => Number(n.toFixed(2))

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
  readOnly: boolean
  index: number
  point: number
  select: (i: number) => void
  selectPoint: (i: number) => void
}

export function DynamicsGraph({ id, value, readOnly, index, point, select, selectPoint }: Props) {
  const { t } = useI18n()
  const [measure, size] = useElementSize<HTMLDivElement>()
  const uid = useId()
  const drag = useRef<{ i: number; range: boolean; x: number; y: number; start: number } | null>(null)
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
    drag.current = { i, range, x: e.clientX, y: e.clientY, start: bands[i]?.range2 ?? 0 }
    e.currentTarget.ownerSVGElement!.setPointerCapture(e.pointerId)
  }
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const d = drag.current
    if (!d || !e.currentTarget.hasPointerCapture(e.pointerId)) return
    const dx = (e.clientX - d.x) / w
    const dy = (d.y - e.clientY) / h
    edit(id, config => {
      if ("n_section" in config) {
        const b = config.bands[d.i]
        if (d.range) b.range2 = round(clamp(d.start + dy * 48, -60, 24))
        else {
          b.fc = Math.round(hz(freqToNorm(b.fc, 10, 24000) + dx))
          b.gain_db = round(clamp(b.gain_db + dy * 48, -60, 24))
        }
      } else {
        const points = config.bands[index].thresholds
        const lo = d.i ? points[d.i - 1].in + .01 : -1.6
        const hi = d.i + 1 < points.length ? points[d.i + 1].in - .01 : 158.4
        const p = points[d.i]
        p.in = round(clamp(p.in + dx * 160, lo, hi))
        p.out = round(clamp(p.out + dy * 160, -1.6, 158.4))
      }
    }, true)
  }
  const selectedIndex = eq ? index : point
  const [cx, cy] = dots[selectedIndex]
  const rangeY = active ? dbY(active.gain_db + active.range2) : 0
  const rangeX = cx + (cx > x(.9) ? -24 : 24)
  return <div ref={measure} className="eq-surface relative min-w-0 flex-1">
    <svg className="absolute inset-0 size-full touch-none select-none font-mono text-[10px]"
      aria-label={t(eq ? "dyn.response" : "dyn.curve")} onPointerMove={move}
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
      {active && <g onPointerDown={e => start(e, index, true)} className={readOnly ? "" : "cursor-ns-resize"}>
        <title>{t("dyn.dragRange")} · {active.range2} dB</title>
        <path d={`M${cx} ${cy}H${rangeX}V${rangeY}H${cx}`} fill="none" stroke={color} strokeDasharray="3 2" />
        <circle cx={rangeX} cy={rangeY} r="10" fill="transparent" />
        <path d={`M${rangeX} ${rangeY - 6}l6 6 -6 6 -6 -6Z`} fill={color} stroke="#111313" />
      </g>}
      {dots.map((_, i) => i).sort((a, b) => Number(a === selectedIndex) - Number(b === selectedIndex)).map(i => {
        const [px, py] = dots[i]
        const selected = i === selectedIndex
        const ink = eq ? bandColors[i] : color
        return <g key={i} transform={`translate(${px} ${py})`} opacity={bands[i]?.bypass ? .55 : 1}
          className={readOnly ? "" : "cursor-grab active:cursor-grabbing"} onPointerDown={e => start(e, i)}>
          <circle r="14" fill="transparent" />
          {selected && <circle r="13" stroke={ink} fill="none" opacity=".6" />}
          <circle r="9" fill={selected ? ink : "#101212"} stroke={ink} />
          <text textAnchor="middle" y="3.5" fill={selected ? "#0a0b0b" : ink}>{i + 1}</text>
        </g>
      })}
    </svg>
  </div>
}

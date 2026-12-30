import { useEffect, useId, useRef, useState } from "react"
import { Power } from "lucide-react"
import { useI18n, type MessageKey } from "@/i18n"
import { useElementSize } from "@/hooks/use-element-size"
import { levels, limits, mediaNames, ranges, type MediaKind, type MediaValue } from "@/lib/media-effects"
import { clamp } from "@/lib/utils"
import { useStudioStore, selectDisplayedBaseline } from "@/store/studio"
import { Knob } from "./knob"
import { CurveValue } from "./curve-value"

type Props = { id: string; kind: MediaKind; value: MediaValue; readOnly: boolean }
const button = "flex h-6 items-center gap-1.5 border border-border bg-card px-2 font-medium text-muted-foreground aria-pressed:border-[#91d7a0] aria-pressed:bg-[#91d7a0] aria-pressed:text-[#111711] disabled:opacity-60"
const ink = "#ce88e6"
const gold = "#e4b778"
const grid = "#252929"

export function MediaEditor({ id, kind, value: v, readOnly }: Props) {
  const { t } = useI18n()
  const [measure, size] = useElementSize<HTMLDivElement>()
  const fillId = useId()
  const edit = useStudioStore(s => s.editMedia)
  const begin = useStudioStore(s => s.beginEdit)
  const commit = useStudioStore(s => s.commitEdit)
  const cancel = useStudioStore(s => s.cancelEdit)
  const base = useStudioStore(selectDisplayedBaseline)?.configs[id]?.value as MediaValue | undefined
  const [selected, select] = useState(levels[7])
  const focusRequest = useStudioStore(s => s.modificationFocus)
  useEffect(() => {
    if (kind !== "volume" || !focusRequest || focusRequest.configId !== id) return
    const key = focusRequest.field.replace(/^dyn\./, "")
    if (levels.includes(key)) select(key)
  }, [focusRequest, id, kind])
  const [hover, setHover] = useState("")
  const drag = useRef("")
  const volume = kind === "volume"
  const singleControl = kind === "gain" ? "gain_db" : kind === "stereo" ? "intensity" : null
  const keys = volume ? [selected]
    : ["wet_highpass_freq", "wet_lowpass_freq", "dry_gain", "wet_gain"]
  const label = (key: string) => levels.includes(key) ? t("media.level", { n: levels.indexOf(key) + 1 }) : t(("dyn." + key) as MessageKey)
  const unit = (key: string) => key.endsWith("_freq") ? "Hz" : volume || kind === "gain" ? "dB" : ""
  function set(key: string, n: number, live = false) {
    if (readOnly) return
    const [min, max, step] = limits(key, v)
    edit(id, key, clamp(Number(n.toFixed(step === 1 ? 0 : 1)), min, max), live)
  }
  function control(key: string) {
    const [min, max, step] = ranges[key]
    const initial = base?.[key] ?? v[key]
    return <Knob key={key} fieldKey={key} compact size={singleControl ? 116 : size.height < 215 ? 45 : 58}
      label={label(key)} value={v[key]} defaultValue={initial} modified={initial !== v[key]}
      min={min} max={max} step={step} bipolar={min < 0 && max > 0} log={unit(key) === "Hz"}
      unit={unit(key)} format={n => n.toFixed(step === 1 ? 0 : 1)} disabled={readOnly}
      onBegin={begin} onLive={n => set(key, n, true)} onEnd={commit} onReset={() => set(key, initial)} />
  }

  const w = Math.max(350, size.width), h = Math.max(148, size.height)
  const l = 43, r = w - 32, top = 28, bottom = h - 43
  const width = r - l, height = bottom - top
  const mid = (top + bottom) / 2
  const x = (n: number) => l + width * n
  const y = (n: number) => bottom - height * n
  const freq = (n: number) => x(Math.log(n / 20) / Math.log(1000))
  const shade = "url(#" + fillId + ")"
  function handle(key: string, cx: number, cy: number, color = ink) {
    const active = hover === key
    const frequency = unit(key) === "Hz"
    const tipX = clamp(cx, 56, w - 56)
    const tipY = cy < 44 ? cy + 27 : cy - 25
    return <g key={key}>
      <circle cx={cx} cy={cy} r={active || selected === key ? 9 : 6} fill={color} opacity=".2" />
      <circle cx={cx} cy={cy} r={active || selected === key ? 5 : 4} fill={active || selected === key ? color : "#111313"} stroke={color} strokeWidth="2" />
      <rect x={cx - 10} y={frequency ? top : cy - 11} width={20} height={frequency ? height : 22}
        fill="transparent" style={{ touchAction: "none", cursor: readOnly ? "default" : frequency ? "ew-resize" : "ns-resize" }}
        onPointerEnter={() => { if (!drag.current) setHover(key) }}
        onPointerLeave={() => { if (!drag.current) setHover("") }}
        onPointerDown={e => {
          if (volume) select(key)
          if (readOnly || e.button !== 0 || !e.isPrimary) return
          drag.current = key
          e.currentTarget.setPointerCapture(e.pointerId)
          begin()
        }}
        onPointerMove={e => {
          if (drag.current !== key || !e.currentTarget.hasPointerCapture(e.pointerId)) return
          const box = e.currentTarget.ownerSVGElement!.getBoundingClientRect()
          const a = clamp((e.clientX - box.left - l) / width, 0, 1)
          const b = clamp((bottom - e.clientY + box.top) / height, 0, 1)
          set(key, frequency ? 20 * 1000 ** a : 52 * (b - 1), true)
        }}
        onPointerUp={() => { if (drag.current === key) { drag.current = ""; commit() } }}
        onLostPointerCapture={() => { if (drag.current === key) { drag.current = ""; cancel(); setHover("") } }}
        onDoubleClick={e => {
          e.preventDefault()
          e.stopPropagation()
          set(key, base?.[key] ?? v[key])
        }} />
      <g pointerEvents="none" className="transition-opacity duration-150" opacity={active ? 1 : 0}>
        <rect x={tipX - 49} y={tipY - 11} width="98" height="22" fill="#212427" stroke={color} />
        <text x={tipX} y={tipY + 4} fill="white">{volume ? (levels.indexOf(key) + 1) + " · " : ""}{Number(v[key].toFixed(2))} {unit(key)}</text>
      </g>
    </g>
  }
  function dbGrid(ticks: number[], min: number, max: number) {
    return ticks.map(n => <g key={n} transform={"translate(0," + y((n - min) / (max - min)) + ")"}>
      <line x1={l} x2={r} stroke={n === 0 ? "#515657" : grid} />
      <text x={l - 9} y={4} textAnchor="end">{n}</text>
    </g>)
  }
  function plot() {
    if (volume) {
      const points = (data: MediaValue) => levels.map((k, i) => x(i / 15) + "," + y(1 + data[k] / 52)).join(" ")
      return <>
        {dbGrid([-52, -40, -30, -20, -10, 0], -52, 0)}
        <text x={l - 9} y="14" textAnchor="end" fontSize="9" letterSpacing="0.08em">dB</text>
        {levels.map((k, i) => <g key={k}>
          <line x1={x(i / 15)} x2={x(i / 15)} y1={top} y2={bottom} stroke={selected === k ? "#795288" : grid} />
          <text x={x(i / 15)} y={bottom + 18} fill={selected === k ? ink : undefined}>{i + 1}</text>
        </g>)}
        <text x={r} y={bottom + 32} textAnchor="end" fontSize="9" letterSpacing="0.08em">{t("media.axisLevel")}</text>
        <polygon points={l + "," + bottom + " " + points(v) + " " + r + "," + bottom} fill={shade} />
        {base && <polyline points={points(base)} fill="none" stroke={gold} strokeDasharray="4 4" />}
        <polyline points={points(v)} stroke={ink} strokeWidth={2} fill="none" />
        {levels.map((key, i) => handle(key, x(i / 15), y(1 + v[key] / 52)))}
      </>
    }
    if (kind === "harmonic") {
      const a = freq(v.wet_highpass_freq), b = freq(v.wet_lowpass_freq)
      return <>
        {[0, .25, .5, .75, 1].map(n => <line key={n} x1={l} x2={r} y1={y(n)} y2={y(n)} stroke={grid} />)}
        {[20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000].map(n => <g key={n}>
          <line x1={freq(n)} x2={freq(n)} y1={top} y2={bottom} stroke={grid} />
          <text x={freq(n)} y={bottom + 18}>{n >= 1000 ? n / 1000 + "k" : n}</text>
        </g>)}
        <text x={r} y={bottom + 32} textAnchor="end" fontSize="9" letterSpacing="0.08em">Hz</text>
        <rect x={a} width={b - a} y={top} height={height} fill={shade} />
        <line x1={a} x2={b} y1={top} y2={top} stroke={ink} strokeWidth="2"/>
        {[a, b].map((n, i) => <line key={i} x1={n} x2={n} y1={top} y2={bottom} stroke={i ? gold : ink} />)}
        {b - a > 145 && <text x={(a + b) / 2} y={mid + 4} fontSize="13" fill="#eedff2">{v.wet_highpass_freq} – {v.wet_lowpass_freq} Hz</text>}
        {handle(keys[0], a, mid - 13)}
        {handle(keys[1], b, mid + 13, gold)}
      </>
    }
  }
  return <div className="studio-scroll flex min-h-0 flex-1 flex-col overflow-auto bg-[#0a0b0b]">
    <div className="flex shrink-0 items-center gap-3 whitespace-nowrap border-b border-border bg-[#101212] px-3 py-1.5 text-[10px] text-muted-foreground">
      {volume ? <span className="leading-6 text-foreground">{t("media.table")}</span> :
        <button className={button} data-mod-field="is_bypass" aria-pressed={!v.is_bypass} disabled={readOnly} onClick={() => set("is_bypass", 1 - v.is_bypass)}>
          <Power size={12} />{mediaNames[kind]} · {t(v.is_bypass ? "vbass.off" : "vbass.on")}
        </button>}
      {kind === "gain" && <button className={button} data-mod-field="reverse_phase" aria-pressed={!!v.reverse_phase} disabled={readOnly}
        onClick={() => set("reverse_phase", 1 - v.reverse_phase)}>Ø {label("reverse_phase")}</button>}
      {(kind === "harmonic" || kind === "stereo") && <span>{t("media.algorithm")} · {v.exciter_type ?? v.widener}</span>}
      {!singleControl && <span className="ml-auto truncate">{t(volume ? "media.drag" : "media.band")}</span>}
    </div>
    {singleControl ? (
      <div className="flex min-h-[168px] flex-1 items-center justify-center">
        {control(singleControl)}
      </div>
    ) : <>
      <div ref={measure} className="relative min-h-[148px] min-w-[350px] flex-1">
        <svg className="absolute inset-0 select-none font-mono text-[10px]" width={w} height={h} textAnchor="middle" fill="#939b9d">
          <defs><linearGradient id={fillId} x2="0" y2="1">
            <stop stopColor={ink} stopOpacity=".39"/><stop offset="1" stopColor={ink} stopOpacity=".035"/>
          </linearGradient></defs>
          {plot()}
        </svg>
      </div>
      <div className="flex shrink-0 items-center justify-center gap-5 border-t border-border bg-[#101212] px-3 py-2">
        {keys.map(control)}
        {volume && <div className="grid grid-cols-4 gap-x-3 gap-y-1">
          {levels.map((key, i) => <div key={key} className="flex items-center gap-1 font-mono text-[10px]" style={{ color: key === selected ? ink : "#92999a" }}>
            <span className="w-4 text-right">{i + 1}</span>
            <CurveValue dataField={key} label={label(key)} value={v[key]} initial={base?.[key] ?? v[key]} scale={ranges[key]}
              min={limits(key, v)[0]} max={limits(key, v)[1]} disabled={readOnly} onSelect={() => select(key)}
              onChange={(n, live) => set(key, n, live)} onCommit={commit} onCancel={cancel}/>
          </div>)}
        </div>}
      </div>
    </>}
  </div>
}

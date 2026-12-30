import { useEffect, useState } from "react"
import { useI18n, type MessageKey } from "@/i18n"
import { thresholdPointIndex } from "@/lib/mod-target"
import { useStudioStore } from "@/store/studio"
import { filterTypeInfo } from "@/lib/eq"
import { drcFields, drcHeader, eqFields, eqHeader, pointFields, type Dynamics } from "@/lib/dynamics"
import { useElementSize } from "@/hooks/use-element-size"
import { Power } from "lucide-react"
import { formatSigned } from "@/lib/format"
import { BandGlyph } from "./band-inspector"
import { DynamicsGraph, bandColors } from "./dynamics-graph"
import { DynamicsSplit } from "./dynamics-split"
import { CurveValue } from "./curve-value"
import { Knob } from "./knob"

type Props = { id: string; value: Dynamics; readOnly: boolean }
type Target = { band?: number; point?: number }
function targetOf(config: Dynamics, { band, point }: Target) {
  if (band === undefined) return config
  const record = config.bands[band]
  return point !== undefined && "thresholds" in record ? record.thresholds[point] : record
}

export function DynamicsEditor({ id, value, readOnly }: Props) {
  const { t } = useI18n()
  const [measure, size] = useElementSize<HTMLDivElement>()
  const compact = size.height < 445
  const small = size.height < 345
  const [selected, select] = useState(0)
  const edit = useStudioStore(s => s.editDynamics)
  const begin = useStudioStore(s => s.beginEdit)
  const cancel = useStudioStore(s => s.cancelEdit)
  const commit = useStudioStore(s => s.commitEdit)
  const base = useStudioStore(s => s.baseline?.configs[id]?.value) as Dynamics | undefined
  const eq = "n_section" in value
  const indices = eq ? value.bands.slice(0, value.n_section).map((_, i) => i)
    : value.way_num === 2 ? [0, 2, 3] : [0, 1, 2, 3]
  const index = indices.includes(selected) ? selected : 0
  const bandLabel = (i: number) => eq ? t("dyn.band", { n: i + 1 })
    : [t("dyn.low"), t("dyn.mid"), t("dyn.high"), t("dyn.whole")][i]
  const [chosenPoint, selectPoint] = useState(1)
  const focusRequest = useStudioStore(s => s.modificationFocus)
  useEffect(() => {
    if (!focusRequest || focusRequest.configId !== id || focusRequest.bandIndex === null) return
    const bandIdx = focusRequest.bandIndex
    const band = value.bands[bandIdx]
    if (!band) return
    if (indices.includes(bandIdx)) select(bandIdx)
    const pointIdx = thresholdPointIndex(focusRequest.field)
    const pointCount = "thresholds" in band ? band.thresholds.length : 0
    if (pointIdx !== null && pointCount > 0) selectPoint(Math.min(pointIdx, pointCount - 1))
    // Only re-run when a new focus request arrives or the edited config changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusRequest, id])
  const point = eq ? 0 : Math.min(chosenPoint, value.bands[index].thresholds.length - 1)
  const button = "flex h-6 items-center gap-1.5 border border-border bg-card px-2 text-[10px] font-medium text-muted-foreground aria-pressed:border-[#91d7a0] aria-pressed:bg-[#91d7a0] aria-pressed:text-[#111711] disabled:opacity-50"
  function control(field: string, [min, max, step]: readonly number[], target: Target = {}) {
    const obj = targetOf(value, target)
    const n = Number(Reflect.get(obj, field))
    const original = base && targetOf(base, target)
    const initial = original ? Number(Reflect.get(original, field)) : n
    const set = (v: number, live = false) => edit(id, config => {
      if (field === "way_num" && v === 3 && "high_freq" in config && config.high_freq <= config.low_freq) {
        config.low_freq = Math.min(config.low_freq, 23999)
        config.high_freq = Math.min(24000, config.low_freq * 2)
      }
      Reflect.set(targetOf(config, target), field, v)
    }, live)
    if ("way_num" in value && value.way_num === 3) {
      if (field === "low_freq") max = value.high_freq - 1
      if (field === "high_freq") min = value.low_freq + 1
    }
    const label = t(("dyn." + field) as MessageKey)
    if (field === "is_bypass" || field === "bypass") {
      return <button key={field} data-mod-field={field} className={button} disabled={readOnly} aria-pressed={!n} onClick={() => set(1 - n)}>
        <Power size={12} />{target.band === undefined ? (eq ? "Dynamic EQ" : "MDRC") : bandLabel(index)} · {t(n ? "vbass.off" : "vbass.on")}
      </button>
    }
    if (field === "type") {
      return <div key={field} data-mod-field={field} className="flex gap-px rounded-xs">
        {[2, 3, 4].map(v => <button key={v} disabled={readOnly} title={filterTypeInfo(v).label}
          aria-label={filterTypeInfo(v).label} aria-pressed={v === n} onClick={() => set(v)}
          className="flex h-10 w-9 flex-col items-center justify-center gap-1 bg-black/20 font-mono text-[9px] text-muted-foreground hover:bg-accent aria-pressed:bg-[#91d7a0] aria-pressed:text-black">
          <BandGlyph type={v} className="h-3 w-6" />{["PK", "HS", "LS"][v - 2]}
        </button>)}
      </div>
    }
    if (["n_section", "order", "way_num"].includes(field)) {
      return <div key={field} data-mod-field={field} role="group" aria-label={label} className="flex items-center rounded-xs text-[10px] text-muted-foreground">
        <span className="mr-2">{label}</span>
        {Array.from({ length: (max - min) / step + 1 }, (_, i) => min + step * i).map(v =>
          <button key={v} className="h-6 w-6 border-y border-r border-border font-mono first-of-type:border-l hover:bg-accent aria-pressed:bg-primary/20 aria-pressed:text-primary"
            disabled={readOnly} aria-pressed={v === n} onClick={() => set(v)}>{v}</button>)}
      </div>
    }
    if (target.point !== undefined && !eq) {
      const i = target.point
      const points = value.bands[index].thresholds
      if (field === "in") {
        if (i > 0) min = points[i - 1].in + step
        if (i + 1 < points.length) max = points[i + 1].in - step
      }
      return <CurveValue key={`${index}.${i}.${field}`} dataField={`thresholds.${i}.${field}`} label={t("dyn.point", { n: i + 1 }) + " " + label}
        value={n} initial={initial} min={min} max={max} disabled={readOnly}
        onSelect={() => selectPoint(i)} onChange={set} onCommit={commit} onCancel={cancel} />
    }
    if (field.endsWith("_freq")) {
      return <input key={field + n} data-mod-field={field} type="number" aria-label={label} min={min} max={max} step={step}
        className="h-6 w-[62px] border border-border bg-[#0a0b0b] px-1 text-center font-mono text-[10px] tabular-nums outline-none focus:border-primary disabled:opacity-70"
        defaultValue={n} disabled={readOnly}
        onFocus={e => e.currentTarget.select()}
        onKeyDown={e => {
          if (e.key === "Escape") e.currentTarget.value = String(n)
          if (e.key === "Enter" || e.key === "Escape") e.currentTarget.blur()
        }}
        onBlur={e => {
          const v = e.currentTarget.valueAsNumber
          e.currentTarget.value = String(n)
          if (Number.isFinite(v) && v >= min && v <= max && n !== v) set(v)
        }} />
    }
    const frequency = field === "fc" || field.endsWith("_freq")
    const scale = eq && field === "rms_time" ? 1000 : 1
    const unit = frequency ? "Hz" : field.endsWith("_time") || field.endsWith("_ms") ? "ms"
      : field === "q" || target.point !== undefined ? "" : "dB"
    return <Knob key={field} fieldKey={field} label={label} min={min * scale} max={max * scale} step={step * scale}
      log={frequency || field === "q" || unit === "ms"} bipolar={min < 0} unit={unit} size={small ? 39 : 51} compact modified={initial !== n}
      value={n * scale} defaultValue={initial * scale} disabled={readOnly} format={v => String(Number(v.toFixed(3)))}
      onBegin={begin} onLive={v => set(v / scale, true)} onEnd={commit} onReset={() => set(initial)} />
  }

  const fields = eq ? eqFields : drcFields
  const groups = eq
    ? [["fc", "gain_db", "q"], ["threshold", "range2"], ["attack_ms", "release_ms", "rms_time"]]
    : [["input_gain_db", "output_gain_db", "max_knee_width"], ["attack_ms", "release_ms", "rms_time"], ["compress_attack_ms", "compress_release_ms", "detect_time"]]
  return <div ref={measure} className="studio-scroll flex min-h-0 flex-1 flex-col overflow-auto bg-[#0a0b0b]">
    <div data-mod-header="true" className="flex shrink-0 items-center gap-x-3 whitespace-nowrap border-b border-border bg-[#101212] px-3 py-1.5">
      {control("is_bypass", eqHeader.is_bypass)}
      {eq ? control("n_section", eqHeader.n_section) : <>
        {control("way_num", drcHeader.way_num)}
        {control("order", drcHeader.order)}
        {(["low_freq", "high_freq"] as const).slice(0, value.way_num - 1).map(k =>
          <label key={k} className="flex items-center gap-1 text-[10px] text-muted-foreground">
            {t(`dyn.${k}`)} {control(k, drcHeader[k])} Hz
          </label>)}
      </>}
      <span className="ml-auto min-w-0 truncate text-[10px] text-muted-foreground">
        {eq ? t("dyn.dragRange") : t(value.way_num === 2 ? "dyn.preview" : "dyn.offline")}
      </span>
    </div>
    <div className="flex min-h-[110px] flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <div hidden={small} className="flex h-6 shrink-0 items-center gap-2 pl-[46px] text-[10px] text-muted-foreground">
          <span className="w-4 border-t-2 border-primary" />{t(eq ? "dyn.static" : "dyn.curve")}
          <span className="ml-2 w-4 border-t border-dashed" style={{ borderColor: bandColors[index] }} />
          {t(eq ? "dyn.limit" : "dyn.unity")}
          {eq && <span className="ml-auto pr-4 font-mono" style={{ color: bandColors[index] }}>
            {value.bands[index].fc} Hz · {formatSigned(value.bands[index].gain_db, 1)} dB
          </span>}
        </div>
        <DynamicsGraph {...{ id, value, baseline: base, readOnly, index, point, select, selectPoint }} />
      </div>
      {!eq && <div className="studio-scroll w-[194px] shrink-0 overflow-auto border-l border-border bg-[#101212] px-2" style={{ paddingBlock: small ? 2 : 12 }}>
        <div className="mb-2 grid grid-cols-[32px_1fr_1fr] text-center text-[10px] text-muted-foreground">
          <span>#</span><span>{t("dyn.in")}</span><span>{t("dyn.out")}</span>
        </div>
        {value.bands[index].thresholds.map((_, i) =>
          <div key={i} className="flex items-center justify-between border-l-2 pr-1"
            style={{ paddingBlock: small ? 1 : 6, borderColor: point === i ? bandColors[index] : "transparent", background: point === i ? bandColors[index] + "14" : "" }}>
            <button onClick={() => selectPoint(i)} aria-pressed={point === i} aria-label={t("dyn.point", { n: i + 1 })}
              className="w-7 font-mono text-[10px]" style={{ color: bandColors[index] }}>{i + 1}</button>
            {Object.entries(pointFields).map(([k, limits]) => control(k, limits, { band: index, point: i }))}
          </div>)}
      </div>}
    </div>
    {!eq && <DynamicsSplit {...{ id, value, readOnly, index, select }} />}
    <div style={{ height: small ? 26 : compact ? 34 : 43 }} className="flex shrink-0 border-y border-border bg-[#101212]">
      {indices.map(i => {
        const b = value.bands[i]
        const off = "bypass" in b ? b.bypass : b.is_bypass
        return <button key={i} aria-pressed={index === i} onClick={() => select(i)}
          className="flex min-w-0 flex-1 items-center justify-between gap-1 border-r border-border px-3 text-[10px] tabular-nums text-muted-foreground hover:bg-accent/40 aria-pressed:text-foreground"
          style={index === i ? { boxShadow: "inset 0 2px " + bandColors[i], background: bandColors[i] + "0c" } : {}}>
          <span className="flex items-center gap-2" style={{ color: bandColors[i] }}>
            {"type" in b && <BandGlyph type={b.type} className="h-3 w-5" />}{bandLabel(i)}
          </span>
          <span className="truncate font-mono">{off ? t("vbass.off") : "fc" in b
            ? b.fc + " Hz · " + formatSigned(b.gain_db, 1) + " dB"
            : formatSigned(b.input_gain_db, 1) + " → " + formatSigned(b.output_gain_db, 1) + " dB"}</span>
        </button>
      })}
    </div>
    <div data-mod-inspector="true" style={{ height: small ? 82 : compact ? 108 : 145 }} className="studio-scroll flex shrink-0 items-center overflow-x-auto bg-[#111313] px-2">
      <div className="flex shrink-0 flex-col items-center gap-2 px-2">
        {eq ? control("bypass", eqFields.bypass, { band: index }) : control("is_bypass", drcFields.is_bypass, { band: index })}
        {eq && control("type", eqFields.type, { band: index })}
      </div>
      {groups.map(group => <div key={group[0]} style={{ height: small ? 78 : 100 }} className="flex flex-1 justify-evenly border-l border-border px-1">
        {group.map(k => control(k, Reflect.get(fields, k), { band: index }))}
      </div>)}
    </div>
  </div>
}

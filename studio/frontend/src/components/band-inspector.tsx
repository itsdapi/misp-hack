import type { Draft } from "immer"

import { Knob } from "@/components/knob"
import { useI18n } from "@/i18n"
import {
  CONTROL_DEFAULTS,
  FILTER_TYPES,
  UI_RANGES,
  filterTypeInfo,
  hasResponseModel,
  isOrderBandType,
  quantizeBandField,
  quantizeOrder,
  type BandField,
} from "@/lib/eq"
import { formatFreqShort, formatQ, formatSigned } from "@/lib/format"
import type { Band, EqConfig } from "@/lib/types"
import { cn } from "@/lib/utils"
import { useStudioStore } from "@/store/studio"

export function BandGlyph({ type, className }: { type: number; className?: string }) {
  let d = "M1 9H6C9 9 9 3 12 3S15 9 18 9H23"
  if (type === 3 || type === 5) d = "M1 9H10C13 9 13 3 16 3H23"
  else if (type === 4 || type === 6) d = "M1 3H8C11 3 11 9 14 9H23"
  else if (type === 0 || type === 7) d = "M1 9H5C9 9 8 3 13 3H23"
  else if (type === 1 || type === 8) d = "M1 3H11C16 3 15 9 19 9H23"
  return (
    <svg viewBox="0 0 24 12" className={cn("h-2.5 w-5 shrink-0", className)} aria-hidden="true">
      <path d={d} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function setBandField(draft: Draft<EqConfig>, index: number, field: BandField, value: number) {
  const band = draft.bands[index] as Draft<Band> | undefined
  if (!band) return
  band[field] = value
}

function valuesDiffer(a: number, b: number) {
  return Math.abs(a - b) > 1e-9
}

export interface BandInspectorProps {
  configId: string
  config: EqConfig
  baselineConfig: EqConfig | null
  selectedBandIndex: number
  readOnly: boolean
}

export function BandSelector({ config, baselineConfig, selectedBandIndex }: Pick<BandInspectorProps, "config" | "baselineConfig" | "selectedBandIndex">) {
  const { t } = useI18n()
  return (
    <div className="flex h-[43px] min-w-0 items-stretch" role="group" aria-label={t("eq.bandSelectorAria")}>
      {config.bands.map((band, index) => {
        const selected = index === selectedBandIndex
        const base = baselineConfig?.bands[index]
        const info = filterTypeInfo(band.iir_type)
        const isOrder = info.gainMode === "order"
        const modified = base
          ? valuesDiffer(band.freq, base.freq)
            || valuesDiffer(band.gain_db, base.gain_db)
            || (info.usesQ && valuesDiffer(band.q, base.q))
            || band.iir_type !== base.iir_type
          : valuesDiffer(band.gain_db, 0) || valuesDiffer(band.freq, 1000)
        const gainText = isOrder
          ? `O${Math.round(band.gain_db)}`
          : `${band.gain_db > 0 ? "+" : band.gain_db < 0 ? "−" : ""}${Math.abs(band.gain_db).toFixed(1)}`
        const ariaLabel = isOrder
          ? t("eq.bandAriaOrder", {
              index: index + 1,
              freq: formatFreqShort(band.freq),
              order: Math.round(band.gain_db),
            })
          : t("eq.bandAria", {
              index: index + 1,
              freq: formatFreqShort(band.freq),
              gain: formatSigned(band.gain_db),
            })
        return (
          <button key={index} type="button" aria-pressed={selected}
            aria-label={ariaLabel}
            onClick={() => useStudioStore.getState().selectBand(index)}
            className={cn("relative flex h-full min-w-0 flex-1 flex-col justify-center gap-1 border-0 border-r border-[#252927] px-2 text-left text-[9px] tabular-nums outline-none focus-visible:ring-1 focus-visible:ring-ring",
              selected ? "bg-transparent text-foreground shadow-[inset_0_2px_0_#c77be0]" : "text-muted-foreground hover:bg-accent/40 hover:text-foreground")}>
            <span className="flex w-full items-center justify-between leading-none"><span className={cn("font-mono font-semibold", selected && "text-primary")}>{String(index + 1).padStart(2, "0")}</span><BandGlyph type={band.iir_type} className={cn(!hasResponseModel(band) && "opacity-45", selected && "text-primary")} /></span>
            <span className="flex justify-between gap-1 leading-none"><span className="truncate">{formatFreqShort(band.freq)}</span><span className="shrink-0">{gainText}</span></span>
            {modified ? <span className="absolute right-1 top-1 size-1 rounded-full bg-primary" /> : null}
          </button>
        )
      })}
    </div>
  )
}

export function BandInspector({
  configId,
  config,
  baselineConfig,
  selectedBandIndex,
  readOnly,
}: BandInspectorProps) {
  const { t } = useI18n()
  const selectedBand = config.bands[selectedBandIndex] ?? null
  const baselineBand = baselineConfig?.bands[selectedBandIndex] ?? null

  const baseGlobal = baselineConfig?.global_gain ?? CONTROL_DEFAULTS.global_gain
  const globalModified = valuesDiffer(config.global_gain, baseGlobal)

  const begin = () => useStudioStore.getState().beginEdit()
  const end = () => useStudioStore.getState().commitEdit()

  const liveBand = (field: BandField, value: number) => {
    if (field === "q" && selectedBand && !filterTypeInfo(selectedBand.iir_type).usesQ) return
    const next = quantizeBandField(field, value, selectedBand?.iir_type)
    useStudioStore.getState().liveUpdateConfig(configId, (draft) => {
      setBandField(draft, selectedBandIndex, field, next)
    })
  }

  const resetBandField = (field: BandField, fallback: number) => {
    if (readOnly) return
    if (field === "q" && selectedBand && !filterTypeInfo(selectedBand.iir_type).usesQ) return
    let value = Number.isFinite(fallback) ? fallback : CONTROL_DEFAULTS[field]
    if (field === "gain_db" && selectedBand && isOrderBandType(selectedBand.iir_type)) {
      value = quantizeOrder(value)
    }
    useStudioStore.getState().applyConfigEdit(configId, (draft) => {
      setBandField(draft, selectedBandIndex, field, value)
    })
  }

  const liveGlobal = (value: number) => {
    useStudioStore.getState().liveUpdateConfig(configId, (draft) => {
      draft.global_gain = value
    })
  }

  const resetGlobal = () => {
    if (readOnly) return
    useStudioStore.getState().applyConfigEdit(configId, (draft) => {
      draft.global_gain = baseGlobal
    })
  }

  const changeType = (raw: string) => {
    if (readOnly) return
    const type = Number(raw)
    useStudioStore.getState().applyConfigEdit(configId, (draft) => {
      setBandField(draft, selectedBandIndex, "iir_type", type)
      const band = draft.bands[selectedBandIndex]
      if (band && isOrderBandType(type)
          && (!Number.isInteger(band.gain_db) || band.gain_db < UI_RANGES.orderMin || band.gain_db > UI_RANGES.orderMax)) {
        band.gain_db = quantizeOrder(band.gain_db)
      }
    })
  }

  const bandFieldValue = (field: BandField): number => {
    if (!selectedBand) return CONTROL_DEFAULTS[field]
    return selectedBand[field]
  }

  const bandFieldBase = (field: BandField): number => {
    if (baselineBand) return baselineBand[field]
    return CONTROL_DEFAULTS[field]
  }

  const bandFieldModified = (field: BandField): boolean =>
    valuesDiffer(bandFieldValue(field), bandFieldBase(field))

  const typeInfo = selectedBand ? filterTypeInfo(selectedBand.iir_type) : null

  return (
    <div className="flex h-[145px] w-full shrink-0 flex-col border-t border-border bg-[#111313] px-2 py-1">
      <div className="flex min-h-0 flex-1 items-center gap-2">
      {selectedBand && typeInfo ? <div className="flex w-24 shrink-0 flex-col gap-1 border-r border-border pr-2">
        <span className="font-mono text-[10px] text-primary">BAND {String(selectedBandIndex + 1).padStart(2, "0")}</span>
        <span className="text-[9px] text-muted-foreground">
          {formatFreqShort(selectedBand.freq)} ·{" "}
          {typeInfo.gainMode === "order"
            ? t("eq.orderValue", { order: Math.round(selectedBand.gain_db) })
            : `${formatSigned(selectedBand.gain_db, 1)} dB`}
        </span>
      </div> : null}
      {/* Selected band */}
      {selectedBand && typeInfo ? (
        <div className="flex min-w-0 flex-1 items-center gap-0">
        <div className="flex w-[182px] shrink-0 flex-col gap-1 border-r border-border pr-2">
            <span className="text-[9px] uppercase tracking-widest text-muted-foreground">{t("eq.filterType")}</span>
            <div data-mod-field="iir_type" className="grid grid-cols-5 grid-rows-2 gap-px rounded-xs">
              {FILTER_TYPES.map((item) => <button key={item.value} type="button" disabled={readOnly} aria-label={item.label} aria-pressed={item.value === selectedBand.iir_type} onClick={() => changeType(String(item.value))} className={cn("flex h-[34px] w-full min-w-0 flex-col items-center justify-center gap-0.5 border-b border-transparent text-[8px] leading-none", item.value === selectedBand.iir_type ? "border-b-[#91d7a0] bg-[#91d7a0] text-[#111711]" : "text-muted-foreground hover:bg-accent/50 hover:text-foreground", readOnly && "opacity-50")}><BandGlyph type={item.value} className="h-2.5 w-5" /><span className="font-mono">{["HP", "LP", "PK", "HS", "LS", "HSQ", "LSQ", "HP+", "LP+"][item.value] ?? item.value}</span></button>)}
            </div>
          </div>
          <div role="group" aria-label={t("eq.bandControlsAria")} className="mx-auto flex min-w-[276px] flex-none items-center justify-center">
          <Knob
            fieldKey="freq"
            label={t("eq.frequency")} ariaLabel={t("eq.frequencyAria")} title={t("eq.frequencyTitle")} value={bandFieldValue("freq")}
            min={UI_RANGES.freqMin} max={UI_RANGES.freqMax} step={1} log unit="Hz"
            format={(v) => Math.round(v).toLocaleString("en-US")} defaultValue={bandFieldBase("freq")}
            modified={bandFieldModified("freq")} disabled={readOnly} size={51} onBegin={begin}
            onLive={(v) => liveBand("freq", v)} onEnd={end}
            onReset={() => resetBandField("freq", bandFieldBase("freq"))} />
          <Knob
            fieldKey="gain_db"
            label={typeInfo.gainMode === "order" ? t("eq.order") : t("eq.gain")}
            ariaLabel={typeInfo.gainMode === "order" ? t("eq.orderAria") : t("eq.gainAria")}
            title={typeInfo.gainMode === "order" ? t("eq.orderTitle") : typeInfo.usesGain ? t("eq.gainTitle") : t("eq.gainDisabledTitle")}
            value={bandFieldValue("gain_db")}
            min={typeInfo.gainMode === "order" ? UI_RANGES.orderMin : UI_RANGES.gainMin}
            max={typeInfo.gainMode === "order" ? UI_RANGES.orderMax : UI_RANGES.gainMax}
            step={typeInfo.gainMode === "order" ? 1 : 0.1}
            bipolar={typeInfo.gainMode !== "order"}
            unit={typeInfo.gainMode === "order" ? "" : "dB"}
            format={typeInfo.gainMode === "order" ? (v) => String(Math.round(v)) : (v) => formatSigned(v, 1)}
            defaultValue={bandFieldBase("gain_db")}
            modified={bandFieldModified("gain_db")} disabled={readOnly || !typeInfo.usesGain} size={51} onBegin={begin}
            onLive={(v) => liveBand("gain_db", v)} onEnd={end}
            onReset={() => resetBandField("gain_db", bandFieldBase("gain_db"))} />
          <Knob
            fieldKey="q"
            label={typeInfo.usesQ
              ? (typeInfo.qIsSlope ? t("eq.slopeLabel") : t("eq.qLabel"))
              : t("eq.qIgnoredLabel")}
            ariaLabel={typeInfo.usesQ
              ? (typeInfo.qIsSlope ? t("eq.slopeAria") : t("eq.qAria"))
              : t("eq.qDisabledTitle")}
            title={typeInfo.usesQ
              ? (typeInfo.qIsSlope ? t("eq.slopeTitle") : t("eq.qTitle"))
              : t("eq.qDisabledTitle")}
            value={bandFieldValue("q")}
            min={UI_RANGES.qMin} max={UI_RANGES.qMax} step={0.01} log format={(v) => formatQ(v)}
            defaultValue={bandFieldBase("q")} modified={bandFieldModified("q")}
            disabled={readOnly || !typeInfo.usesQ} size={51} onBegin={begin}
            onLive={(v) => liveBand("q", v)} onEnd={end}
            onReset={() => resetBandField("q", bandFieldBase("q"))} />
          </div>
        </div>
      ) : <div className="flex-1 text-center text-[11px] text-muted-foreground">{t("eq.selectBandPrompt")}</div>}
      <div className="flex shrink-0 items-center border-l border-border pl-2">
        <Knob
          fieldKey="global_gain"
          label={t("eq.global")}
          ariaLabel={t("eq.globalGainAria")}
          value={config.global_gain}
          min={UI_RANGES.globalMin}
          max={UI_RANGES.globalMax}
          step={0.1}
          unit="dB"
          format={(v) => formatSigned(v, 1)}
          defaultValue={baseGlobal}
          modified={globalModified}
          disabled={readOnly}
          size={51}
          onBegin={begin}
          onLive={liveGlobal}
          onEnd={end}
          onReset={resetGlobal}
        />
      </div>
      </div>

    </div>
  )
}

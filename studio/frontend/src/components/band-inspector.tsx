import type { Draft } from "immer"
import { InfoIcon } from "lucide-react"

import { Knob } from "@/components/knob"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { useI18n } from "@/i18n"
import {
  CONTROL_DEFAULTS,
  FILTER_TYPES,
  UI_RANGES,
  filterTypeInfo,
  quantizeBandField,
  type BandField,
} from "@/lib/eq"
import { formatFreqShort, formatQ, formatSigned } from "@/lib/format"
import type { Band, EqConfig } from "@/lib/types"
import { cn } from "@/lib/utils"
import { useStudioStore } from "@/store/studio"

function BandGlyph({ type, className }: { type: number; className?: string }) {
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
    <div className="grid min-w-0 grid-cols-6 @min-[760px]:grid-cols-12 gap-1.5" role="group" aria-label={t("eq.bandSelectorAria")}>
      {config.bands.map((band, index) => {
        const selected = index === selectedBandIndex
        const base = baselineConfig?.bands[index]
        const modified = base
          ? valuesDiffer(band.freq, base.freq) || valuesDiffer(band.gain_db, base.gain_db) || valuesDiffer(band.q, base.q) || band.iir_type !== base.iir_type
          : valuesDiffer(band.gain_db, 0) || valuesDiffer(band.freq, 1000)
        const info = filterTypeInfo(band.iir_type)
        const gainText = `${band.gain_db > 0 ? "+" : band.gain_db < 0 ? "−" : ""}${Math.abs(band.gain_db).toFixed(1)}`
        return (
          <button key={index} type="button" aria-pressed={selected}
            aria-label={t("eq.bandAria", { index: index + 1, freq: formatFreqShort(band.freq), gain: formatSigned(band.gain_db) })}
            title={t("eq.bandTitle", {
              type: info.label,
              freq: formatFreqShort(band.freq),
              gain: formatSigned(band.gain_db),
              q: formatQ(band.q),
              unplotted: info.computed ? "" : t("eq.unplottedSuffix"),
            })}
            onClick={() => useStudioStore.getState().selectBand(index)}
            className={cn("flex h-8 min-w-0 flex-col justify-between rounded-md border px-1.5 py-1 text-left text-[9px] tabular-nums outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
              selected ? "border-primary/70 bg-primary/10 text-foreground" : "border-border/75 bg-background text-muted-foreground hover:bg-accent/60 hover:text-foreground")}>
            <span className="flex w-full items-center justify-between leading-none"><span className={cn("font-mono font-semibold", selected && "text-primary")}>{String(index + 1).padStart(2, "0")}</span><BandGlyph type={band.iir_type} className={cn(!info.computed && "opacity-45", selected && "text-primary")} />{modified ? <span className="size-1 rounded-full bg-primary" /> : null}</span>
            <span className="flex justify-between gap-1 leading-none"><span className="truncate">{formatFreqShort(band.freq)}</span><span className="shrink-0">{gainText}</span></span>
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
    const next = quantizeBandField(field, value)
    useStudioStore.getState().liveUpdateConfig(configId, (draft) => {
      setBandField(draft, selectedBandIndex, field, next)
    })
  }

  const resetBandField = (field: BandField, fallback: number) => {
    if (readOnly) return
    const value = Number.isFinite(fallback) ? fallback : CONTROL_DEFAULTS[field]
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
    <div className="flex w-[240px] shrink-0 flex-col gap-1 overflow-y-auto border-l border-border bg-card/55 p-2 studio-scroll">
      {/* Global gain */}
      <div className="flex items-center gap-2 border-b border-border/70 pb-1">
        <Knob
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
          size={44}
          onBegin={begin}
          onLive={liveGlobal}
          onEnd={end}
          onReset={resetGlobal}
          title={t("eq.globalGainTitle")}
        />
      </div>

      {/* Selected band */}
      {selectedBand && typeInfo ? (
        <div className="flex flex-col gap-1">
          <div className="flex flex-col gap-0.5">
            <div className="flex items-center gap-2 border-b border-border/50 py-0.5">
            <Knob
              label={t("eq.frequency")}
              ariaLabel={t("eq.frequencyAria")}
              value={bandFieldValue("freq")}
              min={UI_RANGES.freqMin}
              max={UI_RANGES.freqMax}
              step={1}
              log
              unit="Hz"
              format={(v) => Math.round(v).toLocaleString("en-US")}
              defaultValue={bandFieldBase("freq")}
              modified={bandFieldModified("freq")}
              disabled={readOnly}
              size={44}
              onBegin={begin}
              onLive={(v) => liveBand("freq", v)}
              onEnd={end}
              onReset={() => resetBandField("freq", bandFieldBase("freq"))}
              title={t("eq.frequencyTitle")}
            />
            <div className="min-w-0 flex-1 text-[11px] text-muted-foreground">{t("eq.frequency")}</div></div>
            <div className="flex items-center gap-2 border-b border-border/50 py-0.5">
            <Knob
              label={t("eq.gain")}
              ariaLabel={t("eq.gainAria")}
              value={bandFieldValue("gain_db")}
              min={UI_RANGES.gainMin}
              max={UI_RANGES.gainMax}
              step={0.1}
              bipolar
              unit="dB"
              format={(v) => formatSigned(v, 1)}
              defaultValue={bandFieldBase("gain_db")}
              modified={bandFieldModified("gain_db")}
              disabled={readOnly}
              size={44}
              onBegin={begin}
              onLive={(v) => liveBand("gain_db", v)}
              onEnd={end}
              onReset={() => resetBandField("gain_db", bandFieldBase("gain_db"))}
              title={t("eq.gainTitle")}
            />
            <div className="min-w-0 flex-1 text-[11px] text-muted-foreground">{t("eq.gain")}</div></div>
            <div className="flex items-center gap-2 py-0.5">
            <Knob
              label={t("eq.qLabel")}
              ariaLabel={t("eq.qAria")}
              value={bandFieldValue("q")}
              min={UI_RANGES.qMin}
              max={UI_RANGES.qMax}
              step={0.01}
              log
              format={(v) => formatQ(v)}
              defaultValue={bandFieldBase("q")}
              modified={bandFieldModified("q")}
              disabled={readOnly || !typeInfo.usesQ}
              size={44}
              onBegin={begin}
              onLive={(v) => liveBand("q", v)}
              onEnd={end}
              onReset={() => resetBandField("q", bandFieldBase("q"))}
              title={typeInfo.usesQ ? t("eq.qTitle") : t("eq.qDisabledTitle")}
            />
            <div className="min-w-0 flex-1 text-[11px] text-muted-foreground">Q</div></div>
          </div>

          <div className="flex items-center justify-between gap-2">
            <span className="shrink-0 text-[11px] text-muted-foreground">{t("eq.filterType")}</span>
            <Select
              value={String(selectedBand.iir_type)}
              onValueChange={changeType}
              disabled={readOnly}
            >
              <SelectTrigger size="sm" className="h-7 min-w-0 flex-1 text-[11px]" aria-label={t("eq.filterType")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectGroup>
                  {FILTER_TYPES.map((item) => (
                    <SelectItem key={item.value} value={String(item.value)}>
                      <span className="font-mono text-[10px] text-muted-foreground">{item.value}</span>
                      {item.label}
                    </SelectItem>
                  ))}
                </SelectGroup>
              </SelectContent>
            </Select>
          </div>

          {!typeInfo.computed ? (
            <div className="flex items-start gap-1.5 rounded-md border border-border/70 bg-muted/35 px-2 py-1.5 text-[10px] leading-snug text-muted-foreground">
              <InfoIcon className="mt-px size-3 shrink-0 text-warning" />
              <span>{t("eq.unplottedNotice")}</span>
            </div>
          ) : null}
        </div>
      ) : (
        <div className="rounded-md border border-dashed border-border px-2 py-4 text-center text-[11px] text-muted-foreground">
          {t("eq.selectBandPrompt")}
        </div>
      )}
    </div>
  )
}

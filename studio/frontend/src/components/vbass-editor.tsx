import { AlertTriangleIcon, Power } from "lucide-react"

import { Knob } from "@/components/knob"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { useI18n } from "@/i18n"
import type { VBassConfig } from "@/lib/types"
import { VBASS_DEFAULTS, VBASS_NUMBER_FIELDS, VBASS_SWITCH_FIELDS } from "@/lib/vbass"
import { useStudioStore } from "@/store/studio"

function EffectSketch({ value, label }: { value: VBassConfig; label: string }) {
  const { t } = useI18n()
  const active = value.is_bypass === 0
  const harmonicScale = active ? (value.ratio / 100) * Math.max(0, (value.boost + 12) / 24) : 0
  const fundamentalHz = value.fc * 0.75
  const maxHz = 1000
  const xForHz = (hz: number) => 28 + (hz / maxHz) * 444
  const fundamentalX = xForHz(fundamentalHz)
  const secondX = xForHz(fundamentalHz * 2)
  const thirdX = xForHz(fundamentalHz * 3)
  const cutoffX = xForHz(value.fc)
  const showFundamental = !active || value.keep_low_freq !== 0
  const harmonicHeight = harmonicScale * 28
  return <div className="border border-border bg-[#0d0f0e] px-3 py-2">
    <div className="mb-1 flex items-center justify-between text-[9px] text-muted-foreground"><span>{label}</span><span>{active ? t("vbass.on") : t("vbass.sketch.bypass")}</span></div>
    <svg viewBox="0 0 500 80" className="h-[66px] w-full" role="img" aria-label={label} preserveAspectRatio="none">
      <path d="M28 58H472" fill="none" stroke="#292d2b" strokeWidth="1" />
      <path d={`M${cutoffX} 20V61`} stroke="#91d7a0" strokeWidth="1" strokeDasharray="3 3" />
      {showFundamental ? <line x1={fundamentalX} x2={fundamentalX} y1="58" y2="20" stroke="#abb1ad" strokeWidth="2" /> : null}
      {active && harmonicScale > 0 ? <><line x1={secondX} x2={secondX} y1="58" y2={58 - harmonicHeight * 0.68} stroke="#c77be0" strokeWidth="1.5" /><line x1={thirdX} x2={thirdX} y1="58" y2={58 - harmonicHeight * 0.42} stroke="#c77be0" strokeWidth="1.5" /></> : null}
      <path d={`M${fundamentalX} 58V62M${secondX} 58V62M${thirdX} 58V62`} stroke="#858c88" strokeWidth="1" />
      <text x="139" y="74" textAnchor="middle" fill="#858c88" fontSize="7">250</text><text x="250" y="74" textAnchor="middle" fill="#858c88" fontSize="7">500</text><text x="361" y="74" textAnchor="middle" fill="#858c88" fontSize="7">750</text><text x="472" y="74" textAnchor="end" fill="#858c88" fontSize="7">1000 Hz</text>
      <text x="28" y="18" fill="#858c88" fontSize="8">{t("vbass.sketch.low")}</text><text x="472" y="18" textAnchor="end" fill="#858c88" fontSize="8">{t("vbass.sketch.high")}</text>
    </svg>
  </div>
}

export function VBassEditor({ configId, label, readOnly, value }: { configId: string; label?: string; readOnly: boolean; value: VBassConfig | undefined }) {
  const { t } = useI18n()
  const displayLabel = label ?? t("vbass.title")
  const setVBassField = useStudioStore((state) => state.setVBassField)
  const beginEdit = useStudioStore((state) => state.beginEdit)
  const endEdit = useStudioStore((state) => state.commitEdit)
  const liveUpdate = useStudioStore((state) => state.liveUpdateVBassField)
  if (!value) return null

  return <div className="studio-scroll flex min-h-0 flex-1 flex-col overflow-y-auto bg-[#0a0b0b]">
    <div className="flex shrink-0 items-center gap-3 whitespace-nowrap border-b border-border bg-[#101212] px-3 py-1.5 text-[10px] text-muted-foreground">
      <button
        type="button"
        data-mod-field="is_bypass"
        aria-pressed={value.is_bypass === 0}
        disabled={readOnly}
        onClick={() => setVBassField(configId, "is_bypass", value.is_bypass === 0 ? 1 : 0)}
        className="flex h-6 items-center gap-1.5 border border-border bg-card px-2 font-medium text-muted-foreground disabled:opacity-60 aria-pressed:border-[#91d7a0] aria-pressed:bg-[#91d7a0] aria-pressed:text-[#111711]"
      >
        <Power size={12} />
        VBass · {t(value.is_bypass ? "vbass.off" : "vbass.on")}
      </button>
    </div>
    <div className="p-4">
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-3">
      <div className="border-b border-border pb-2"><h2 className="text-sm font-semibold">{t("vbass.title")}</h2><p className="text-xs text-muted-foreground">{displayLabel}</p></div>
      <EffectSketch value={value} label={t("vbass.effectSketch")} />
      <div className="grid gap-3 sm:grid-cols-2">
        {VBASS_SWITCH_FIELDS.map((field) => {
          const on = field.key === "is_bypass" ? value.is_bypass === 0 : value.keep_low_freq !== 0
          return <button key={field.key} type="button" data-mod-field={field.key} disabled={readOnly} aria-pressed={on} onClick={() => setVBassField(configId, field.key, value[field.key] === 0 ? 1 : 0)} className={`flex min-h-12 items-center justify-between border px-3 py-2 text-left disabled:opacity-50 ${on ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card text-muted-foreground"}`}>
            <span><span className={`block text-xs font-medium ${on ? "text-primary-foreground" : ""}`}>{field.label}</span><span className={`text-[10px] ${on ? "text-primary-foreground/80" : "text-muted-foreground"}`}>{field.description}</span></span><span className={`text-[10px] tabular-nums ${on ? "text-primary-foreground" : ""}`}>{on ? t("vbass.on") : t("vbass.off")}</span>
          </button>
        })}
      </div>
      <div role="group" aria-label={t("vbass.controlsAria")} className="flex flex-wrap items-stretch justify-center border-y border-border bg-[#111313] py-4">
        {VBASS_NUMBER_FIELDS.map((control) => <Knob key={control.key} fieldKey={control.key} label={control.label} ariaLabel={control.label} value={value[control.key]} min={control.min} max={control.max} step={1} unit={control.unit} format={(v) => String(Math.round(v))} defaultValue={VBASS_DEFAULTS[control.key]} disabled={readOnly} size={51} onBegin={beginEdit} onLive={(v) => liveUpdate(configId, control.key, Math.round(v))} onEnd={endEdit} onReset={() => setVBassField(configId, control.key, VBASS_DEFAULTS[control.key])} />)}
      </div>
      <Alert variant="warning" className="border-warning/40 bg-warning/10">
        <AlertTriangleIcon />
        <AlertTitle>{t("vbass.warningTitle")}</AlertTitle>
        <AlertDescription className="text-foreground/85">{t("vbass.warningBody")}</AlertDescription>
      </Alert>
    </div>
    </div>
  </div>
}

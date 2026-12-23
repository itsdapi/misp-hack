import { useEffect, useState } from "react"

import { Input } from "@/components/ui/input"
import { useI18n } from "@/i18n"
import type { VBassConfig } from "@/lib/types"
import { VBASS_NUMBER_FIELDS, VBASS_SWITCH_FIELDS } from "@/lib/vbass"
import { useStudioStore } from "@/store/studio"

export function VBassEditor({
  configId,
  label,
  readOnly,
  value,
}: {
  configId: string
  label?: string
  readOnly: boolean
  value: VBassConfig | undefined
}) {
  const { t } = useI18n()
  const displayLabel = label ?? t("vbass.title")
  const setVBassField = useStudioStore((state) => state.setVBassField)
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  useEffect(() => setDrafts({}), [configId, value])
  if (!value) return null

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto bg-background p-5">
      <div className="mx-auto flex w-full max-w-3xl flex-col gap-5">
        <div className="border-b border-border pb-3">
          <h2 className="text-sm font-semibold">{t("vbass.title")}</h2>
          <p className="text-xs text-muted-foreground">{displayLabel}</p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {VBASS_SWITCH_FIELDS.map((field) => {
            // is_bypass is inverted on the wire (0 = enabled, 1 = disabled).
            const on = field.key === "is_bypass" ? value.is_bypass === 0 : value.keep_low_freq !== 0
            return (
              <button
                key={field.key}
                type="button"
                disabled={readOnly}
                aria-pressed={on}
                onClick={() => setVBassField(configId, field.key, value[field.key] === 0 ? 1 : 0)}
                className="flex items-center justify-between rounded-lg border border-border bg-card p-4 text-left hover:bg-accent/40 disabled:opacity-50"
              >
                <span><span className="block text-sm font-medium">{field.label}</span><span className="text-xs text-muted-foreground">{field.description}</span></span>
                <span className="text-xs tabular-nums text-muted-foreground">{on ? t("vbass.on") : t("vbass.off")}</span>
              </button>
            )
          })}
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          {VBASS_NUMBER_FIELDS.map((control) => (
            <label key={control.key} className="flex flex-col gap-2 rounded-lg border border-border bg-card p-4">
              <span className="text-xs font-medium text-muted-foreground">{control.label}</span>
              <span className="flex items-center gap-2">
                <Input type="number" step={1} min={control.min} max={control.max} disabled={readOnly}
                  value={drafts[control.key] ?? String(Math.round(value[control.key]))}
                  onChange={(event) => {
                    const raw = event.target.value
                    setDrafts((current) => ({ ...current, [control.key]: raw }))
                    if (raw === "" || raw === "-" || raw === "+") return
                    const next = Number(raw)
                    if (Number.isFinite(next) && Number.isInteger(next) && next >= control.min && next <= control.max) setVBassField(configId, control.key, next)
                  }}
                  onBlur={() => setDrafts((current) => { const next = { ...current }; delete next[control.key]; return next })}
                  className="h-9 font-mono tabular-nums" />
                <span className="text-xs text-muted-foreground">{control.unit}</span>
              </span>
            </label>
          ))}
        </div>
      </div>
    </div>
  )
}

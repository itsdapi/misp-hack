import { useState } from "react"
import { useI18n } from "@/i18n"
import type { MDRC } from "@/lib/dynamics"
import { freqToNorm, normToFreq } from "@/lib/eq"
import { clamp } from "@/lib/utils"
import { useStudioStore } from "@/store/studio"
import { crossoverBounds, resetCrossoverFrequency } from "@/lib/point-reset"
import { bandColors } from "./dynamics-graph"

type Props = { id: string; value: MDRC; readOnly: boolean; index: number; select: (i: number) => void }

export function DynamicsSplit({ id, value, readOnly, index, select }: Props) {
  const { t } = useI18n()
  const [dragging, setDragging] = useState<"low_freq" | "high_freq" | null>(null)
  const [hovered, setHovered] = useState<typeof dragging>(null)
  const visible = dragging ?? hovered
  const edit = useStudioStore(s => s.editDynamics)
  const base = useStudioStore(s => {
    const entry = s.baseline?.configs[id]
    return entry?.kind === "mdrc" ? entry.value : undefined
  })
  const commit = useStudioStore(s => s.commitEdit)
  const cancel = useStudioStore(s => s.cancelEdit)
  const fields = value.way_num === 3 ? ["low_freq", "high_freq"] as const : ["low_freq"] as const
  const stops = [0, ...fields.map(k => freqToNorm(value[k], 10, 24000) * 100), 100]
  return <div className="relative mx-5 h-7 shrink-0 border-y border-border">
    {stops.slice(1).map((end, i) => {
      const band = i === fields.length ? 2 : i
      const color = bandColors[band]
      return <button key={band} onClick={() => select(band)} aria-pressed={index === band}
        className="absolute inset-y-0 truncate text-[10px] hover:brightness-150"
        style={{ left: stops[i] + "%", width: end - stops[i] + "%", color,
          background: color + (index === band ? "36" : "15"), boxShadow: "inset 0 -2px " + color }}>
        {end - stops[i] > 20 && [t("dyn.low"), t("dyn.mid"), t("dyn.high")][band]}
      </button>
    })}
    {fields.map((k, i) => {
      const [min, max] = crossoverBounds(value, k)
      const update = (v: number, live = false) => edit(id, config => {
        if ("way_num" in config) config[k] = clamp(Math.round(v), min, max)
      }, live)
      return <button key={k} role="slider" aria-label={t(`dyn.${k}`)} aria-valuemin={min}
        aria-valuemax={max} aria-valuenow={value[k]} aria-valuetext={`${value[k]} Hz`} disabled={readOnly}
        title={t("ui.doubleClickReset")}
        className="absolute inset-y-0 w-4 -translate-x-1/2 cursor-ew-resize touch-none border-x border-[#858b87] bg-[#292e2c] text-[10px] leading-none text-white hover:bg-primary"
        style={{ left: stops[i + 1] + "%" }}
        onDoubleClick={e => {
          e.preventDefault()
          e.stopPropagation()
          if (readOnly) return
          edit(id, config => {
            if ("way_num" in config) resetCrossoverFrequency(config, k, base)
          })
        }}
        onPointerEnter={e => { if (e.pointerType === "mouse") setHovered(k) }}
        onPointerLeave={() => setHovered(null)}
        onKeyDown={e => {
          if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
            e.preventDefault()
            update(value[k] + (e.key === "ArrowLeft" ? -1 : 1) * (e.shiftKey ? 10 : 1))
          }
        }}
        onPointerDown={e => {
          if (e.button !== 0 || !e.isPrimary) return
          e.currentTarget.setPointerCapture(e.pointerId)
          setDragging(k)
        }}
        onPointerMove={e => {
          if (!e.currentTarget.hasPointerCapture(e.pointerId)) return
          const rect = e.currentTarget.parentElement!.getBoundingClientRect()
          update(normToFreq((e.clientX - rect.left) / rect.width, 10, 24000), true)
        }}
        onPointerCancel={() => { setDragging(null); cancel() }}
        onLostPointerCapture={() => { setDragging(null); commit() }}>Ⅱ</button>
    })}
    {fields.map((k, i) => <div key={k} role="tooltip" aria-hidden={visible !== k}
      className="pointer-events-none absolute bottom-full z-10 mb-1.5 w-20 -translate-x-1/2 bg-primary py-1 text-center font-mono text-[11px] font-semibold tabular-nums text-primary-foreground shadow-md transition-[opacity,translate] duration-150 ease-out aria-hidden:translate-y-1 aria-hidden:opacity-0 motion-reduce:transition-none"
      style={{ left: `clamp(40px, ${stops[i + 1]}%, 100% - 40px)` }}>
      {value[k]} Hz
    </div>)}
  </div>
}

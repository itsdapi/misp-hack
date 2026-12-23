import { PowerIcon, UsbIcon } from "lucide-react"

import { useI18n } from "@/i18n"

export function ConnectionStepsStepper() {
  const { t } = useI18n()
  const steps: Array<{ icon: typeof PowerIcon; title: string; hint?: string }> = [
    { icon: PowerIcon, title: t("hw.flow.powerOff") },
    { icon: UsbIcon, title: t("hw.flow.plugUsb"), hint: t("hw.flow.usbReady") },
  ]

  return (
    <ol
      aria-label={t("hw.flow.aria")}
      className="flex w-full max-w-[440px] items-start justify-center"
    >
      {steps.map((step, index) => {
        const Icon = step.icon
        const last = index === steps.length - 1
        return (
          <li
            key={step.title}
            className={last ? "flex shrink-0 flex-col items-center gap-1.5" : "flex flex-1 items-start"}
          >
            <div className="flex w-[150px] flex-col items-center gap-1.5 text-center">
              <span className="flex size-6 items-center justify-center rounded-full border border-primary/30 bg-primary/10 text-[10px] font-semibold text-primary">
                {index + 1}
              </span>
              <span className="flex items-center gap-1 text-[11px] font-medium text-foreground">
                <Icon className="size-3.5 text-primary" />
                {step.title}
              </span>
              {step.hint ? (
                <span className="text-[9.5px] leading-relaxed text-muted-foreground">{step.hint}</span>
              ) : null}
            </div>
            {last ? null : <span aria-hidden className="mt-3 h-px flex-1 bg-border" />}
          </li>
        )
      })}
    </ol>
  )
}

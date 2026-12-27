import { BookOpenIcon } from "lucide-react"

import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { useI18n } from "@/i18n"
import { useStudioStore } from "@/store/studio"

export function UserGuideDialog() {
  const { t } = useI18n()
  const open = useStudioStore((state) => state.userGuideOpen)
  const dismissUserGuide = useStudioStore((state) => state.dismissUserGuide)

  return (
    <AlertDialog open={open}>
      <AlertDialogContent className="gap-0 overflow-hidden p-0 sm:max-w-2xl">
        <AlertDialogHeader className="gap-1.5 border-b border-border px-5 py-4">
          <AlertDialogTitle className="flex items-center gap-2">
            <BookOpenIcon className="size-4 text-primary" aria-hidden="true" />
            {t("userGuide.title")}
          </AlertDialogTitle>
          <AlertDialogDescription>{t("userGuide.description")}</AlertDialogDescription>
        </AlertDialogHeader>

        <div
          role="document"
          tabIndex={0}
          aria-label={t("userGuide.contentAria")}
          className="max-h-[min(52vh,420px)] overflow-y-auto px-5 py-4 text-[13px] leading-relaxed text-foreground/85 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring/40"
        >
          <h3 className="mb-3 text-sm font-semibold tracking-tight text-foreground">
            {t("userGuide.docTitle")}
          </h3>
          <div className="space-y-4">
            <section className="space-y-1">
              <h4 className="font-semibold text-foreground">{t("userGuide.riskTitle")}</h4>
              <p className="whitespace-pre-line text-muted-foreground">{t("userGuide.riskBody")}</p>
            </section>
            <section className="space-y-1">
              <h4 className="font-semibold text-foreground">{t("userGuide.scopeTitle")}</h4>
              <p className="whitespace-pre-line text-muted-foreground">{t("userGuide.scopeBody")}</p>
            </section>
            <section className="space-y-1">
              <h4 className="font-semibold text-foreground">{t("userGuide.usageTitle")}</h4>
              <p className="whitespace-pre-line text-muted-foreground">{t("userGuide.usageBody")}</p>
            </section>
            <section className="space-y-1">
              <h4 className="font-semibold text-foreground">{t("userGuide.tuningTitle")}</h4>
              <p className="whitespace-pre-line text-muted-foreground">{t("userGuide.tuningBody")}</p>
            </section>
            <section className="space-y-1">
              <h4 className="font-semibold text-foreground">{t("userGuide.openSourceTitle")}</h4>
              <p className="whitespace-pre-line text-muted-foreground">{t("userGuide.openSourceBody")}</p>
            </section>
            <div className="space-y-1 border-t border-border pt-3 text-[11.5px] text-muted-foreground">
              <p>{t("userGuide.reopenHint")}</p>
              <p>{t("userGuide.feedbackHint")}</p>
            </div>
          </div>
        </div>

        <AlertDialogFooter className="border-t border-border px-5 py-3.5">
          <Button type="button" size="sm" onClick={dismissUserGuide}>
            {t("userGuide.confirm")}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

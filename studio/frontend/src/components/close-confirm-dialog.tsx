import { useState } from "react"

import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button, buttonVariants } from "@/components/ui/button"
import { useProjectActions } from "@/hooks/use-project-actions"
import { useI18n } from "@/i18n"
import { useStudioStore } from "@/store/studio"

function baseName(path: string) {
  return path.split(/[\\/]/).pop() ?? path
}

export function CloseConfirmDialog() {
  const { t } = useI18n()
  const intent = useStudioStore((state) => state.unsavedIntent)
  const actions = useProjectActions()
  const [saving, setSaving] = useState(false)
  const open = intent !== null

  let title = t("closeDialog.title.default")
  let description = t("closeDialog.desc.default")
  let discardLabel = t("closeDialog.discard.default")
  let saveLabel = t("closeDialog.save")

  if (intent?.type === "close-window") {
    title = t("closeDialog.title.closeWindow")
    description = t("closeDialog.desc.closeWindow")
    discardLabel = t("closeDialog.discard.closeWindow")
    saveLabel = t("closeDialog.save.closeWindow")
  } else if (intent?.type === "close-project") {
    title = t("closeDialog.title.closeProject")
    description = t("closeDialog.desc.closeProject")
    discardLabel = t("closeDialog.discard.closeProject")
    saveLabel = t("closeDialog.save.closeProject")
  } else if (intent?.type === "load-demo") {
    title = t("closeDialog.title.loadDemo")
    description = t("closeDialog.desc.loadDemo")
    discardLabel = t("closeDialog.discard.loadDemo")
    saveLabel = t("closeDialog.save.continue")
  } else if (intent?.type === "open-project") {
    title = intent.label
      ? t("closeDialog.title.openProjectNamed", { name: baseName(intent.label) })
      : t("closeDialog.title.openProject")
    description = t("closeDialog.desc.openProject")
    discardLabel = t("closeDialog.discard.openProject")
    saveLabel = t("closeDialog.save.continue")
  } else if (intent?.type === "import-firmware") {
    title = t("closeDialog.title.importFirmware")
    description = t("closeDialog.desc.importFirmware")
    discardLabel = t("closeDialog.discard.importFirmware")
    saveLabel = t("closeDialog.save.continue")
  }

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (!next && !saving) actions.cancelUnsaved()
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel
            type="button"
            className={buttonVariants({ variant: "outline", size: "sm" })}
            disabled={saving}
          >
            {t("closeDialog.continueEditing")}
          </AlertDialogCancel>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={saving}
            onClick={() => {
              void actions.discardAndContinue()
            }}
          >
            {discardLabel}
          </Button>
          <Button
            type="button"
            size="sm"
            disabled={saving}
            onClick={async () => {
              setSaving(true)
              try {
                await actions.saveAndContinue()
              } finally {
                setSaving(false)
              }
            }}
          >
            {saving ? t("closeDialog.saving") : saveLabel}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

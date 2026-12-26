import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { useI18n } from "@/i18n"

export function HardwareErrorDialog({
  title,
  error,
  onClose,
}: {
  title: string
  error: string | null
  onClose: () => void
}) {
  const { t } = useI18n()

  return (
    <AlertDialog open={error !== null} onOpenChange={(open) => !open && onClose()}>
      <AlertDialogContent className="sm:max-w-[640px]">
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
        </AlertDialogHeader>
        <AlertDialogDescription
          tabIndex={0}
          className="max-h-[55vh] select-text overflow-auto rounded-md bg-background p-3 text-left font-mono whitespace-pre-wrap wrap-anywhere"
        >
          {error}
        </AlertDialogDescription>
        <AlertDialogFooter>
          <AlertDialogCancel>{t("hw.dialog.close")}</AlertDialogCancel>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

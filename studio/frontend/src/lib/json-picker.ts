type PickerHandler = () => void

let currentHandler: PickerHandler | null = null

export function registerJsonPicker(handler: PickerHandler) {
  currentHandler = handler
  return () => {
    if (currentHandler === handler) currentHandler = null
  }
}

export function openJsonPicker() {
  currentHandler?.()
}

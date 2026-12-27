import { create } from "zustand"

type StudioTask = "openProject" | "importFirmware" | "saveProject" | "buildCopy" | "prepareFlash"
  | "extract" | "confirmFlash" | "snapshotList" | "snapshotAction"

export const useStudioTasks = create<Partial<Record<StudioTask, true | string>>>(() => ({}))

export async function runStudioTask<T>(
  task: StudioTask,
  run: () => Promise<T>,
  label: true | string = true,
): Promise<T | undefined> {
  if (useStudioTasks.getState()[task]) return
  useStudioTasks.setState({ [task]: label })
  try {
    return await run()
  } finally {
    useStudioTasks.setState({ [task]: undefined })
  }
}

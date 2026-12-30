import assert from "node:assert/strict"
import { readdirSync, readFileSync, statSync } from "node:fs"
import path from "node:path"
import test from "node:test"

import type { HardwareTask } from "@/lib/types"
import {
  canProbeConnection,
  releaseDeviceFlow,
  resetDeviceFlowsForTests,
  tryAcquireDeviceFlow,
} from "./device-guard.ts"

function task(stage: HardwareTask["stage"]): HardwareTask {
  return { kind: "flash", stage, jobPath: null, lines: [], message: "", error: null, warnings: [] }
}

const idle = { previewRunning: false, hardwareTask: null }

test("device flow lock covers picker/build windows and blocks preview vs flash/extract in both directions", () => {
  resetDeviceFlowsForTests()
  try {
    // Acquire flash before any store flag (simulating native file picker open).
    assert.equal(tryAcquireDeviceFlow("flash", idle), null)
    assert.equal(tryAcquireDeviceFlow("preview", idle), "hardware_running")
    assert.equal(tryAcquireDeviceFlow("extract", idle), "hardware_running")
    assert.equal(
      canProbeConnection({ connectionPhase: "idle", previewRunning: false, hardwareTask: null }),
      false
    )
    releaseDeviceFlow("flash")

    // Preview in flight blocks extract and flash.
    assert.equal(tryAcquireDeviceFlow("preview", idle), null)
    assert.equal(tryAcquireDeviceFlow("extract", idle), "preview_running")
    assert.equal(tryAcquireDeviceFlow("flash", idle), "preview_running")
    releaseDeviceFlow("preview")

    // Store-level hardwareTask active stages also block preview even without flow lock.
    for (const stage of ["preparing", "elevating", "running", "finishing"] as const) {
      assert.equal(tryAcquireDeviceFlow("preview", { previewRunning: false, hardwareTask: task(stage) }), "hardware_running")
    }
    // Terminal stages allow starting again.
    for (const stage of ["done", "error"] as const) {
      assert.equal(tryAcquireDeviceFlow("preview", { previewRunning: false, hardwareTask: task(stage) }), null)
      releaseDeviceFlow("preview")
    }

    // Serial probe in flight blocks starting Preview/Flash.
    assert.equal(tryAcquireDeviceFlow("preview", { ...idle, connectionPhase: "probing" }), "hardware_running")
  } finally {
    resetDeviceFlowsForTests()
  }
})

test("probeConnection is refused during preview, hardware tasks or active flows", () => {
  resetDeviceFlowsForTests()
  assert.equal(canProbeConnection({ connectionPhase: "idle", previewRunning: true, hardwareTask: null }), false)
  assert.equal(canProbeConnection({ connectionPhase: "idle", previewRunning: false, hardwareTask: task("running") }), false)
  assert.equal(canProbeConnection({ connectionPhase: "idle", previewRunning: false, hardwareTask: null }), true)
})

function collectSources(dir: string): string[] {
  const out: string[] = []
  for (const entry of readdirSync(dir)) {
    const full = path.join(dir, entry)
    if (statSync(full).isDirectory()) {
      out.push(...collectSources(full))
    } else if (/\.(ts|tsx)$/.test(entry) && !entry.endsWith(".test.ts")) {
      out.push(full)
    }
  }
  return out
}

test("structural boundary: hardware writes only originate from designated action modules and top-right buttons", () => {
  const srcRoot = process.env.MISP_FRONTEND_SRC ?? path.resolve(process.cwd(), "src")
  const files = collectSources(srcRoot)
  const rel = (file: string) => path.relative(srcRoot, file).replace(/\\/g, "/")

  const callersOf = (pattern: RegExp) =>
    files.filter((file) => pattern.test(readFileSync(file, "utf8"))).map(rel).sort()

  // 1. Only use-project-actions.ts invokes the worker "preview" op (RAM write).
  assert.deepEqual(
    callersOf(/\brequest(?:<[^>]+>)?\(\s*["']preview["']/),
    ["hooks/use-project-actions.ts"]
  )

  // 2. UI components never call worker preview/sound_flash_prepare/extract_prepare ops directly,
  //    never call runHardwareJob, and never open the flash confirmation dialog directly.
  const componentFiles = files.filter((file) => rel(file).startsWith("components/"))
  const componentHits = (pattern: RegExp) =>
    componentFiles.filter((file) => pattern.test(readFileSync(file, "utf8"))).map(rel).sort()

  assert.deepEqual(componentHits(/\brequest(?:<[^>]+>)?\(\s*["'](?:preview|sound_flash_prepare|extract_prepare)["']/), [])
  assert.deepEqual(componentHits(/\brunHardwareJob\s*\(/), [])
  assert.deepEqual(componentHits(/openHardwareDialog\(\s*["']flash["']/), [])
  assert.deepEqual(componentHits(/\b\.preview\s*\(/), ["components/toolbar.tsx"])
  assert.deepEqual(componentHits(/\bprepareFlash\s*\(/), ["components/toolbar.tsx"])
  assert.deepEqual(componentHits(/\bconfirmFlash\s*\(/), ["components/hardware-dialog.tsx"])

  // 3. Hooks layer confines device-job operations to use-hardware-actions.ts.
  assert.deepEqual(
    callersOf(/\brunHardwareJob\s*\(/).filter((p) => p.startsWith("hooks/")),
    ["hooks/use-hardware-actions.ts"]
  )
  assert.deepEqual(
    callersOf(/\brequest(?:<[^>]+>)?\(\s*["'](?:sound_flash_prepare|extract_prepare)["']/),
    ["hooks/use-hardware-actions.ts"]
  )
  assert.deepEqual(
    callersOf(/\brequest(?:<[^>]+>)?\(\s*["']sound_flash_(?:prepare|finish)["']/),
    ["hooks/use-hardware-actions.ts"]
  )
  // Manual software snapshots are created solely through the local snapshot hook.
  assert.deepEqual(
    callersOf(/\brequest(?:<[^>]+>)?\(\s*["']create_snapshot["']/),
    ["hooks/use-snapshot-actions.ts"]
  )
})

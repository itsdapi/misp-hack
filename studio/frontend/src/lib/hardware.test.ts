import assert from "node:assert/strict"
import test from "node:test"

import { setLocale } from "../i18n/index.ts"
import {
  classifyHardwareError,
  connectionHint,
  connectionLabel,
  hardwareJobRunError,
  routeProbeResult,
} from "./hardware.ts"

// These contract tests assert the original Chinese copy; switch language explicitly
// because detection follows the host locale when storage is unavailable.
setLocale("zh")

const INFO = {
  protocolVer: 2,
  progCrc: "crc",
  sdkName: "JL701N",
  pid: "MID",
  vid: "VID",
  max_buffer_size: 2048,
  support_node_merge: 1,
  comm_type: "USB",
}

test("routes ready basic-info result to connected state", () => {
  const connection = routeProbeResult({
    state: "ready",
    ports: ["COM5"],
    info: INFO,
  })
  assert.equal(connection.phase, "ready")
  assert.deepEqual(connection.ports, ["COM5"])
  assert.equal(connection.info?.sdkName, "JL701N")
  assert.equal(connectionLabel(connection.phase), "已连接")
  assert.match(connectionHint(connection), /实时调音/)
})

test("routes zero, multiple, busy, silent and error states distinctly", () => {
  assert.equal(routeProbeResult({ state: "not_found", ports: [], info: null }).phase, "not_found")
  assert.equal(
    routeProbeResult({ state: "multiple", ports: ["COM3", "COM4"], info: null }).phase,
    "multiple"
  )
  assert.equal(routeProbeResult({ state: "busy", ports: ["COM3"], info: null }).phase, "busy")
  assert.equal(routeProbeResult({ state: "silent", ports: ["COM3"], info: null }).phase, "silent")
  const failed = routeProbeResult({ state: "error", ports: [], info: null, error: "pyserial missing" })
  assert.equal(failed.phase, "error")
  assert.equal(failed.error, "pyserial missing")
  assert.match(connectionHint(failed), /pyserial missing/)
})

test("rejects malformed or incomplete ready results", () => {
  assert.equal(routeProbeResult(null).phase, "error")
  assert.equal(routeProbeResult({ state: "unknown" }).phase, "error")
  const incomplete = routeProbeResult({ state: "ready", ports: ["COM5"], info: null })
  assert.equal(incomplete.phase, "error")
  assert.equal(incomplete.info, null)
})

test("zero-port hint mentions power on and data cable", () => {
  const hint = connectionHint(routeProbeResult({ state: "not_found", ports: [], info: null }))
  assert.match(hint, /开机/)
  assert.match(hint, /数据/)
})

test("switches connection copy between Chinese and English", () => {
  setLocale("zh")
  const connection = routeProbeResult({ state: "ready", ports: ["COM5"], info: INFO })
  assert.equal(connectionLabel(connection.phase), "已连接")
  assert.match(connectionHint(connection), /实时调音/)

  setLocale("en")
  assert.equal(connectionLabel(connection.phase), "Connected")
  assert.match(connectionHint(connection), /live tuning/i)
  assert.equal(connectionLabel("not_found"), "Speaker not found")

  setLocale("zh")
  assert.equal(connectionLabel(connection.phase), "已连接")
})

test("preserves macOS, Linux and COM normal-mode serial port names", () => {
  setLocale("zh")
  for (const port of ["/dev/cu.usbmodem143101", "/dev/ttyACM0", "COM5"]) {
    const connection = routeProbeResult({ state: "ready", ports: [port], info: INFO })
    assert.equal(connection.phase, "ready")
    assert.deepEqual(connection.ports, [port])
  }
  const multiple = routeProbeResult({
    state: "multiple",
    ports: ["/dev/cu.usbmodem143101", "/dev/ttyACM0"],
    info: null,
  })
  assert.match(connectionHint(multiple), /\/dev\/cu\.usbmodem143101/)
  assert.match(connectionHint(multiple), /\/dev\/ttyACM0/)
})

test("classifies backend errors without operating-system-specific branches", () => {
  setLocale("zh")
  assert.match(classifyHardwareError("Permission denied by backend"), /权限不足/)
  assert.match(classifyHardwareError("Device connection preflight failed: cable"), /设备连接/)
  assert.match(classifyHardwareError("Readback differs"), /校验失败/)
  assert.equal(classifyHardwareError("  "), "硬件操作失败")
  assert.equal(classifyHardwareError("Connect exactly one speaker."), "Connect exactly one speaker.")
})

test("maps unified backend run errors and cancellation codes", () => {
  setLocale("zh")
  assert.equal(hardwareJobRunError({ ok: true }), null)
  assert.equal(
    hardwareJobRunError({ ok: false, code: "elevation_cancelled" }),
    "已取消管理员授权，未执行任何设备读取或写入操作。"
  )
  assert.equal(hardwareJobRunError({ ok: false, error: "helper missing" }), "helper missing")
  assert.equal(hardwareJobRunError({ ok: false }), "无法启动硬件任务。")
})

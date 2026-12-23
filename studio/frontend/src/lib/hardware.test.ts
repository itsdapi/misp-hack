import assert from "node:assert/strict"
import test from "node:test"

import { setLocale } from "../i18n/index.ts"
import { connectionHint, connectionLabel, routeProbeResult } from "./hardware.ts"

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

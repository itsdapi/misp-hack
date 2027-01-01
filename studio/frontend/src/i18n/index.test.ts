import assert from "node:assert/strict"
import test from "node:test"

import {
  formatList,
  getLocale,
  setLocale,
  subscribeLocale,
  t,
  translate,
  useI18n as _useI18n,
} from "./index.ts"
import { en } from "./messages/en.ts"
import { zh } from "./messages/zh.ts"

function placeholders(text: string) {
  return [...text.matchAll(/\{(\w+)\}/g)].map((match) => match[1]).sort()
}

test("Chinese and English dictionaries expose identical keys and placeholders", () => {
  const zhKeys = Object.keys(zh).sort()
  const enKeys = Object.keys(en).sort()
  assert.deepEqual(enKeys, zhKeys)
  for (const key of zhKeys) {
    assert.ok(zh[key as keyof typeof zh].trim().length > 0, `empty zh: ${key}`)
    assert.ok(en[key as keyof typeof en].trim().length > 0, `empty en: ${key}`)
    assert.deepEqual(
      placeholders(en[key as keyof typeof en]),
      placeholders(zh[key as keyof typeof zh]),
      `placeholder mismatch: ${key}`
    )
  }
})

test("advanced filters explain the order range in both languages", () => {
  for (const dictionary of [en, zh]) {
    assert.match(dictionary["eq.orderTitle"], /1–6/)
    assert.match(dictionary["eq.orderTitle"], /0/)
    assert.match(dictionary["eq.graphBandTitleOrder"], /\{order\}/)
  }
})

test("translates, interpolates and formats lists per locale", () => {
  setLocale("zh")
  assert.equal(getLocale(), "zh")
  assert.equal(t("mode.standard"), "标准")
  assert.equal(t("status.modifiedCount", { count: 3 }), "修改 3")
  assert.equal(formatList(["COM3", "COM4"]), "COM3、COM4")

  setLocale("en")
  assert.equal(getLocale(), "en")
  assert.equal(t("mode.standard"), "Standard")
  assert.equal(t("status.modifiedCount", { count: 3 }), "3 changes")
  assert.equal(formatList(["COM3", "COM4"]), "COM3, COM4")
  assert.equal(translate("project.openedNamed", { name: "demo" }, "zh"), "已打开「demo」")

  // Unknown placeholders are left intact rather than turning into "undefined".
  assert.equal(translate("status.modifiedCount", {}, "en"), "{count} changes")
  setLocale("zh")
})

test("notifies subscribers and supports idempotent locale updates", () => {
  setLocale("zh")
  let calls = 0
  const unsubscribe = subscribeLocale(() => {
    calls += 1
  })
  setLocale("zh")
  assert.equal(calls, 0)
  setLocale("en")
  assert.equal(calls, 1)
  setLocale("en")
  assert.equal(calls, 1)
  setLocale("zh")
  assert.equal(calls, 2)
  unsubscribe()
  setLocale("en")
  assert.equal(calls, 2)
  setLocale("zh")
})

test("hardware authorization copy explains system and terminal prompts", () => {
  const keys = [
    "hw.dialog.uacNotice",
    "hw.dialog.flashUacNotice",
    "hw.task.requestingExtract",
    "hw.task.requestingFlash",
    "userGuide.usageBody",
  ] as const

  setLocale("zh")
  for (const key of keys) {
    const text = t(key)
    assert.match(text, /系统提示/)
    assert.match(text, /终端/)
    assert.match(text, /密码/)
    assert.match(text, /不可见/)
    assert.match(text, /窗口/)
    assert.match(text, /USB|断开/)
  }

  setLocale("en")
  for (const key of keys) {
    const text = t(key)
    assert.match(text, /system .*prompt/i)
    assert.match(text, /terminal/i)
    assert.match(text, /password/i)
    assert.match(text, /hidden/i)
    assert.match(text, /window/i)
    assert.match(text, /USB|disconnect|connected/i)
  }
  assert.equal(t("settings.hardwareResult"), "Latest hardware task")
  setLocale("zh")
})

test("hardware and guide copy stays platform-neutral", () => {
  const forbidden = [
    ["win", "dows"].join(""),
    ["power", "shell"].join(""),
    ["u", "ac"].join(""),
    ["usb", "ipd"].join(""),
  ]
  for (const dictionary of [zh, en]) {
    for (const [key, value] of Object.entries(dictionary)) {
      if (!key.startsWith("hw.") && !key.startsWith("userGuide.")) continue
      for (const word of forbidden) {
        assert.equal(
          value.toLowerCase().includes(word),
          false,
          `${key} contains platform-specific text: ${word}`
        )
      }
    }
  }
})

void _useI18n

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

void _useI18n

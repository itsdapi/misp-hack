import { Minus, Play, Plus, Power } from "lucide-react"

import { useI18n } from "@/i18n"

export function SpeakerConnectionIllustration() {
  const { t } = useI18n()
  return (
    <svg
      viewBox="0 0 560 310"
      role="img"
      aria-labelledby="speaker-connection-title"
      className="h-auto w-full max-w-[480px]"
    >
      <title id="speaker-connection-title">{t("hw.illustration.title")}</title>
      <defs>
        <linearGradient id="speakerTop" x1="0" y1="0" x2="0.08" y2="1">
          <stop stopColor="#292b2c" />
          <stop offset="1" stopColor="#111314" />
        </linearGradient>
        <pattern id="speakerMesh" width="4" height="4" patternUnits="userSpaceOnUse">
          <path d="M0 0 4 4M4 0 0 4" stroke="#85898a" strokeWidth=".48" opacity=".48" />
          <circle cx="2" cy="2" r=".42" fill="#c2c5c5" opacity=".46" />
        </pattern>
      </defs>
      {/* Orthographic plan view: a single capsule body with continuous woven grille. */}
      <rect x="36" y="38" width="488" height="142" rx="10" fill="#0b0c0d" />
      <rect x="40" y="34" width="480" height="142" rx="10" fill="url(#speakerTop)" stroke="#3e4243" strokeWidth="1.5" />
      <rect x="46" y="40" width="468" height="130" rx="7" fill="url(#speakerMesh)" stroke="#4b4f50" strokeWidth=".8" />
      {/* Narrow orange top strip; four recessed controls occupy its right half. */}
      <rect x="54" y="91" width="452" height="28" rx="5" fill="#ed5a0a" stroke="#fa762b" strokeWidth="1" />
      <g fill="none" stroke="#fff0e4" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <g transform="translate(493 105) rotate(180)"><Power x="-7" y="-7" width="14" height="14" /></g>
        <g transform="translate(465 105) rotate(180)"><Minus x="-7" y="-7" width="14" height="14" /></g>
        <g transform="translate(435 105) rotate(180)"><Play x="-7" y="-7" width="14" height="14" /></g>
        <g transform="translate(405 105) rotate(180)"><Plus x="-7" y="-7" width="14" height="14" /></g>
      </g>
      {/* Port is exactly centered on the long edge; USB-C plug is shown seated. */}
      <rect x="267" y="166" width="26" height="9" rx="3" fill="#080909" stroke="#a8acad" strokeWidth="1" />
      <path d="M269 174v10q0 7 7 7h8q7 0 7-7v-10" fill="#c7cbcb" stroke="#777d7e" strokeWidth="1.2" />
      <rect x="272" y="176" width="16" height="12" rx="5" fill="#343839" stroke="#e4e6e6" strokeWidth=".8" />
      <path d="M280 190v120" fill="none" stroke="#c6c9c9" strokeWidth="5" strokeLinecap="round" />
      <path d="M279 192v118" fill="none" stroke="#eef0ef" strokeWidth="1" strokeLinecap="round" opacity=".65" />
    </svg>
  )
}

<p align="center">
  <img src="studio/src-tauri/icons/icon.png" alt="MISP Studio icon" width="112">
</p>

# misp-hack

Explore and tune the audio DSP in the **Xiaomi Sound Party (MDZ-39-DB) / 小米蓝牙音箱Pro**.
MISP Studio lets you edit EQ, preview changes over USB, and save tuning to the speaker.

> **WARNING: Use at your own risk.**
>
> I am not a professional embedded developer. Everything in this repository —
> the analysis, tools, patches, and flashing steps — was done or found using
> LLMs. I tested the documented flow on my own speaker, but I can't guarantee
> that it is correct, complete, or safe for your device. Flashing firmware can
> brick your speaker. Proceed only if you understand and accept that risk.

---

## Requirements

Currently, the flash backend and Studio only support Windows and macOS.
Linux support is still in development.

## Limitations

- Current support only covers modifying parameters of existing DSP nodes
  (including bypass and node-specific blocks).
- Custom node connections and topology editing have not been researched or
  implemented; the existing signal graph is treated as fixed.
- Fully custom DSP nodes are not supported yet.

---

## Studio

An easy way to tune, preview, and flash.

<p align="center">
  <img src="docs/misp-studio-screenshot.jpg" alt="MISP Studio screenshot" width="900">
</p>

---

## Contributing

Submit a pull request, report an issue, or start a discussion.

---

## If Your Speaker Is Bricked

There is still a chance to revive it. You will need a JL USB Updater v4.1:
set the voltage to 5V and turn switch 3 on. Connect the speaker, and there is
a chance you can get it into UBOOT mode. Always keep a backup of your speaker.

## Legal Notice

This project is released under the [MIT License](LICENSE). Third-party components remain under their own licenses. Vendor firmware, extracted resources, and the JieLi SDK reference under `reference/jl701n_soundbox_ref/` belong to their respective owners and are not covered by this license.

This is an independent, non-commercial hobbyist and research project, **not affiliated with or endorsed by** Xiaomi or JieLi. Use the tools and analysis only on devices you own or are authorized to modify, and in compliance with applicable laws. Nothing here is intended to circumvent copyright protection or DRM. If you are a rights holder and believe any material infringes your rights, please open an issue and it will be reviewed and removed promptly.

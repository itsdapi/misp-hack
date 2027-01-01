<p align="center">
  <img src="studio/src-tauri/icons/icon.png" alt="MISP Studio icon" width="112">
</p>

# misp-hack

Explore and tune the audio DSP in the **Xiaomi Sound Party (MDZ-39-DB)**.
MISP Studio lets you edit EQ, preview changes over USB and save tuning to the speaker.

> **Alpha** · Developed with LLM assistance and tested on limited hardware.
> Flashing can brick your speaker. Keep a verified backup before writing.

## Start here

- [MISP Studio releases](https://github.com/itsdapi/misp-hack/releases) · [Windows and macOS guide](studio/README.md)
- [Backup, flashing and recovery](docs/flash-and-validation.md)
- [Documentation](docs/README.md) · [EQ measurements](docs/eq-tail-analysis.md) · [Example patches](examples/)

To inspect the stock EQ offline, run this from the repository root with Python 3. No speaker is required.

```sh
python3 tools/stream_tool.py show reference/unpacked/files/stream.bin EQ77Media --all-modes
```

Independent project, unaffiliated with Xiaomi or JieLi. [MIT](LICENSE) · [Third-party rights and disclaimer](docs/README.md#legal-notice)

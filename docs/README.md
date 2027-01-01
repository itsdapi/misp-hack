# Xiaomi Sound Party 文档

**想看第 11、12 段的研究进度，直接读 [EQ 实测结论](eq-tail-analysis.md)。** 开头是结论和待验证的问题，展开页末的记录可查原始参数、测量方法和固件依据。

## 使用 Studio

- [MISP Studio 使用与开发](../studio/README.md) · Windows 和 macOS 安装、试听、调音与打包
- [备份、刷写和校验](flash-and-validation.md) · 涉及写入前先看这里
- [自定义提示音](custom-tones.md)

## 按问题查资料

| 想查什么 | 去哪里 |
|---|---|
| 音频经过哪些模块，低音和高音在哪里分开 | [Media 信号链](media-dsp-chain.md) |
| 某个节点的地址、大小和模式 | [节点速查表](media-dsp-chain.md#block-offsets) |
| 参数字段、单位及哪些模块可调 | [节点参数](media-adjustable-nodes.md) |
| USB 试听命令怎么发，设备返回什么 | [实时调音协议](live-tuning.md) |
| 原厂文件、哈希和二进制布局 | [stream.bin 格式](stream-format.md) |
| 用命令行修改参数并生成固件 | [编辑参数](stream-format.md#offline-editing) · [构建补丁](flash-and-validation.md#build-a-tuning-patch) |
| 管线拓扑与恢复 | [拓扑限制](stream-format.md#topology) · [恢复范围](flash-and-validation.md#recovery-limits) |
| USB DAC 的后续计划 | [USB DAC 方案](usb-dac-plan.md) |

范围为 MDZ-39-DB，芯片 JL7016C6。测量结论以各实验记录中的固件和模式为准。

## Legal notice

<details>
<summary>Legal notice, third-party licenses and disclaimer</summary>

Licensed under the [MIT License](../LICENSE). Third-party components keep their
own licenses (`jl-uboot-tool/`, `jl-misctools/` are MIT by Andrey Grigoryev;
vendored `crcmod` is MIT by Raymond L. Buvel and Craig McQueen). Vendor firmware dumps, extracted resources, and
the JieLi SDK reference under `reference/jl701n_soundbox_ref/` remain the property of
their respective owners and are not covered by this license.

This is an independent, non-commercial hobbyist and security-research project.
It is **not affiliated with, sponsored by, endorsed by, or authorized by**
Xiaomi Inc., ZhuHai Jieli Technology Co., Ltd., or any of their subsidiaries
or affiliates. Product names, trademarks, firmware, SDK code and other
proprietary materials referenced or included in this repository belong to
their respective owners and are used only for identification, interoperability,
educational, repair and research purposes. Such references do not imply any
endorsement or partnership.

The analysis and tools are intended solely for use on devices you own or are
otherwise legally authorized to modify, and for lawful purposes such as
interoperability, personal backup, repair and education. You are responsible
for complying with all applicable laws and agreements in your jurisdiction,
including copyright, trademark, consumer-protection, export-control and
warranty rules. Do not use this project for unauthorized access, commercial
redistribution of proprietary firmware, or any activity that infringes the
rights of others. Nothing in this repository is intended to circumvent
copyright protection or digital rights management.

Firmware dumps, extracted resources and reference files are included only as
technical reference material for research and preservation. If you are a
rights holder and believe any material in this repository infringes your
rights, please open an issue and the maintainer will review and remove the
material promptly.

This repository is provided "as-is", without warranty of any kind, and the
maintainer accepts no liability for damage to devices, data, or legal
consequences arising from its use. Nothing in this repository constitutes
legal advice.

</details>

# MISP Studio

适用于 Xiaomi Sound Party 的离线调音工具，支持 Windows x64 和 Apple Silicon Mac。

[下载安装包](https://github.com/itsdapi/misp-hack/releases) · [从源码运行](#从源码运行) · [构建安装包](#构建安装包) · [故障排查](#故障排查)

## 安装与使用

安装包自带 Python 和硬件助手。只想调音可以跳过开发环境。

| 平台 | 安装方法 |
|---|---|
| Windows x64 | 运行安装程序，或完整解压便携 ZIP 后启动 `misp-studio.exe`。保留同目录下的两个助手程序。 |
| macOS arm64 | 打开 DMG，将 MISP Studio 拖到「应用程序」。默认使用临时签名，未经 Apple 公证，系统可能限制运行。 |

1. **打开工程**。可以打开本地 JSON、导入固件或从音箱提取参数。标准和 BASS 模式可能共用同一份配置，修改时留意共享标识。
2. **调整与试听**。编辑只改变工作区。点击「试听」才会通过 USB 串口写入音箱的临时内存。此时音箱需要开机。
3. **保存或刷入**。保存 JSON 留在电脑上。刷入会改写音箱 Flash，有损坏设备的风险。先阅读[备份与恢复指南](../docs/flash-and-validation.md)，保留这台音箱的完整备份。

提取和刷入需要授权。Windows 会弹出 UAC，Mac 会打开系统终端。仅在系统终端输入管理员密码，输入时没有回显。任务完成前请勿关闭窗口、拔线或关机。编辑和试听无需管理员权限。

### EQ 和旧工程

- 第 11、12 段分别是高通和低通。支持 1–6 阶，设为 0 关闭。[查看实测结果](../docs/eq-tail-analysis.md)
- 试听会发送当前模式的全部可试听参数，每个 EQ 包含完整 12 段。
- 旁路开关仅在字段为 0 或 1 时可用。旧工程缺少 `is_bypass` 时，试听会跳过该 EQ 并给出警告。
- 标有「参考初值 · 修改后写入」的模块在旧工程中缺失，只有改动后才会保存或发送。撤销到参考值后会再次省略。
- 虚拟低音默认隐藏，可在设置中打开「显示未验证模块」。隐藏控件仍会保留、发送工程中已有的虚拟低音参数。

### 恢复和快照

「恢复初始」把该节点所有模式恢复到本次导入、提取或打开 JSON 时的值，可以一次撤销。对比 A 或拖动时不可用。

提取成功、实际写入并验证成功后会自动创建调音快照。也可以手动创建，只保存在电脑上。查看历史不会覆盖工作区，恢复后可用 Ctrl+Z 撤回。快照只保存调音和元数据，无法替代完整固件备份。

## 从源码运行

在仓库根目录执行。建议使用 Node.js 22、npm 和 Python 3.12。先按平台准备依赖，再执行共用步骤。

**Windows** · PowerShell

```powershell
powershell -ExecutionPolicy Bypass -File studio/packaging/prepare-build-tools.ps1
python -m pip install -r studio/packaging/requirements-worker.txt
```

**macOS** · 在原生 arm64 终端使用 Xcode Command Line Tools、stable Rust 和 Homebrew。可用 `xcode-select -p` 和 `cargo --version` 检查。

```sh
brew install libusb
python3.12 -m venv .venv
.venv/bin/python -m pip install -r studio/packaging/requirements-macos.txt
```

两个平台都运行一次 `npm --prefix studio/frontend ci`，然后选择对应的启动命令。使用其他 Python 环境时，将 `MISP_PYTHON` 设为解释器的绝对路径。

| 平台 | 启动桌面开发版 |
|---|---|
| Windows | `powershell -ExecutionPolicy Bypass -File studio/packaging/build-desktop.ps1 -Mode dev` |
| macOS | `bash studio/packaging/build-desktop.sh -Mode dev` |

前端修改会热更新，Rust 修改会触发重新编译，Python 修改在下一次请求生效。仅开发页面时，两边都可以运行 `npm --prefix studio/frontend run dev`，访问 <http://localhost:5173/>。浏览器无法调用桌面硬件助手。切换前按 Ctrl+C 释放端口。

## 构建安装包

把上表命令中的 `-Mode dev` 改成 `-Mode release` 即可。单独打包 Python 程序用 `worker`，仅编译调试版用 `debug`。运行调试版前先启动 Vite。

| 平台 | 本地产物 |
|---|---|
| Windows | `builds/tauri-target/release/bundle/nsis/` 下的安装包。便携 ZIP 由发布工作流生成。 |
| macOS | `builds/tauri-target/aarch64-apple-darwin/release/bundle/macos/MISP Studio.app` 和 `builds/release/` 下的 DMG 与校验文件。 |

<details>
<summary>检查 Mac 安装包</summary>

```sh
cd builds/release
shasum -a 256 -c MISP-Studio-macOS-arm64.dmg.sha256
hdiutil verify MISP-Studio-macOS-arm64.dmg
```

可用 `APPLE_SIGNING_IDENTITY` 指定本机证书。脚本不提交公证。安装依赖、开发、打包和校验均无需 `sudo`。

</details>

## 故障排查

- **开发窗口打不开**。检查端口 5173、Python 解释器和 Rust 工具链。Mac 可执行 `bash studio/packaging/build-desktop.sh --help`。
- **找不到设备**。检查 USB 数据线。Windows 开机后查看设备管理器中的 COM 端口，Mac 查看 `ioreg -p IOUSB -w0`。如果 Mac 拒绝打开终端，在「隐私与安全性 → 自动化」检查授权。
- **刷入后未确认复位**。先检查普通 USB 设备是否重新出现，保留备份和任务日志，避免立即重刷。Mac 的[真机验证](../docs/flash-and-validation.md#apple-silicon-test-results)覆盖终端和 Python 后端，桌面界面全流程仍待验证。

<details>
<summary>日志、快照和开发参考</summary>

| 文件 | Windows | macOS |
|---|---|---|
| 桌面日志 | `%LOCALAPPDATA%\local.misp.studio\desktop.log` | `~/Library/Application Support/local.misp.studio/desktop.log` |
| 调音快照 | `%LOCALAPPDATA%\MISPStudio\snapshots` | `~/.misp-studio/snapshots` |

在「设置 → 最近一次硬件任务」查看结果。桌面日志中搜索 `check_device` 或 `run_hardware_job`。任务详情见 `progress.log` 与 `result.json`。Mac 终端备份保存在 `builds/mac-backup-*.bin`，同名 `.log` 记录执行过程。

设置 `MISP_SNAPSHOT_DIR` 可更改快照目录。试听记录位于硬件工作目录的 `previews/` 下，保留最近 100 份，包含完整工程和设备回包。排查时查看 `result.skipped`、`eqSegmentCounts` 和 `exchanges`。对外分享前请检查隐私信息。

新增模块时，同步 [机型配置](../misp/profile.py)、[编码器](../misp/codecs.py) 和 [参考工程](frontend/src/lib/demo-stock.json)，运行 `python -m unittest misp.test_worker`。详见[协议与打包实现](packaging/README.md)。

</details>

## 发布 Windows 和 macOS 版

在包含 [发布工作流](../.github/workflows/windows-release.yml) 和 Studio 源码的提交上创建新 tag，再推送到 GitHub。安装包的版本读取 `src-tauri/tauri.conf.json` 中的 `version`，请在打 tag 前更新该值。

```powershell
git tag v0.1.0
git push origin refs/tags/v0.1.0
```

GitHub Actions 并行构建 Windows x64 和 macOS Apple Silicon 版本。两个平台都通过验证后，工作流将以下文件一起发布到该 tag 对应的 GitHub Release。

| 文件 | 用途 |
| --- | --- |
| `MISP-Studio-<tag>-Windows-x64-setup.exe` | Windows 安装包 |
| `MISP-Studio-<tag>-Windows-x64-portable.zip` | Windows 便携包，完整解压后运行 `misp-studio.exe` |
| `MISP-Studio-<tag>-macOS-arm64.dmg` | Apple Silicon 安装包，使用临时签名，未经 Apple 公证 |
| `MISP-Studio-<tag>-macOS-arm64.dmg.sha256` | DMG 的 SHA-256 校验文件 |

两个平台的应用都包含 Python worker 和硬件助手。PR 和手动运行只上传 Actions 构建产物。重新运行新 tag 对应的发布任务时，工作流只补充缺失附件，保留已有文件。

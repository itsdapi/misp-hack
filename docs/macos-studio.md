# Apple Silicon Mac 上的 MISP Studio 开发与打包

以下命令在仓库根目录执行。安装包自带 Python、USB 库和硬件助手。只使用安装包时，把 DMG 里的 **MISP Studio** 拖到 **Applications**，无需搭建开发环境。默认构建使用本地临时签名（ad hoc），未公证，其他 Mac 的 Gatekeeper 可能限制运行。

## 准备工具与依赖

- Apple Silicon Mac，终端本身运行在 arm64 下（`uname -m` 应输出 `arm64`）。
- Xcode Command Line Tools（`xcode-select --install`，用 `xcode-select -p` 确认）、通过 rustup 安装的 stable Apple Silicon Rust 工具链（`rustc --version`、`cargo --version` 可用）。
- Node.js 22 与 npm、Python 3.12，以及 Homebrew 提供的 `libusb`（`brew install libusb`）。

在仓库根目录创建虚拟环境并安装依赖；`npm ci` 只按现有锁文件安装前端依赖，不要改成 `npm install`：

```sh
python3.12 -m venv .venv
"$PWD/.venv/bin/python" -m pip install -r studio/packaging/requirements-macos.txt
npm --prefix studio/frontend ci
```

`studio/packaging/requirements-macos.txt` 是 macOS 的 Python 依赖入口，包含构建 worker 所需依赖。以上步骤都不需要 `sudo`。

## 启动开发界面

```sh
bash studio/packaging/build-desktop.sh -Mode dev
```

脚本启动 Vite 和 Tauri，自动设置仓库根目录、虚拟环境和两个兄弟目录的绝对路径。Rust 代码变动会重新编译，前端支持热更新。使用其他虚拟环境时，可执行 `MISP_PYTHON=/absolute/path/to/python bash studio/packaging/build-desktop.sh -Mode dev`。

只改页面时运行 `bash studio/packaging/build-desktop.sh -Mode dev --web`，访问 <http://localhost:5173/>。浏览器模式没有桌面硬件助手。两个入口默认使用同一端口，切换前按 Ctrl+C 停止旧进程。

## 构建与检查安装包

```sh
# 只编译调试版，不生成 DMG
bash studio/packaging/build-desktop.sh -Mode debug
# 可选，单独打包并自检两个 Python 程序
bash studio/packaging/build-desktop.sh -Mode worker
# 完整构建会自动执行上一步
bash studio/packaging/build-desktop.sh -Mode release
(
  cd builds/release
  shasum -a 256 -c MISP-Studio-macOS-arm64.dmg.sha256
  hdiutil verify MISP-Studio-macOS-arm64.dmg
)
```

构建脚本生成 `builds/sidecars/` 下的 worker 和硬件助手、`builds/tauri-target/aarch64-apple-darwin/release/bundle/macos/MISP Studio.app` 及 `builds/release/` 下的 DMG 和校验文件。使用 `APPLE_SIGNING_IDENTITY` 选择本机已安装的开发者证书。脚本不提交公证。

## CI 发布约定

Windows 与 macOS 共用 [windows-release.yml](../.github/workflows/windows-release.yml)（workflow 名称为 `Desktop CI and release`）。它响应 `pull_request`、手动 `workflow_dispatch` 和任意 tag 推送；macOS job 在原生 Apple Silicon `macos-15` runner 上安装 Node 22、Python 3.12、stable Rust、libusb 与 `requirements-macos.txt`，执行 `npm ci`、无硬件测试、`bash studio/packaging/build-desktop.sh -Mode release`、SHA-256 校验与 `hdiutil verify`，并上传名为 `macos-arm64-release` 的 artifact（包含 DMG 与 `.dmg.sha256`）。

手动 `workflow_dispatch` 和 PR 只构建并上传 Windows/macOS artifact，不创建 Release。只有 tag 推送且两个平台构建都成功，`publish` job 才创建或更新同名 GitHub Release，并上传 Windows 与 macOS 产物。tag 推送不会因手动运行而绕过验证。

工作流存在、tag 已推送或本地构建成功，都不能写成“macOS 版本已经发布”“安装包已经公证”；请以 GitHub Actions 的实际运行结果和 Releases 页面为准。当前工作流没有 Apple Developer ID 签名或 notarization 步骤，本文不声明已签名或已公证。

## 硬件操作、sudo、只读备份与日志

提取或刷入时，桌面端请求控制 Terminal，以单独窗口启动硬件助手。仅在系统 Terminal 输入管理员密码，输入时无回显。完成后查看 Studio 的结果，等待过程中不要关闭窗口、拔线或关机。若拒绝过自动化授权，可在系统设置的“隐私与安全性 → 自动化”检查 Terminal 权限。应用的普通编辑和串口试听无需管理员权限。

### sudo 与只读备份


终端中的 `sudo` 仅用于需要临时接管/分离 USB 接口的硬件操作；npm、pip、Vite、Tauri dev、worker 构建、DMG 打包、校验和 CI 一律不要用 `sudo`。当前终端备份入口是：

```sh
./tools/hardware/macos/backup.command
```

在仓库根目录、完成 `.venv` 依赖并连接一台关机状态的音箱后，于 Apple Terminal 运行。该入口通过 `sudo` 调用 `dump --switch --detach`：它可能切换 USB 模式并在内存中加载临时 loader，但**只读取 Flash，不擦除也不写入**；它执行两次 2 MiB 读取并比较，成功后输出备份和 SHA-256，日志与备份保存在：

- `builds/mac-backup-YYYYMMDD-HHMMSS.bin`
- `builds/mac-backup-YYYYMMDD-HHMMSS.log`
- `~/MISPStudio/flash-work/jobs/task.*/progress.log` 与 `result.json`（Terminal 任务记录）

在 Studio 的“设置 → 最近一次硬件任务”查看结果。桌面日志位于 `~/Library/Application Support/local.misp.studio/desktop.log`。如需排查，请提供错误文本和任务日志，固件备份请自行留存。

## 故障排查

- 开发窗口打不开时，用 `bash studio/packaging/build-desktop.sh --help` 检查用法，确认 `cargo --version`、`.venv/bin/python --version` 正常，且 5173 端口空闲。
- 找不到设备时，先用 `ioreg -p IOUSB -w0` 确认系统已识别音箱。使用支持数据的线缆，必要时试用带 USB-A 的扩展坞。试听需要开机，备份建议关机后接线。
- 复位时出现 USB 断开提示，先检查是否恢复普通模式，再查看回读结果。擦写失败后保留现场日志和备份，不要立即重刷。
- [硬件验证记录](flash-and-validation.md#apple-silicon-test-results)涵盖 Terminal 和 Python 后端。桌面 GUI 的完整真机流程仍需单独验收。

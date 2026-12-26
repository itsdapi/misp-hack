# MISP Studio desktop shell

离线编辑器由 `frontend/`（React + Vite，支持中文 / English 界面，可在工具栏切换并记忆选择）和 `src-tauri/`（Tauri 2 离线桌面壳）组成；`../misp/` 是前后端共用的 Python 核心，`../tools/stream_tool.py` 复用现有解析/编码逻辑。桌面端不启动 HTTP 服务。

## 桌面 EXE 热更新调试

在仓库根目录运行以下命令。Tauri 会启动 Vite（`localhost:5173`）、编译调试版 EXE 并打开桌面窗口。若 5173 已被之前的纯前端预览占用，先在启动它的终端按 `Ctrl+C`。桌面窗口通过 Tauri 调用 Python Worker，文件选择、设备检测等操作请在桌面窗口中调试。

```powershell
# 先安装 frontend 依赖，并确保 Python、Node.js/npm 和 Rust/MSVC 工具链可用
powershell -ExecutionPolicy Bypass -File studio/tauri.ps1 dev
```

| 改动位置 | 保存后的行为 |
| --- | --- |
| `studio/frontend/src/` | Vite 更新桌面窗口中的 React 页面。 |
| `studio/src-tauri/` | Tauri 自动重新编译 Rust 并重启 EXE。 |
| `misp/` 和 Worker 引用的 Python 模块 | Worker 每次请求都启动新进程。保存后在窗口里重新触发操作即可加载新代码。 |

调试版 EXE 位于 `builds/tauri-target/debug/misp-studio.exe`，开发时保持 `tauri dev` 运行。验证安装包或便携版中的改动时，需要重新构建发行包。

如果终端有 Node.js 和已安装的前端依赖，但找不到 npm，可从仓库根目录直接启动 Tauri CLI。把 `MISP_PYTHON` 设为可运行且能加载 Worker 依赖的 Python 路径。下面的命令也会加载仓库已有的本地构建工具和 Python 依赖目录。

```powershell
$repo = (Get-Location).Path
. ./studio/packaging/msvc-env.ps1
Initialize-MispBuildEnv -Root $repo
$env:TAURI_APP_PATH = Join-Path $repo 'studio/src-tauri'
$env:TAURI_FRONTEND_PATH = Join-Path $repo 'studio/frontend'
$env:CARGO_TARGET_DIR = Join-Path $repo 'builds/tauri-target'
$env:MISP_PYTHON = 'C:/path/to/python.exe'
$pylib = Join-Path $repo 'builds/overnight/pylib'
if (Test-Path $pylib) {
  $env:PYTHONPATH = if ($env:PYTHONPATH) { "$pylib;$env:PYTHONPATH" } else { $pylib }
}
Push-Location $env:TAURI_FRONTEND_PATH
try {
  node node_modules/@tauri-apps/cli/tauri.js dev --config '{"build":{"beforeDevCommand":"node node_modules/vite/bin/vite.js"}}'
} finally {
  Pop-Location
}
```

说明：

- `studio/tauri.ps1` 会设置 `TAURI_APP_PATH=studio/src-tauri`、`TAURI_FRONTEND_PATH=studio/frontend`、`MISP_PYTHON` 和本地 MSVC/Rust 环境，使 Tauri CLI 能使用同级的 `src-tauri`。直接在 `studio/frontend` 执行 `npm run tauri dev` 找不到上级的 `src-tauri`，需要改用该脚本。
- 开发/调试模式通过 `MISP_PYTHON`（默认 `python`）运行仓库内 `python -m misp.worker`，不需要 sidecar；`tauri.ps1` 会把 `builds/overnight/pylib` 加入 `PYTHONPATH`。
- 固件提取与刷入：主程序保持普通权限，执行硬件操作时通过 UAC 启动独立的 helper。调试版运行 `MISP_PYTHON -m misp.hardware_helper`，发行版运行 `misp-hardware-helper.exe`。提取在内存中比较两次 2 MiB 读取，在所选目录保存一份 `misp-firmware-YYYYMMDD-HHMMSS-ID.bin`，任务日志保存在 `.misp-jobs`。刷入先离线构建并验证产物，用户确认后才写入。未做真机验证前不要连接真实设备执行。
- 模型与分层（Document v2 单一 schema，无 v1 兼容包袱）：配置统一放在 `configs: { id: { kind, value } }`，节点通过 `node.config`（模式 → configId）引用配置，不再有顶层 `vbass`；节点稳定实例 `id` 与线上协议名 `protocolName` 分离；完整保留 pipeline、端口、link 顺序以及没有参数块的图节点（如 `SoundSplitter`），物理偏移只存在后端 `SourceMap` 内存映射中。
- 当前编辑范围与持久化：由 `misp/profile.py` 的型号/策略表（`ENABLED_EDIT_KINDS = ("eq", "vbass")`）和 `misp/codecs.py` 的物理块 codec 决定，当前开放 **Media pipeline 全部 EQ（Eq0、EQ74、EQ75、EQ76、EQ80、EQ77）+ VBassMedia**，共 7 个节点、10 份配置；共享关系完全按固件物理块地址推导（EQ74/EQ77/VBass 等跨模式共用同一块会自动合并为共享配置），不按节点名特判。其余节点类型和 Media 之外的 EQ 暂时保持只读。保存走最小字段 patch（未改块原字节不动、保留 reserved/未知字节和显式 `q=0`）+ 写入范围白名单 + 重载语义校验；拓扑在 schema 中完整表达但当前构建器拒绝拓扑/引用变更，留待后续版本。
- 实时试听 Preview：通过普通权限 worker 直接向普通模式串口提交当前模式完整配置快照（仅 RAM，不写 Flash）；发送范围由 Document 配置引用、`protocolName` 和 `misp/config_capabilities.py` 的配置类型能力表决定（当前 6 个 Media EQ 的全局增益/段数/全部 12 段 + VBass 全部字段），与保存能力相互独立；未登记实时编码的配置类型会明确跳过。EQ 12 段在线扩容与非 stock VBass 参数仍需真机听感验证，不能视为硬件验收完成。
- 「恢复初始」与硬件写入口约束：早期仅把曲线画成 0 dB 的视图「旁路」按钮已彻底移除（含画布角标和曲线隐藏控制点逻辑）；编辑器头部只保留一个「恢复初始」按钮（EQ 与 VBass 统一），将当前节点所有模式引用的配置一次性恢复到当前会话基准 `baseline`（导入/提取固件时即源固件初始状态；纯打开 JSON 时为打开时快照，tooltip 明确说明），1 次撤销记录，`A` 只读对比或拖动未提交时禁用，整组预检失败不部分写入。VBass 的真实参数 `is_bypass` 保留并显示为「启用虚拟低音」。在编辑页中，除右上角「试听」（写 RAM）和右上角「刷入」（本地构建验证 → 确认框 → 写 Flash）外，任何点击（含恢复初始、切模式、A/B、修改抽屉、快照抽屉）都不写硬件；连接「检测」和「从音箱提取」按用户约定独立保留且不自动运行。试听、提取、刷入、串口检测之间由 `src/lib/device-guard.ts` 做同步互斥（覆盖文件选择对话框窗口期），且提取完成时若有未保存修改不会静默覆盖编辑器。前端测试可运行 `node studio/frontend/scripts/run-tests.mjs`（自动打包到临时目录运行 `node --test`）。
- 独立音效刷入模块（当前唯一刷入路径，**离线/fake 验证通过，尚未上真机运行**）：`misp/sound_flash.py` 是独立模块，公开接口只接受完整 2 MiB 目标镜像和哈希，**不接受任意扇区参数**；固定只写 `stream.bin` 外层音效条目（含 32 字节 CRC 头）所在的 6 个 4 KiB 扇区（`0x119000`–`0x11E000`），扇区内非条目字节保持设备原值。模块直接调用未改动的 `tools/windows_uboot.py` 中的 `read_flash` 和 `flash_sectors`（写前基线核对、整 4K 擦写、整 4K 读回比对与 PASS 标记全部走原版函数），一次 UBOOT 会话末尾仅复位一次；失败绝不自动重试。Studio 右上角「刷入」统一走这条链（`build_sound_target` 离线构建完整目标 → 确认框核对一次目标哈希与 6 扇区地址 → `sound_flash_prepare` / 提权 helper / `sound_flash_finish`），不再弹输出目录选择，不再走旧 `build_flash` 差异扇区 plan 链（旧函数仅保留给离线测试/库调用）。页面确认框固定醒目写明「只刷这 6 个音效扇区，其他扇区暂不支持刷入」。
- 本地快照与单工作区模型（**纯本地存储/查看，离线测试通过**）：`misp/snapshots.py` 将每个快照存成独立自包含目录（`firmware.bin` 完整目标 2 MiB、`baseline.bin` 源 2 MiB、`source-stream.bin`、`document.json`、不可变 `manifest.json` 与可改 `metadata.json`，默认根目录 `%LOCALAPPDATA%\MISPStudio\snapshots` 或 `MISP_SNAPSHOT_DIR`），无跨版本引用、无增量 diff、无版本链。首次导入/提取 2 MiB 自动幂等保存为防误删的「初始备份」，每次刷入验证通过自动保存一份新快照（同一 job 重复 `finish` 不重复入库；快照保存失败不影响已验证的刷入结果，只给警告）。工具栏「快照」打开右侧抽屉：列表最后一项**永远固定为「当前工作区」**，不弹“先保存 JSON 文件”；点历史快照只读查看（工作区原样保留，显示只读横幅），在查看历史时尝试改参数或点「修改此版本」会弹出只有「取消 / 覆盖当前工作区」两个按钮的确认框（覆盖后一次 `Ctrl+Z` 可撤回救回原工作区）。刷入目标遵循「看哪个刷哪个」：在工作区刷工作区，在查看某快照时刷该快照，两者最终都调用同一个独立音效刷入模块。
- 协议和打包细节见 [`packaging/README.md`](packaging/README.md)。

## 本地诊断日志

调试版和发行版都写入 `%LOCALAPPDATA%\local.misp.studio\desktop.log`。每行是一条 JSON 记录，包含 Unix 毫秒时间戳、版本、进程 ID、Action、耗时和结果。设备检测失败时可搜索 `check_device`，查看 Worker 错误和系统返回的连接异常。提权任务的退出码记录在 `run_hardware_job`，任务执行过程仍记录在该任务目录的 `progress.log`。

```powershell
Get-Content "$env:LOCALAPPDATA\local.misp.studio\desktop.log" -Tail 30 -Wait
```

当前日志达到约 2 MiB 时会轮换，并保留上一份 `desktop.previous.log`。日志留在本机，记录中不包含请求载荷或成功响应正文。分享前请检查错误详情中是否包含本机路径等信息。

## 发布 Windows 版

在包含 [发布工作流](../.github/workflows/windows-release.yml) 和 Studio 源码的提交上创建新 tag，再推送到 GitHub。安装包的版本读取 `src-tauri/tauri.conf.json` 中的 `version`，请在打 tag 前更新该值。

```powershell
git tag v0.1.0
git push origin refs/tags/v0.1.0
```

GitHub Actions 会构建 Windows x64 安装包和便携 ZIP，成功后自动发布同名 GitHub Release。两种下载均包含 worker 与按需提权的硬件 helper，目标机器无需安装 Python。使用便携版时，解压后从同一目录启动 `misp-studio.exe`。

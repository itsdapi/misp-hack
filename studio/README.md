# MISP Studio desktop shell

离线编辑器由 `frontend/`（React + Vite，支持中文 / English 界面，可在工具栏切换并记忆选择）和 `src-tauri/`（Tauri 2 离线桌面壳）组成；`../misp/` 是前后端共用的 Python 核心，`../tools/stream_tool.py` 复用现有解析/编码逻辑。桌面端不启动 HTTP 服务。

## 旧工程与新增模块

同一机型配置下，Studio 会按节点 ID、UUID、子编号和协议名匹配当前版本的模块目录。历史快照保持只读，选择「覆盖当前工作区」后可以编辑。目前仅 VBass 归入未验证模块，默认隐藏。在设置中勾选「显示未验证模块」后可以查看和编辑。隐藏仅影响界面，已有参数（包括导入的参数）仍参与工程保存、快照、试听和刷入。

旧工程没有记录的模块显示「参考初值 · 修改后写入」。这些值取自机型参考配置，只有修改过的配置才参与 JSON 保存、试听和固件写入。标准和 BASS 模式共用同一个配置时，修改会同时影响两个模式。取消改动后，原来缺少的配置会再次省略。刷写时后台直接保留目标设备中未指定的参数。

新增模块时，用当前解析器读取 `tests/eq_playground_stock_copy.bin`，同步 `frontend/src/lib/demo-stock.json` 的模式、拓扑及配置。运行 `python -m unittest misp.test_worker` 可检查目录与解析器的一致性。新增类型沿用按需保存机制，原有 EQ 和 VBass 仍要求完整的模式映射。

## Windows 热更新开发模式

首次使用先安装构建工具和前端依赖（需要 Node.js/npm、Python 3；若 `python` 不在 PATH 中，将 `MISP_PYTHON` 设为 `python.exe` 的完整路径）：

```powershell
powershell -ExecutionPolicy Bypass -File studio/packaging/prepare-build-tools.ps1
npm --prefix studio/frontend ci
```

在仓库根目录启动：

```powershell
powershell -ExecutionPolicy Bypass -File studio/packaging/build-desktop.ps1 -Mode dev
```

启动后前端地址为 `http://localhost:5173/`，调试版 EXE 位于 `builds/tauri-target/debug/misp-studio.exe`。

- 修改 `studio/frontend/src/`：Vite 热更新页面。
- 修改 `studio/src-tauri/`：Tauri 重新编译 Rust 并重启 EXE。
- 修改 `misp/`：Worker 每次请求启动新进程，重新触发操作后生效。

若 5173 端口已占用，释放端口后重试。

## 构建桌面版

在仓库根目录执行：

```powershell
powershell -ExecutionPolicy Bypass -File studio/packaging/build-desktop.ps1 -Mode release
```

产物：

- 安装包：`builds/tauri-target/release/bundle/nsis/MISP Studio_0.1.0_x64-setup.exe`
- 桌面程序：`builds/tauri-target/release/misp-studio.exe`
- Worker 与硬件 helper：`builds/sidecars/misp-worker.exe`、`builds/sidecars/misp-hardware-helper.exe`

其他模式：

```powershell
# 只重新打包 worker 和硬件 helper
powershell -ExecutionPolicy Bypass -File studio/packaging/build-desktop.ps1 -Mode worker

# 构建不含安装包的调试版 EXE（需先启动 Vite）
powershell -ExecutionPolicy Bypass -File studio/packaging/build-desktop.ps1 -Mode debug
```

本地构建只生成安装包；便携 ZIP 由 GitHub Actions 发布工作流生成，见「发布 Windows 和 macOS 版」。

## macOS（Apple Silicon）

安装依赖后，在仓库根目录按需执行以下命令。

```sh
# 热更新开发
bash studio/packaging/build-desktop.sh -Mode dev
# 编译调试程序
bash studio/packaging/build-desktop.sh -Mode debug
# 单独打包 Python worker 和硬件助手
bash studio/packaging/build-desktop.sh -Mode worker
# 完整构建并生成 DMG
bash studio/packaging/build-desktop.sh -Mode release
```

仅预览网页时，在 `-Mode dev` 后加 `--web`。

从干净 checkout 启动 Vite 前端、Tauri dev，构建 worker 与 app/DMG，校验安装包以及 macOS CI 发布约定，统一见 [macOS Studio 开发与打包指南](../docs/macos-studio.md)。`studio/frontend` 与 `studio/src-tauri` 是兄弟目录；直接调用 Tauri CLI 时，`TAURI_APP_PATH`、`TAURI_FRONTEND_PATH`、`MISP_ROOT` 和 `MISP_PYTHON` 都必须使用绝对路径。

终端 `sudo` 仅用于需要接管 USB 的硬件操作，不用于 npm、Python、构建、校验或 CI。只读备份、权限边界、日志位置与故障排查见上述指南；现有真机记录的范围以 [Apple Silicon 测试记录](../docs/flash-and-validation.md#apple-silicon-test-results) 为准，不能据此认为桌面 GUI 已完成真机验收。

## 实现说明

- 固件提取与刷入：主程序保持普通权限，执行硬件操作时通过系统授权启动独立的 helper（Windows 使用 UAC，Mac 使用 Terminal）。调试版运行 `MISP_PYTHON -m misp.hardware_helper`，发行版运行 `misp-hardware-helper.exe`。提取在内存中比较两次 2 MiB 读取，在所选目录保存一份 `misp-firmware-YYYYMMDD-HHMMSS-ID.bin`，任务日志保存在 `.misp-jobs`。用户确认调音后，helper 现场读取音箱固件，再构建并验证调音目标。未做真机验证前不要连接真实设备执行。
- 模型与分层（单一 Document schema，`version: 2`）：配置统一放在 `configs: { id: { kind, value } }`，节点通过 `node.config`（模式 → configId）引用配置；节点稳定实例 `id` 与线上协议名 `protocolName` 分离；完整保留 pipeline、端口、link 顺序以及没有参数块的图节点（如 `SoundSplitter`），物理偏移只存在后端 `SourceMap` 内存映射中。
- 当前编辑范围与持久化：由 `misp/profile.py` 的型号/策略表（`ENABLED_EDIT_KINDS = ("eq", "vbass")`）和 `misp/codecs.py` 的物理块 codec 决定，当前开放 **Media pipeline 全部 EQ（Eq0、EQ74、EQ75、EQ76、EQ80、EQ77）+ VBassMedia**，共 7 个节点、10 份配置；共享关系完全按固件物理块地址推导（EQ74/EQ77/VBass 等跨模式共用同一块会自动合并为共享配置），不按节点名特判。其余节点类型和 Media 之外的 EQ 暂时保持只读。保存走最小字段 patch（未改块原字节不动、保留 reserved/未知字节和显式 `q=0`）+ 写入范围白名单 + 重载语义校验；拓扑在 schema 中完整表达但当前构建器拒绝拓扑/引用变更，留待后续版本。
- 实时试听通过普通模式串口写 RAM。当前 6 个 Media EQ 各发送全局增益、段数 10 和前 10 段。第 11、12 段仍可保存和刷入。其他节点的发送范围见 `misp/config_capabilities.py`。
- 桌面端每次通过校验的试听会在 `%LOCALAPPDATA%\MISPStudio\flash-work\previews` 生成一份 JSON，保留最近 100 份。设置 `MISP_FLASH_WORK_DIR` 时使用该目录下的 `previews`。文件含完整工程和原始设备回包，仅保存在本机，不随常规日志导出。
- `mode` 表示编辑器选择的模式，`side` 和 `source` 标识 A/B 和快照来源。`excludedConfigIds` 列出前端排除的配置，`result.skipped` 列出后端跳过项。按 `exchanges` 顺序查看十六进制收发帧、对应记录及回包。首帧为设备探测，`sent` 表示串口写调用已返回，ACK 不能证明实际听感。
- `flashComparison` 比较本机最近一次成功刷入或确认无需写入的同模式配置，无法确认是否同一台音箱。`requestedChanges` 比较请求值，包含可能跳过的字段。即使它为空，也需检查 `eqSegmentCounts` 中实际发送的段数。
- 「恢复初始」与硬件写入口约束：早期仅把曲线画成 0 dB 的视图「旁路」按钮已彻底移除（含画布角标和曲线隐藏控制点逻辑）；编辑器头部只保留一个「恢复初始」按钮（EQ 与 VBass 统一），将当前节点所有模式引用的配置一次性恢复到当前会话基准 `baseline`（导入/提取固件时即源固件初始状态；纯打开 JSON 时为打开时快照，tooltip 明确说明），1 次撤销记录，`A` 只读对比或拖动未提交时禁用，整组预检失败不部分写入。VBass 的真实参数 `is_bypass` 保留并显示为「启用虚拟低音」。在编辑页中，除右上角「试听」（写 RAM）和右上角「刷入」（确认调音 → 现场读取并构建 → 写 Flash）外，任何点击（含恢复初始、切模式、A/B、修改抽屉、快照抽屉）都不写硬件；连接「检测」和「从音箱提取」按用户约定独立保留且不自动运行。试听、提取、刷入、串口检测之间由 `src/lib/device-guard.ts` 做同步互斥（覆盖文件选择对话框窗口期），且提取完成时若有未保存修改不会静默覆盖编辑器。前端测试可运行 `node studio/frontend/scripts/run-tests.mjs`（自动打包到临时目录运行 `node --test`）。
- 调音刷入：工作区和历史快照都提交整套 Studio 调音参数，包括默认值。用户确认后，helper 在同一 UBOOT 会话中两次读取并比对机内 2 MiB 固件。它按机内 `stream.bin` 布局构建目标，确认完整参数匹配且条目外字节一致，再擦写有差异的 4 KiB 扇区并逐个读回。已一致时零擦写。复位后单独报告正常 USB 模式是否恢复。正常模式未确认时单独警告，先检查设备，不要立即重刷。硬件任务目录保留现场镜像、原始扇区和读回记录，供故障排查。
- 调音快照保存在 `%LOCALAPPDATA%\MISPStudio\snapshots` 或 `MISP_SNAPSHOT_DIR`。每次成功提取调音和每次实际写入并验证成功后均自动追加快照。按时间排列，标记为「提取」「刷入」或「手动」。旧初始快照归为「提取」。也可在调音界面的快照列表点击「创建快照」，输入名称（留空则以保存日期为标题，与原有快照一致）后保存当前调音的软件快照（`create_snapshot` → `kind: "manual"`，名称存入备注并在列表主标题显示）；该操作只写入本地 JSON，不构建固件、不连接或刷写音箱，也不改变工作区与撤销历史。所有快照都可单独删除或确认后清空，不影响工作区和硬件任务备份。重复完成同一任务或零写入不会重复记录。每份快照只含可独立打开的 `document.json`、清单与备注。旧快照仅读取调音和元数据，无须迁移或重建镜像。
- 查看历史不会覆盖工作区。恢复后以该调音作为新的 A/B 对比起点，可按 Ctrl+Z 撤回替换。工作区和历史快照均可直接刷入，不需要本地固件。JSON 由用户手动保存和打开，刷入不会覆盖 JSON 或清除其未保存提示。
- 协议和打包细节见 [`packaging/README.md`](packaging/README.md)。

## 本地诊断日志

调试版和发行版都写入 `%LOCALAPPDATA%\local.misp.studio\desktop.log`。每行是一条 JSON 记录，包含 Unix 毫秒时间戳、版本、进程 ID、Action、耗时和结果。设备检测失败时可搜索 `check_device`，查看 Worker 错误和系统返回的连接异常。提权任务的退出码记录在 `run_hardware_job`，任务执行过程仍记录在该任务目录的 `progress.log`。

```powershell
Get-Content "$env:LOCALAPPDATA\local.misp.studio\desktop.log" -Tail 30 -Wait
```

当前日志达到约 2 MiB 时会轮换，并保留上一份 `desktop.previous.log`。日志留在本机，记录中不包含请求载荷或成功响应正文。分享前请检查错误详情中是否包含本机路径等信息。

## 发布 Windows 和 macOS 版

在包含 [发布工作流](../.github/workflows/windows-release.yml) 和 Studio 源码的提交上创建新 tag，再推送到 GitHub。安装包的版本读取 `src-tauri/tauri.conf.json` 中的 `version`，请在打 tag 前更新该值。

```powershell
git tag v0.1.0
git push origin refs/tags/v0.1.0
```

GitHub Actions 并行构建 Windows x64 和 macOS Apple Silicon 版本。两个平台都通过验证后，工作流将以下文件一起发布到该 tag 对应的 GitHub Release。

| 文件 | 用途 |
| --- | --- |
| `MISP-Studio-Windows-x64-setup.exe` | Windows 安装包 |
| `MISP-Studio-Windows-x64-portable.zip` | Windows 便携包，完整解压后运行 `misp-studio.exe` |
| `MISP-Studio-macOS-arm64.dmg` | Apple Silicon 安装包，使用临时签名，未经 Apple 公证 |
| `MISP-Studio-macOS-arm64.dmg.sha256` | DMG 的 SHA-256 校验文件 |

两个平台的应用都包含 Python worker 和硬件助手。PR 和手动运行只上传 Actions 构建产物。重新运行新 tag 对应的发布任务时，工作流只补充缺失附件，保留已有文件。

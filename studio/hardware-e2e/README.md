# Studio Windows 真机验收

验收脚本从 Studio 桌面界面提取固件，修改标准模式下 `EQ77Media` 的全局增益，刷入后等同一台音箱重启，再次提取并验证新固件里的增益。连接一台支持该固件布局的测试音箱，从本地交互终端串行运行。

## 运行

准备 Python 3、已安装或解压的 Studio，以及 PATH 上的 `tauri-driver.exe` 和与本机 Edge WebView2 版本匹配的 `msedgedriver.exe`。`tauri-driver` 可通过 `cargo install tauri-driver --locked` 安装。 [Tauri WebDriver 安装说明](https://v2.tauri.app/develop/tests/webdriver/manual-setup/)

从仓库根目录运行，`--app` 指向要验收的 Studio 版本。如果已在仓库里构建过发行版，并且 EXE 同目录下有 `misp-worker.exe` 和 `misp-hardware-helper.exe`，可以直接用下面的路径。

```powershell
python studio/hardware-e2e/run.py --app builds/tauri-target/release/misp-studio.exe
```

1. 验收模式直接保存到 Studio EXE 所在目录，需要该目录可写。每次提取仍需批准 UAC。脚本会把备份收集到本次运行的 `before` 和 `after` 目录。正常启动 Studio 仍会弹出原生目录选择窗口。
2. 脚本修改增益，在 Studio 构建并验证当前工作区的刷入产物后自动点「确认刷入」。如果 Windows 弹出 UAC，批准后保持 USB 连接。
3. 脚本等待音箱在原 USB 端口恢复普通模式，然后自动重新提取。批准提取的 UAC。脚本以新提取固件中的增益为通过依据。测试结束后，测试音箱会保留此次写入的增益，可用本次 `before` 固件恢复验收前配置。

通过时退出码为 `0`，失败时为 `1`。每次运行在 `builds/hardware-e2e/` 下单独保存 `result.json`、WebDriver 日志、两次提取的固件及任务日志，并保留 Studio 的刷入对话框日志。`--timeout` 可调整每次提取或刷入的等待时间，默认 600 秒。此用例覆盖提取、刷入和重启后的读回校验。试听需要另做真机确认。

排查刷入条件时，可用 `--pause-before-flash` 在提取基线后改变一个操作条件，用 `--target-gain` 指定本轮验收值。各条件及证据见 [刷入条件记录](flash-conditions.md)。

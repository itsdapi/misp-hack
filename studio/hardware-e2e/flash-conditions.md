# Sound Party 刷入条件记录

设备为 Xiaomi Sound Party（MDZ-39-DB），Windows 本地 Studio 发行构建，USB 数据线直连。电源状态以操作者确认的物理状态为准。Windows 的 USB 枚举状态单独记录，因为音箱关机后也可能枚举为 `3654:4655`。

## 真机用例

| 用例 | 点击刷入前的条件 | 结果与证据 |
| --- | --- | --- |
| C00 | 音箱关机。同一 USB 口，提取后、刷入后均重新插线。 | 已通过。6 个音效扇区校验通过，重启后二次提取读回 `14.7 dB`。二次提取在上传加载器时遇到一次 Windows 错误 31，重新打开设备后恢复。[验收结果](../../builds/hardware-e2e/20261227-213614-wx2lqi5k/result.json) · [读回日志](../../builds/hardware-e2e/20261227-213614-wx2lqi5k/after/studio.log) |
| C01 | 音箱关机。同一 USB 口，第一次提取、刷入、重启后提取之间都保持连接。 | 已通过。6 个扇区写入及读回校验成功，重启后读回 `17.7 dB`。本轮验证了同一条连续 USB 连接可以走完整流程。[验收结果](../../builds/hardware-e2e/20261227-214425-xus419_3/result.json) · [刷入日志](../../builds/hardware-e2e/20261227-214425-xus419_3/flash.log) |
| C02 | 基线在关机时提取。刷入前开机，保持同一 USB 口和同一根线，未播放音频。 | 已通过。开机时仍是已共享普通 USB（总线端口 `2-8`），自动切到 UBOOT，通过 6 扇区校验，重启后读回 `14.7 dB`。本轮证明该设备开机时也能发起刷入。[验收结果](../../builds/hardware-e2e/20261227-214535-hi2_ktpi/result.json) · [刷入日志](../../builds/hardware-e2e/20261227-214535-hi2_ktpi/flash.log) |
| C03 | 音箱 USB 断开。 | 已验证拒绝。以 C02 已校验的镜像调用实际刷入准备入口，worker 报未发现已共享普通模式音箱。未创建任务或启动 helper。[预检响应](../../builds/hardware-e2e/20261227-C03-disconnected/prepare-response.json) · [Windows 枚举](../../builds/hardware-e2e/20261227-C03-disconnected/pnp.log) |
| C04 | Windows 枚举到普通模式 USB，但 usbipd-win 未共享。 | 代码路径会在预检拒绝。仅在遇到该状态时复核，不改变当前 USB 共享配置来制造条件。 |
| C05 | 开始前已存在且仅有一个可识别的 UBOOT 接口。 | 代码路径允许通过预检。待自然出现该状态时，观察加载器和 Flash 后续阶段。 |
| C06 | 普通模式已共享，出现 UAC 后选择「否」。 | 提取阶段已实测取消，桌面端返回 `elevation_cancelled`，未启动 helper。刷入阶段的取消未实测，代码使用同一个提权入口。[授权日志](../../builds/hardware-e2e/20261227-214948-d3aqbhvi/authorization.jsonl) |
| C07 | 同一音箱改接另一个 USB 口。 | 本轮按约定跳过。历史上换口后恢复过提取，缺少只改变端口的对照结果。 |
| C08 | 刷入进行中发起第二次刷入，或 USB 连接中断。 | 未实测。代码检查是否有活跃刷入 helper。刷入中不主动做并发、断线或断电试验。 |
| C09 | C06 的提取授权取消后，不再拔线，沿用 `2-8` 串行重跑。 | 已通过。重新提取后刷入，恢复实验开始前用于对照的原厂增益 `17.7 dB`，重启后二次提取确认。[验收结果](../../builds/hardware-e2e/20261227-215017-99i14jdh/result.json) |

本机已验证：只要这台音箱的普通 USB 接口仍可用，关机和开机两种状态都成功进入了刷入流程。正常连续操作可以一直保持 USB 连接。遇到切换后卡在 UBOOT 或 Windows 报设备未就绪，先确认刷入已停止，再从日志判断是否需要恢复连接。

## 如何看失败阶段

提取和刷入的 `progress.log` 使用本机时间，每行以 `[HH:mm:ss.SSS]` 开头，可与 Windows 设备事件对照。刷入时分别记录两次固件读取、布局解析、构建完成、扇区预读、写入与读回、主动复位和普通 USB 恢复。看到 `Pre-reading sector` 仅表示开始预读，看到 `Requesting device reset` 才表示程序开始主动复位。

1. **设备预检**。允许一个已共享的普通模式接口，或一个匹配的 UBOOT 接口。命中多个候选设备或已有活跃的刷入 helper 时会拒绝。
2. **切换和加载器启动**。记录 USB/IP 响应、UBOOT 枚举、`INQUIRY`、RAM 上传、加载器就绪。`WinError 31` 要结合紧接前的阶段判断。仅在加载器激活前的瞬时 USB 错误允许重新打开设备。
3. **擦写与同会话读回**。以 `Writing sector` 区分是否进入实际写入，记录最后一个成功的 `Readback verified`。6 个目标扇区全部通过才算写入校验成功。
4. **恢复普通模式与独立读回**。复位应答超时后仍可能恢复普通 USB。完整通过要求重新提取的固件包含目标增益，并记录 USB 总线端口和参数实际值。

每次用例保留 `result.json`、`before/studio.log`、`flash.log` 和 `after/studio.log`。刷入任务详情中的 `job.json` 同目录包含 helper 的 `progress.log`、`result.json` 及扇区读回文件。未执行的用例标为待测，代码路径的预期与真机结果分别记录。

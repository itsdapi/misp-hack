# 第 11、12 段 EQ 离线分析

适用于 Xiaomi Sound Party 原厂样本及项目所用 JL701N 参考 SDK。分析没有连接音箱。小米实际固件的在线容量、阶数上限和运行时行为仍需独立确认。

## 结论

原厂把第 11、12 段分别留给高阶高通和低通。离线可以分别改截止频率和阶数，前十段与其他配置保持不变。常规试听应优先验证省略段数命令的实现。只发送前十段时，尾段编辑仍应明确标记为未试听。

需要区分下列四个数字。

| 数字 | 含义 | 证据 |
|---|---|---|
| 10 | 新建在线缓存时分配的记录数 | [effects_adj.c](../reference/jl701n_soundbox_ref/SDK/audio/effect/effects_adj.c#L283) |
| 12 | 原厂每个 EQ 块的记录数，含两个高阶滤波器 | 两份相同的国际版原厂备份和 [audio_eq.h](https://gitlab.zh-jieli.com/JL-Studio/SoundBox/701N/JL701N_SoundBox_1.0.0/-/raw/a72c3562262c3893b48a8fd136a215a31d9d842f/SDK/interface/media/effects/audio_eq.h) 中的 `eq_tool` |
| 34 | 参考工程启用调音工具时的表容量配置，32 + 2 | [app_config.h](https://gitlab.zh-jieli.com/JL-Studio/SoundBox/701N/JL701N_SoundBox_1.0.0/-/raw/a72c3562262c3893b48a8fd136a215a31d9d842f/SDK/apps/soundbox/include/app_config.h) 和 [lib_media_config.c](https://gitlab.zh-jieli.com/JL-Studio/SoundBox/701N/JL701N_SoundBox_1.0.0/-/raw/a72c3562262c3893b48a8fd136a215a31d9d842f/SDK/apps/soundbox/log_config/lib_media_config.c) |
| 13 或 14 | EQ77 或 EQ76 按参考库计算的实际滤波节数 | `audio_eq_tab_check` 和 `eq_get_filter_info`。不应作为在线段数下发 |

## 对原厂镜像的核对

在仓库根目录运行以下命令。脚本直接读取本地文件，所有改写都在内存中完成，无需联网或串口。

```powershell
python -m tools.audit_eq_tail
python -m tools.audit_eq_tail reference/unpacked/files/stream.bin
python -m unittest misp.test_eq_tail misp.test_preview
```

原厂备份 SHA-256 为 `bddb5ec7ee32ad30b94c87469b95e13e55a0280482d4eb66620234eec71f5550`。23 条 EQ 描述符指向 18 个独立偏移，全部使用索引 0–11，最后两条类型依次为 7 和 8。Media 六个节点的两种模式共绑定 9 份配置。以下为该样本的 `stream.bin` 字节偏移，非 Flash 地址。分列时标准模式在前。

| 节点 | 第 11 段偏移 | 第 12 段偏移 | 高通 | 低通 | 参考节数 |
|---|---|---|---|---|---:|
| Eq0Media | 0x24EE | 0x24FE | 关闭 | 关闭 | 10，节点旁路 |
| EQ74Media | 0x25B6 | 0x25C6 | 4000 Hz 三阶 | 关闭 | 12 |
| EQ75Media | 0x267E / 0x2746 | 0x268E / 0x2756 | 4000 Hz 二阶 | 关闭 | 11 |
| EQ76Media | 0x280E / 0x28D6 | 0x281E / 0x28E6 | 40 Hz 二阶 | 4000 Hz 六阶 | 14 |
| EQ77Media | 0x299E | 0x29AE | 45 Hz 三阶 | 4000 Hz 二阶 | 13 |
| EQ80Media | 0x2A66 / 0x2B2E | 0x2A76 / 0x2B3E | 关闭 | 关闭 | 10 |

每条记录占 16 字节，依次为索引、类型、频率、阶数和 Q。频率在记录内 +4，阶数在 +8。文件字段仍叫 `gain_db`，实际存放浮点表示的整数阶数。块头 +4 是 bypass，+5 是记录数。两个模式共享 EQ77，编辑任一模式会改变同一个物理块。

每份配置对两条记录分别单改频率、阶数，共 36 次。用 Studio 的 `apply_tuning` 编码和回读，再用独立的字段偏移生成预期结果，比对整个流。36 次都只改变了预期字段，还原后整个流与原件相同。

另用 `build_device_sound_target` 分别模拟 EQ77 高通 45 → 50 Hz、低通 4000 → 3800 Hz。流内仅 0x29A2 或 0x29B2–0x29B3 变化。还原后流完全一致，但整机镜像保留 7 字节差异。[make_outer](../tools/build_tone_patch.py#L110) 将原厂文件名结尾的 5 个 FF 填充字节重写为 00，头部校验值相应变化。两处在整机镜像的 0x11965C–0x119660、0x119641–0x119642。不要用完整镜像哈希替代调音流比较。

## 参考库如何处理这两个位置

使用杰理 [JL701N media.a](https://gitlab.zh-jieli.com/JL-Studio/SoundBox/701N/JL701N_SoundBox_1.0.0/-/raw/a72c3562262c3893b48a8fd136a215a31d9d842f/SDK/cpu/br28/liba/media.a)，SHA-256 为 `19390101e79e09ae060c74b9c581e1f3f003abe5364a4ba34fd5f065f0523314`。只读取归档中 LLVM bitcode 的控制流，未执行库代码。可用 `llvmlite.binding.parse_bitcode` 读取以下成员。部分旧版 LLVM 调试信息不兼容，判断依据是代码中的分支和调用。

1. `eq_node.c.o` 的 `eq_ioc_start` 从配置表读取段数并校验。运行期 `eq_adapter_ioctl` 的段数分支更新表头。单段更新分支读取这个表头，把段数连同记录交给 `audio_eq_update_seg_info`。
2. `audio_eq.c.o` 和 `audio_eq_fade.c.o` 中，`eq_seg_fade_update` 接收上述段数并更新当前节数。由此能解释为什么单独设置 10 后可能暂时听不出变化，再提交一个系数才出现差异。与[本机测量](live-tuning.md#eq77-segment-count-and-update-order-2026-12-31)一致，但不构成对小米内部状态的直接回读。
3. `audio_eq_tab_check` 逐条按类型计数。对非负整数阶数 N，每个高阶滤波器贡献 ceil(N/2) 节，0 阶贡献 0 节。EQ77 的计算为 12 − 2 + 2 + 1 = 13。原厂顺序应保留，不能从类型遍历推断任意位置都等价。
4. `eq_seg_design` 对类型 7/8 跳过常规 Q 检查，将 gain 转为整数，调用 `eq_design.c.o` 的 `butterworth_hp_design` 或 `butterworth_lp_design`，实参中没有 Q。参考实现还在截止频率达到约 0.45 倍采样率时走全通分支，44.1 kHz 下阈值为 19844 Hz。这是参考库行为，尚未验证小米版本的边界。
5. 小米原厂 `app.bin` 在 0xA150B、0x9F1B7、0xA338E 分别存在段数上限、额外低通系数和节数分配相关诊断字符串。它们支持两者有共同实现来源，但没有给出小米编译时的准确上限。

## 两条在线路径及其限制

普通路径在首次创建缓存时只有 10 条记录。[段数变更](../reference/jl701n_soundbox_ref/SDK/audio/effect/effects_adj.c#L141)可能重新分配表，并保留部分头字段。不能假设旧的 10 条记录被复制。直接向默认缓存发送索引 10、11 不可取。省略段数可保持已运行的 12 段表，但不能保证自动修复此前被缩为 10 段的节点，也不能保证暂停恢复或重建管线后缓存与节点一致。

完整同步的两个命令分别是 `EQ_SPECIAL_CMD`（0x9，旁路、全局增益、记录数）和 `EQ_SPECIAL_SEG_CMD`（0xA，连续记录）。[eq_fast_update](../reference/jl701n_soundbox_ref/SDK/audio/effect/effects_adj.c#L511) 仍逐条调用普通节点接口，且没有逐条反馈结果。它和跨节点 merge 是不同机制。不能把合并 ACK 当成 12 条已生效的证明，也不能假定整个更新原子完成。

## 建议的下一轮验证

- 先在无段数更新后暂停、恢复播放并断开重连，检查尾段是否仍在。保留原始基准，确认播放模式和麦克风位置相同。
- 若能确认目标设备在线容量及恢复方式，先验证单个 EQ77 按原厂值完整同步，确认不改声。未完成此检查前保留尾段仅离线写入。任何异常都停止，不扩大到六个节点。
- 之后每次只改一个截止频率并还原。优先高通 45 → 50 Hz，保持三阶；再单独测低通 4000 → 3800 Hz，保持二阶。低通需看分频区域的整段响应，双单元声学叠加可改变峰谷方向。不要凭一个频点或一条 ACK 认定成功。
- [Studio 控件](../studio/frontend/src/components/band-inspector.tsx) 目前仍按 dB 和 Q 编辑。未来应按类型显示整数阶数、保留原始 Q、限制负值与小数，区分已实测阶数与未验证阶数。此轮没有更改控件或设备行为。

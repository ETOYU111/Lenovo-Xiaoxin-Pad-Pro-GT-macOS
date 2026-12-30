<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# 从 150 Hz 误报到 macOS 桌面：TB710FU 实机记录

2026-12-30 · [返回首页](../README.md) · [给 AI 的排障提示词](../AI-PROMPT.md) · [许可与致谢](../NOTICE.md)

**结果：机主看到了 macOS 27.3 桌面并完成了简单操作。** 最后一次实验没有更换内核、GPU 驱动或启动参数。它修正了 Apple Device Tree（ADT）中六个 CPU 的计时频率。关键线索不是黑屏，而是同一块屏幕同时出现了两个读数：电脑测得 120 Hz，内核报告 150 Hz。

## 这次到底验证了什么

| 项目 | 范围 |
| --- | --- |
| 设备 | 一台 Lenovo TB710FU，SM8650Q-AB，12 GB + 256 GB，Adreno 750，3200 × 2000 |
| 系统 | macOS 27.3（26C5035r），arm64e，4 KiB XNU，内置 UFS |
| 六核布局 | `x300`：`0x000 / 0x300 / 0x400 / 0x500 / 0x600 / 0x700`。不是所有 12 GB 机器都一样。 |
| 槽位 | **本机 macOS 在 A，Android 在 B**。这和部分上游文档相反，不是安装建议。 |
| 直接证据 | WindowServer 不再循环崩溃；Metal 客户端打开；直扫计数增长；机主确认桌面可操作。 |
| 未覆盖 | 多次冷启动、长时间负载、待机唤醒、全套外设（含扬声器实际外放听感与内置麦克风录音闭环）、其他 SKU、16 KiB 内核，以及更新后切回 Android 的实测。 |

下文是本次排障的顺序，不是通用刷写教程。不要复制他人的 GPT、身份字段、分区偏移、镜像或签名。没有目标设备的资料时，先停在离线阶段。

## 1. 先判断卡在哪一层

| 阶段 | 本次遇到的问题 | 验证方法与处理 |
| --- | --- | --- |
| 选板与预链接 | 容量默认布局不等于实机拓扑。 | 用本机 FDT 核对六核 MPIDR、内存保留区、XNU 页大小与 DarwinBoot 对齐。12 GB 保留 `outside-bs=0 outside-splash-tail=0`。主机测试不能替代预链接或上机。 |
| Android 引导校验 | 只包含四个哈希描述符的组合不能满足本机引导链。 | 本机需要 `boot`、`vendor_boot`、`dtbo`、`init_boot`、`pvmfw`，另有五条属性描述符。以本机原始元数据和已验证组合为准，不照抄数量或密钥。最后一次更新只改变 `vendor_boot` 的摘要和相应签名，另九条描述符逐字节不变。 |
| UFS 根盘与持久化 | 能启动 XNU 不表示 Data 已经正确建立。 | 分别核对 SHNGROOT v2 头及对象范围、SHNGDATA 头与位图、用户空间进程。仅首次初始化空卷；不得用重置 Data 的方式排查显示故障。 |
| 用户空间 | `launchd` 和 `loginwindow` 存在，但没有可见桌面。 | USB CDC 可用时，读取 `ps`、`disp`、`gpu`，对照同一启动周期的崩溃报告。普通 ADB/Fastboot/9008 探测不会报告正在运行的 XNU CDC。 |
| 显示初始化 | `IOMobileFramebuffer` 已注册，A750 `stage=9/9`，却没有一次直扫，`metal opens=0`。 | `WindowServer` 在 `update_framebuffer_locked` 中 `SIGABRT`。继续向前查，看到 `first mode call 1 … status=e00002bc` 和 `display attributes not published`。这不是 `SIGBUS` / `EAUTH 94` 那条故障路径。 |

## 2. 为什么不是把刷新率强制设成 120 Hz

启动参数本来就是 `vsync=120`。用电脑单调时钟记录两次 `disp` 中的 **vblank count**，不要拿屏幕绘制帧数或设备自己的时间戳当作独立时钟。采样期间应保持同一刷新模式，若发生切换、重启或计数回绕则重新采样。

- 第一次：375 次中断 / 3.125 秒 = 120.00 Hz。
- 复测：673 次中断 / 5.609 秒 ≈ 119.99 Hz；内核却显示约 6.667 ms、150 Hz。
- `150 / 120 = 24 / 19.2 = 5 / 4`。本机原厂备份内六份 DTB 的 `/soc/timer`（`arm,armv8-timer`）均报告 `clock-frequency = 19200000`。

原来的本地组装脚本把 **XNU 想提供给用户空间的频率**写进了**硬件频率**。两者相等时，上游的 `native_virtual_timebase()` 会跳过缩放。于是硬件实际经过约 8.333 ms，计算结果却只有约 6.667 ms。显示驱动校验实测刷新率失败，模式设置返回错误，显示属性未能完整发布。

| 位置 | 修复前 | 修复后 |
| --- | ---: | ---: |
| ADT `/cpus/cpu0` 至 `cpu5` 的 `timebase-frequency`（小端 u32） | 24000000 | **19200000** |
| XNU 启动参数 `timebase-hz` | 24000000 | **24000000，不变** |
| XNU 启动参数 `timebase-user` | 1 | **1，不变** |

请对照 [UniXNU 时基实现](https://github.com/UniXNU/UniXNU/blob/0c1bac3d51a3009dca1708b15a5198f4b43d057a/profiles/os/macos-27.3-26C5035r/patches/xnu-12377/macos-droidvm-k27-parity.patch) 和 [TB710FU 显示驱动](https://github.com/limingerf/UniXNU-tb710fu/blob/bf0838d06cd6aa7c33d939f428a0bd99aa9b775c/package/GopDisplaySupport.cpp) 中的 `measureScanoutHz()`、`verifyPhysicalRate()`。不能把所有黑屏都归因于时基。

## 3. 如何离线复核或生成修正副本

在仓库根目录使用 Python 3.11+。输入是自己从载荷 FAT 中提取的**独立、未压缩 ADT**，不是 Android DTB、整个 `vendor_boot` 或压缩内核。以下操作不连接设备。

```bash
# 核对本机拓扑，再检查实际载荷中的六个值。检查不符返回非零。
python3 scripts/sku_profile.py inspect-fdt local/live.dtb
python3 scripts/adt_timebase.py local/kernel.macho.adt
```

仅当本机核实为 `x300`、物理计数器为 19.2 MHz，且检查结果为六个 24 MHz 时，才适用这个修正示例：

```bash
python3 scripts/adt_timebase.py local/kernel.macho.adt --cpu-layout x300 --output local/corrected.adt
python3 scripts/adt_timebase.py local/corrected.adt --cpu-layout x300
```

[工具](../scripts/adt_timebase.py)按节点路径和 MPIDR 校验，不搜索替换整个镜像中的整数。它拒绝混合频率、错误机型、未知布局、重复节点及覆盖已有文件。生成器只输出配置，不代表打包器已经消费这些字段。**副本不能直接刷写**；需自行在本地重新组装、签名、从成品回读并核验整个启动链。

实机实验以可启动的文字调试版为基线，保留 1010 B 的原始启动参数和所有其他 FAT 文件。六个 u32 各改变两个字节，故**签名前载荷仅 12 字节不同**，签名后的整张镜像不止 12 字节。这里发布的通用工具是事后整理版：用原始输入生成的 17,400 B ADT 与实机成功版本逐字节相同。其余布局只做了合成数据测试。见[测试用例](../tests/test_adt_timebase.py)。

## 4. 本次如何控制写入范围

- 先校验实机当前的主备 GPT、设备身份、分区起止位置和旧镜像。原厂 Android 快照与已安装 A 槽布局的类型标识曾有差异；先由历史记录解释并核对实际表，不能忽略差异或直接恢复旧 GPT。
- 新建备份，覆盖两槽启动链、两组主备 GPT 和本机需要的附加输入。校验回执、回滚工具可用性及目标集合。**回执哈希通过只说明清单中的文件一致，不保证清单齐全或回滚可执行。**
- 对当前和候选组合分别核验签名及五个分区摘要。`a_slot_update` 只检查分区名称，不识别当前槽、不会写盘、也不是授权。只有在确认本机布局、完整备份、离线检查和明确授权之后，才可执行指定操作。
- 最后一次增量更新仅改 `vendor_boot_a` 和 `vbmeta_a`，分别完整回读比对 SHA-256，再比对主备 GPT 未变，之后重启。没有修改 `boot_a`、B 槽、GPT、启动 LUN 或数据卷。不要套用附带槽位切换的旧脚本。

## 5. 用什么判断桌面开始工作

| 指标 | 故障时 | 修复后同次启动的观测 |
| --- | --- | --- |
| 显示模式初始化 | `e00002bc` | `0` |
| VBlank | 实际 120 Hz，系统报 150 Hz | 初始 120 Hz / 8.333 ms；随后系统报 144 Hz，主机约 144.39 Hz |
| `WindowServer` | 主线程主动退出 | 多次采样同一 PID，出现在 Metal 客户端中 |
| A750 | `metal opens=0` | `opens=20`，三个故障计数均为 0 |
| 直接扫描输出 | `flips=0` | `flips` 和 `direct` 从 93 到 256 再到 289 |
| 最终确认 | 未显示桌面 | 机主在屏幕上看见桌面并做了简单测试 |

**不要把 `frames=0` 当作唯一失败判据。** 这次成功后它仍为零，而直扫翻转、锁存与回收数都在增长。144 Hz 是面板刷新，不是应用 FPS。串口计数不能替代人眼确认桌面和交互。

## 6. 后续追加实测：音频检测不到设备的定位与硬件初始化

进入桌面后，本机曾出现 macOS「系统设置 → 声音」里检测不到音频输入/输出设备的问题。按串口日志逐层排查，定位到两个独立原因：

1. **缺少原厂 AW88461 功放校准文件（ACF）**：尽管 ADSP（`stage=13`）、I2C 功放总线与 `Tb710fuAudio.driver` 均已在位，但初次打包的 `kernel.macho.gpuaddon` 与 macOS Data 卷中都没有 3,504 B 的原厂校准文件，内核音频驱动停在 `stage=0/4` 并报错 `acf: unavailable on Data and in the boot addon (error 2)`。
2. **CoreAudio HAL 插件未落位到系统插件目录**：驱动包虽已由 `gpuaddon` 释放到 `/private/var/ngpu/audio/Tb710fuAudio.driver`（其 CDHash 已包含在当前 TrustCache 中），但当前运行态 `/Library/Audio/Plug-Ins/HAL/` 目录里尚无该 `.driver`，导致 `coreaudiod` 未加载插件。

### 实机内核与硬件验证对照

在本机只读提取原厂 `super/vendor_b/firmware/aw882xx_acf.bin`（3,504 B，小端魔数 `0x0A15F908`，`project=P805`，8 条记录）并追加到 `kernel.macho.gpuaddon` 的 `EFI/UniXNU/firmware/Adsp/aw88461_tb710fu.bin`（也可直接放入 Data 卷 `/private/var/firmware/awinic/aw88461_tb710fu.bin` 而无需重刷）后，同机串口实测变化如下：

| 指标 | 追加 ACF 前 | 追加 ACF 后（同机 COM9 实测） |
| --- | --- | --- |
| ADSP 状态 | `stage=13` | `stage=13`，`adsp_apps sent=24 rx_done=24` |
| `TB710FU audio` 阶段 | `stage=0/4`（`acf: unavailable ... error 2`） | **`stage=4/4 err=0`**（`graph armed`，`4ch@48000/32bit TDM`） |
| 4× AW88461 功放（`0x34..0x37`） | `amps=0/0` | **`amps=4/4`**，各写入 75 组寄存器且 `10/10` 回读通过 |
| IOKit 音频服务 | 未注册 | `Tb710fuAudioDevice` 已注册 |
| WCD9395 麦克风硬件初始化 | 未执行 | `mic hw init rc=0 stage=7`（`clocks=0x7 hw=1`） |
| `Tb710fuAudio.driver` 插件 | 位于 `/private/var/ngpu/audio/` | 已释放且 CDHash 在 TrustCache 内 |

### 用户空间激活命令与阶段边界

在平板 macOS 终端将已释放的 HAL 插件复制到 CoreAudio 插件目录并重启 `coreaudiod`（无需重启系统，持久保留在 Data 卷）：

```bash
sudo cp -R /private/var/ngpu/audio/Tb710fuAudio.driver /Library/Audio/Plug-Ins/HAL/ && sudo chown -R root:wheel /Library/Audio/Plug-Ins/HAL/Tb710fuAudio.driver && sudo killall coreaudiod
```

- 按上游防爆音设计，驱动首次拉起默认音量为 **0% 且静音**，需在声音设置中手动取消静音并调高音量。
- 内置麦克风虽已通过底层硬件初始化，但默认 `audio-capture=0` 且上游原生 macOS 模拟麦克风录音路由尚未闭环，日常录音建议改用蓝牙耳机或 USB-C 声卡。
- **阶段诚实说明**：上述串口证据仅证实截至内核 `stage=4/4`、四功放寄存器回读、`Tb710fuAudioDevice` 注册及插件签名在位；macOS 用户空间实际外放听感与麦克风录音尚未纳入本次串口日志验收范围。

## 致谢

感谢 [limingerf 的 TB710FU 板级支持](https://github.com/limingerf/UniXNU-tb710fu)和 [UEFI 工程](https://github.com/limingerf/unixnu-tb710uefi)，以及 [UniXNU](https://github.com/UniXNU/UniXNU)、[DarwinBoot](https://github.com/UniXNU/DarwinBoot)、[XnuPrelink](https://github.com/UniXNU/XnuPrelink)、[ArmCpu](https://github.com/UniXNU/ArmCpu)、[ShengUfs](https://github.com/UniXNU/ShengUfs)、[Adreno740](https://github.com/UniXNU/Adreno740) 和 [NativeMetal](https://github.com/UniXNU/NativeMetal) 的维护者。时基缩放、显示和 GPU 能力来自上游；这里的工作是定位本机打包配置错误、复现、验证和整理工具。

感谢 [Apple 开源 XNU](https://github.com/apple-oss-distributions/xnu)、[Android AVB](https://android.googlesource.com/platform/external/avb/)、[SpendyYT/tb710fu-linux](https://github.com/SpendyYT/tb710fu-linux) 和 [breezeczz/UniXNU-caihong](https://github.com/breezeczz/UniXNU-caihong) 提供的源码、工具和硬件参照。感谢 [yzddmr6](https://github.com/yzddmr6/onepluspad-2pro-macos)、[GuangYiDing](https://github.com/GuangYiDing/OPPO-Pad-Mini-macOS-Release)、[daliansky](https://github.com/daliansky/Hackintosh) 与 [fujione](https://github.com/fujione/xiaoxin-pro14-2021-hackintosh) 分享工程组织、安全排障和文档经验。完整归属见 [NOTICE](../NOTICE.md)。

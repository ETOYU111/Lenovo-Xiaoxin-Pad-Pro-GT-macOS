<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# TB710FU 常见故障排查手册

[返回首页](../README.md) · [完整刷机流程](02-install-guide.md) · [实机桌面复盘](07-desktop-bringup.md) · [AI 专用提示词](../AI-PROMPT.md)

排障必须遵循**由底向上、一次只改一个变量**的原则：先判断停在引导链、内核、UFS 存储、用户空间还是图形合成层，不要为上层显示问题贸然重置数据卷或重写 GPT。

## 按启动阶段快速定位

| 启动阶段 | 典型现象 / 报错 | 常见根因 | 验证与处理方法 |
| --- | --- | --- | --- |
| 1. Android 引导（`abl` / AVB） | 刷完直接掉回 Fastboot，目标槽被标记 `slot-unbootable` | 锁定 BL 下 `vbmeta` 缺少 `pvmfw` 哈希或缺少 `com.android.build.*` 属性描述符，或签名与实际分区摘要不一致 | 离线核对目标槽全部 5 个分区（`boot`、`vendor_boot`、`dtbo`、`init_boot`、`pvmfw`）与 5 条属性描述符，逐分区回读核对 SHA-256 |
| 2. UEFI / `DarwinBoot` | 卡死在 UEFI 菜单后黑屏、重启，或无任何内核串口输出 | 16 KiB 内核搭配旧版 2 MiB 对齐 `DarwinBoot`；或 `boot-args` UTF-8 长度达到或超过 1020 B 被截断；或 12 GB 内存映射重叠 | 运行 `package_payload.py` 校验 `PGSHIFT × BLOCK_SIZE` 矩阵与内存零重叠；确认 `boot-args < 1020 B` |
| 3. XNU 早期核心启动 | `cpu 1 failed to boot for the first time` | ADT 中 6 核 MPIDR 布局与本机不符（如把 `x300` 猜成 `x500_disabled`） | 用本机 `/sys/firmware/fdt` 副本执行 `sku_profile.py inspect-fdt`，绝不按内存容量推断 CPU 布局 |
| 4. 图形进度界面卡死 | 灰屏 + 底部 1 像素白条 + 右下角小绿方块，按键无响应 | 移除了 `-noprogress` 但未启用文字控制台，XNU 处于图形进度模式并在早期 panic | 临时用独立诊断副本排查早期内核日志（排查完毕后移除诊断参数，不留发布版） |
| 5. UFS 根文件系统 | `NativeUfs: root preparation failed phase=1 window=0` | `unixnu` 中写入的是旧版 `SHNGROOT v1`，缺少 `OS.vroot` / `SystemOS.vroot` / `App.vroot` 校验表 | 核对三份 `.vroot` 校验表摘要是否与 `kernel.macho.vroot` 一致并升级为 `SHNGROOT v2` |
| 6. 持久化数据卷 | `NativeRamBlock: the persistent store holds no Data of this seed` / `disk2s1: device is not ready` | 首次安装时 `unixnu` 的 `SHNGDATA` 偏移处残留原厂 Android 旧字节 | 仅在首次安装空卷时按当前 `scratch-data.img` 种子初始化干净 `SHNGDATA v1` 头与位图；**严禁**在正式启动参数中保留 `data-reset=1` |
| 7. 12 GB 内存稳定性 | 进入用户空间或登录后 `applekeystored` / `dyld` 堆损坏 panic | 12 GB 机型开启低位 `outside` 内存时漏掉 `outside-bs=0 outside-splash-tail=0` | 用 `sku_profile.py generate --ram-gib 12 ...` 核对启动参数并补齐两项保护参数 |
| 8. 显示模式与 `WindowServer` | `WindowServer` 在 `update_framebuffer_locked` 中 `SIGABRT`；`first mode call 1 ... status=e00002bc`；120 Hz 屏被内核报 150 Hz | ADT 六核 `timebase-frequency` 误填了 `24000000`（应为硬件 `19200000`），导致 XNU 跳过 5/4 缩放 | 用主机时钟核对真实 VBlank 频率，并对独立 ADT 运行 `adt_timebase.py` 校验与生成修正副本；保持 `timebase-hz=24000000 timebase-user=1` 不变。详见[实机复盘](07-desktop-bringup.md) |
| 9. `WindowServer` 崩溃（代码签名） | `WindowServer` 报 `SIGBUS` 且日志出现 `EAUTH error 94` | 4 KiB XNU 下误注入 `text-fixup0=` 修改 `dyld_shared_cache`，触发 16 KiB APFS 压缩块签名校验失败 | 立即从 `boot-args` 中彻底移除 `text-fixup0=`，确认 ADT `/product` 已设 `sRGB` |
| 10. 桌面显示判据误判 | 串口看到 `frames=0`，误以为没有渲染 | 直扫（direct scanout）模式下软件帧计数可保持为 0 | 同步观察 `flips`、`direct`、`retires`、`metal opens` 与屏幕实际画面，不要仅凭 `frames=0` 判失败 |
| 11. 音频输入/输出设备为空 | macOS「系统设置 → 声音」无任何设备；日志报 `TB710FU audio: stage=0/4 ... acf: unavailable on Data and in the boot addon (error 2)`，或虽达 `stage=4/4` 但仍无 CoreAudio 设备 | ① 缺少本机原厂 3,504 B AW88461 校准固件 `aw88461_tb710fu.bin`（`vendor/firmware/aw882xx_acf.bin`）；② `/private/var/ngpu/audio/Tb710fuAudio.driver` 未挂载或复制到 `/Library/Audio/Plug-Ins/HAL/`；③ 内置麦克风默认 `audio-capture=0` 且 WCD9395 上游录音路由尚未闭环 | ① 从本机原厂 Android 提取 3,504 B 校准文件放到 `/private/var/firmware/awinic/aw88461_tb710fu.bin`（`644`）重启，或打包进 `gpuaddon` 的 `EFI/UniXNU/firmware/Adsp/aw88461_tb710fu.bin`；② 在 macOS 终端复制 `Tb710fuAudio.driver` 到 `/Library/Audio/Plug-Ins/HAL/`、改属主 `root:wheel` 并 `sudo killall coreaudiod`；③ 首次默认 0% 静音需手动取消静音；录音优先用蓝牙或 USB-C 声卡。详见[完整刷机流程阶段 7](02-install-guide.md)与[实机复盘第 6 节](07-desktop-bringup.md) |

## 硬件与驱动红线（排障时切勿触碰）

- **绝不**为了排查显示黑屏或用户空间故障而启用 `data-reset=1` 清空持久化数据卷。
- **绝不**在蓝牙初始化期间拉低 `WLAN_EN`（GPIO 16），否则会打断运行中的 WCN7850 Wi-Fi PCIe 链路。
- **绝不**向 SM8650 固件 SMMU（`apps-smmu@15000000`）写入 `S2CR.TYPE=BYPASS`，会触发安全故障导致 SoC 复位。
- **绝不**写入或擦除高危保护分区（`xbl*`、`abl*`、`tz*`、`hyp*`、`devcfg*`、`keymaster*`、`persist`、`modemst*`、`fsg`、`fsc`、`ssd`、`frp`）。

## 收集安全排障报告

在平板 macOS 运行后，可用以下命令在本地查看硬件状态（勿直接公开原文）：

```bash
bash userland/tb710fu-doctor.sh
```

若需要提交公开 Issue 或请社区协助排障，只使用白名单数值摘要工具，并在提交前人工检查所有字段：

```bash
python3 scripts/collect_logs.py --sku 12gb-256gb --log local/boot.log
```

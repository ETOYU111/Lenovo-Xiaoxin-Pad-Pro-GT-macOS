<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# 小新 Pad Pro GT · macOS 桌面实测与诊断工具

**Lenovo TB710FU / Snapdragon 8 Gen 3 / Adreno 750** · [English](README.en.md) · [完整刷机流程](docs/02-install-guide.md) · [故障排查](docs/03-troubleshooting.md) · [实机记录](docs/07-desktop-bringup.md) · [AI 提示词](AI-PROMPT.md) · [隐私与安全](SECURITY.md)

在一台 **12 GB + 256 GB、六核 x300** 的小新 Pad Pro GT 上，机主已经进入原生 macOS 27.3（26C5035r）桌面并做了简单操作。这套工具记录了从「内核能启动，屏幕却没有桌面」到确认图形输出的过程。

**这是源码和实验记录，不是系统镜像或一键安装包。** 不包含 Apple 系统、厂商固件、私钥、个人设备树、用户数据、刷机程序或私有构建工作流。只想了解经过，可以直接阅读[完整案例](docs/07-desktop-bringup.md)。

## 为什么屏幕是 120 Hz，驱动却测出 150 Hz？

主机计时 3.125 秒收到了 375 次垂直同步中断，实际是 120 Hz。系统却测得约 150 Hz。这个 5:4 的比例正好对应 24 MHz 和 19.2 MHz。原打包配置把 XNU 的目标频率误写成了硬件频率，因此没有执行应有的缩放。

| 观测 | 修正前 | 修正后 |
| --- | --- | --- |
| ADT 六核物理计时频率 | 24 MHz | **19.2 MHz** |
| XNU 目标频率 | 24 MHz | 24 MHz，不变 |
| 首次显示模式设置 | `e00002bc` | `0` |
| WindowServer | `SIGABRT` | 多次采样进程稳定，已打开 Metal |
| 直接扫描输出 | 无翻转 | `flips` 从 93 增至 289 |
| 屏幕 | 无法进入桌面 | 机主确认桌面可见、可操作 |

修复只改变原始载荷中的 12 个字节。后续主机测得约 144 Hz 的面板刷新，**不是**应用帧率。长期稳定性、全部外设、16 KiB 内核和其他 SKU 不在这次验收范围。实机 macOS 在 A，Android 在 B；别的设备可能相反。

## 先在电脑上运行，不需要平板

需要 Python 3.11 或更高版本和 Git。Windows 可将 `python3` 换成 `python`。下面的命令不接触设备，也不下载系统文件。

```bash
python3 scripts/check_repo_hygiene.py
python3 -m unittest discover -s tests -v
python3 scripts/check_prereqs.py --no-device
python3 scripts/collect_logs.py
```

没有设备树也能用[合成测试](tests/test_adt_timebase.py)复现六核字段的差异。如果已有自己的输入，放在本地 `local/`，不要上传：

```bash
# Android FDT：核对启用的 CPU 和内存，不能光看 RAM 猜布局
python3 scripts/sku_profile.py inspect-fdt local/live.dtb
# Apple ADT：核对独立、未压缩的六核设备树，不是整个启动镜像
python3 scripts/adt_timebase.py local/kernel.macho.adt
```

[ADT 工具](scripts/adt_timebase.py)默认只检查。仅当确认本机物理时基和 CPU 布局后，才按[案例第 3 节](docs/07-desktop-bringup.md)生成本地副本。**副本仍含设备身份，不能上传，也不能直接刷写。**

## 工具与文档

| 目标 | 入口 |
| --- | --- |
| 从原厂 Android 到 macOS 桌面的完整流程 | [完整刷机流程](docs/02-install-guide.md)（含音频激活） · [常见故障排查](docs/03-troubleshooting.md) · [实机复盘](docs/07-desktop-bringup.md) |
| 查看硬件与板级配置 | [硬件说明](docs/01-hardware.md) · [配置](boards/tb710fu/board.toml) · [上游版本](pins/upstream.lock.toml) |
| 了解离线准备与 AI 辅助诊断 | [AI 诊断流程](docs/AGENT-INSTALL.md) · [AI 专用提示词](AI-PROMPT.md) |
| 只读备份、GPT 与容量门禁检查 | [backup_android.py](scripts/backup_android.py) · [backup_partitions.py](scripts/backup_partitions.py) · [install_check.py](scripts/install_check.py) · [device_guard.py](scripts/device_guard.py) |
| 生成 SKU 配置、校验 19.2 MHz ADT 与页大小 | [sku_profile.py](scripts/sku_profile.py) · [adt_timebase.py](scripts/adt_timebase.py) · [package_payload.py](scripts/package_payload.py) |
| 检查显示和 GPU 指标 | [只读 CDC 查询](scripts/usb_console.py) · [最小化报告](scripts/collect_logs.py) · [平板端本地体检](userland/tb710fu-doctor.sh) |
| 参与开发 | [贡献规范](CONTRIBUTING.md) · [安全报告](SECURITY.md) · [版本记录](CHANGELOG.md) |

## 感谢与许可

感谢 [limingerf/UniXNU-tb710fu](https://github.com/limingerf/UniXNU-tb710fu) 与 [unixnu-tb710uefi](https://github.com/limingerf/unixnu-tb710uefi) 的板级和引导工作，以及 [UniXNU](https://github.com/UniXNU/UniXNU)、[NativeMetal](https://github.com/UniXNU/NativeMetal)、[Adreno740](https://github.com/UniXNU/Adreno740)、[DarwinBoot](https://github.com/UniXNU/DarwinBoot)、[ShengUfs](https://github.com/UniXNU/ShengUfs) 和 [SpendyYT/tb710fu-linux](https://github.com/SpendyYT/tb710fu-linux) 的维护者。

感谢 [一加平板 2 Pro](https://github.com/yzddmr6/onepluspad-2pro-macos)、[OPPO Pad Mini](https://github.com/GuangYiDing/OPPO-Pad-Mini-macOS-Release)、[UniXNU-caihong](https://github.com/breezeczz/UniXNU-caihong)、[daliansky/Hackintosh](https://github.com/daliansky/Hackintosh) 与 [小新 Pro 14](https://github.com/fujione/xiaoxin-pro14-2021-hackintosh) 分享移植经验、工程组织和文档方法。

原创代码与文档按 [BSD-2-Clause-Patent](LICENSE) 许可。第三方材料依各自许可，见 [NOTICE](NOTICE.md)。本项目与 Apple、Lenovo、Qualcomm 无官方关联，不授予第三方系统或固件的使用、复制或分发权。请遵守适用的许可和法律。

<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# 上游开源归属与许可清单 (Third-Party Notices)

本仓库原创代码与文档采用 **BSD-2-Clause-Patent** 许可（见 [LICENSE](LICENSE)）。本移植工程的硬件事实、内核驱动底座、UEFI 引导与工程范式建立在以下优秀开源项目之上（所有构建输入均在 [pins/upstream.lock.toml](pins/upstream.lock.toml) 中以完整 SHA-1 精确锁定）：

## 一、直接构建依赖（Locked Build Inputs）

| 上游仓库 | 锁定提交 (SHA-1) | 许可证 | 作用说明 |
| --- | --- | --- | --- |
| [UniXNU/UniXNU](https://github.com/UniXNU/UniXNU) | `0c1bac3d51a3009dca1708b15a5198f4b43d057a` | BSD-2-Clause-Patent | 官方 UniXNU 构建系统、ARM64 支持与 `macos-27.3-26C5035r` Profile |
| [apple-oss-distributions/xnu](https://github.com/apple-oss-distributions/xnu) | `ac9718fb1af618d5ce8678d0dc6e8a58f252216f` | APSL-2.0 | Apple 开源 XNU `12377.121.6` 内核源码 |
| [limingerf/UniXNU-tb710fu](https://github.com/limingerf/UniXNU-tb710fu) | `bf0838d06cd6aa7c33d939f428a0bd99aa9b775c` | BSD-2-Clause-Patent / GPL-2.0-only / MIT | 联想 TB710FU 实机验证内核归档、XNU/UFS/NativeMetal 补丁与 CoreAudio HAL |
| [limingerf/unixnu-tb710uefi](https://github.com/limingerf/unixnu-tb710uefi) | `4c8a60ca049dd90ef1b47a78b560ef977011fc70` (`legacy/ab-slot-main`)<br>`76d7a530c90ce948c91e8deb050ccaf1cfb53942` (`main`) | BSD-2-Clause-Patent / EDK2 | TB710FU A/B 双槽（8 GB / 12 GB 48 行内存表）与单槽 ESP UEFI 固件 |
| [UniXNU/XnuPrelink](https://github.com/UniXNU/XnuPrelink) | `c9082c97af3e5445dbce5e1739d24dfa225c0042` | BSD-2-Clause-Patent | macOS fileset 预链接器（支持 `__NATIVE_RODATA`） |
| [UniXNU/DarwinBoot](https://github.com/UniXNU/DarwinBoot) | `5243c68ec332a227fe3680cd5da6d5a0e127035c` | BSD-2-Clause-Patent | UEFI DarwinBoot 引导器（支持 32 MiB 16 KiB 页对齐） |
| [UniXNU/Adreno740](https://github.com/UniXNU/Adreno740) | `0bd6c5e4528833401bd635224862c3f111587866` | BSD-2-Clause-Patent | 原生 XNU Adreno 740/750 内核 GPU 接口（16K CPU / 4K GPU 混合页表） |
| [UniXNU/NativeMetal](https://github.com/UniXNU/NativeMetal) | `7b8620cbd28a257d87d67d1ce3298dd4ad7f8911` (V2: `24d15979cf470f90b312c2c5db42f41a80638e0b`) | BSD-2-Clause-Patent / MIT | 零 Vulkan 直接 AIR→NIR→IR3→PM4 Adreno Metal 驱动栈 |
| [UniXNU/ShengUfs](https://github.com/UniXNU/ShengUfs) | `8f7ea0f20edef952a62233275c2e1ac659f281e2` | BSD-2-Clause-Patent | 原生 XNU UFS 4.0 存储驱动底座 |
| [UniXNU/ArmCpu](https://github.com/UniXNU/ArmCpu) | `13a27d44b1693cfe9073af6ab6264f8a307eccf7` | BSD-2-Clause-Patent | ARM64 CPU、GICv3 SPI-IPI、LPI 与 PSCI 空闲驱动 |
| [SpendyYT/tb710fu-linux](https://github.com/SpendyYT/tb710fu-linux) | `4d04410798b538fbe4b50664e3a66d9500a2ed31` | GPL-2.0-only | TB710FU 主线 Linux DTS 与外设寄存器只读真值参考 |

## 二、架构、安全范式与文档学习参照

| 参考项目 | 参照修订 | 许可证 | 借鉴内容 |
| --- | --- | --- | --- |
| [yzddmr6/onepluspad-2pro-macos](https://github.com/yzddmr6/onepluspad-2pro-macos) | `7e6ee045c7da64aacc8f24fb7ec8e6a7ea2e34e0` | BSD-2-Clause-Patent | 单一事实 `board.toml`、`pins/` 锁文件、合规零二进制分发架构、`ARCHITECTURE.md` 与 `AGENT-INSTALL.md` 契约 |
| [GuangYiDing/OPPO-Pad-Mini-macOS-Release](https://github.com/GuangYiDing/OPPO-Pad-Mini-macOS-Release) | `5509463e2d26bd01992166775f7afb769d4cfa21` | BSD-2-Clause-Patent | `AGENTS.md` 硬安全红线、只读 `check_prereqs`、Fail-closed `fastboot_guard` 守卫、脱敏日志与类 iPadOS 触控交互套件（`OPDTouchControl` / `OPDUnlock`） |
| [daliansky/Hackintosh](https://github.com/daliansky/Hackintosh#arm--android-%E5%B9%B3%E6%9D%BF) | `fa771eab3489b54d7aea343adbc2c202ed3effe4` | 社区整理 | ARM/Android 平板 macOS 生态索引、硬件兼容矩阵表达与 SM8650 同平台项目对齐 |
| [fujione/xiaoxin-pro14-2021-hackintosh](https://github.com/fujione/xiaoxin-pro14-2021-hackintosh) | `2f8aac9f9b9c9c9d8f10dec4293e8a24b345abb6` | MIT | 联想小新标准化六段式中文手册布局（`01-hardware`–`06-faq`）、一键体检脚本风格、HiDPI 覆盖与 Issue 表单模板 |
| [breezeczz/UniXNU-caihong](https://github.com/breezeczz/UniXNU-caihong) | `61f63c4f2547f3c8ce738542640aa856c62b3d65` | BSD-2-Clause-Patent | 同代 SM8650 + Adreno 750 原生 16 KiB 页 macOS 27.3 性能与调优参照 |

## 混合许可与本地构建说明

当用户在本地或私有 GitHub Actions 环境中将 `APSL-2.0`（XNU）、`GPL-2.0-only`（如高通 Iris33 视频驱动组件）及 Apple 官方 `26C5035r` 闭源内核扩展链接为单一预链接内核镜像时，最终产物**仅供用户在自有硬件上个人使用，禁止任何形式的公开再分发**。

<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# 更新记录

## 音频固件与 CoreAudio HAL 排障记录 · 2026-12-30

- 在 [完整刷机流程](docs/02-install-guide.md)、[常见故障排查手册](docs/03-troubleshooting.md)、[实机复盘](docs/07-desktop-bringup.md) 与 [AI 提示词](AI-PROMPT.md) 中补充 macOS 检测不到音频设备的完整定位与处理方法：原厂 3,504 B AW88461 校准固件（`aw88461_tb710fu.bin` / `aw882xx_acf.bin`）使 `TB710FU audio` 从 `stage=0/4` 推进到 `stage=4/4`（四颗功放 `amps=4/4`、`Tb710fuAudioDevice` 注册、WCD9395 `mic hw init rc=0 stage=7`），以及将 `/private/var/ngpu/audio/Tb710fuAudio.driver` 复制到 `/Library/Audio/Plug-Ins/HAL/` 并重启 `coreaudiod` 的用户空间激活步骤、防爆音默认静音提示与内置麦克风当前边界。
- 更新 [tb710fu-doctor.sh](userland/tb710fu-doctor.sh)：增加 `Tb710fuAudioDevice` IOKit 服务、`/Library/Audio/Plug-Ins/HAL/Tb710fuAudio.driver` 安装状态与 Data 卷 `aw88461_tb710fu.bin` 存在性检查。

## 完整刷机流程与备份门禁更新 · 2026-12-30

- 新增 [完整刷机流程](docs/02-install-guide.md) 与 [常见故障排查手册](docs/03-troubleshooting.md)，明确区分首次全新安装与增量更新、解锁 BL 与锁定 BL 路径，串联从环境准备、只读备份、硬件拓扑核实、19.2 MHz ADT 校验、离线门禁、分路径刷写到桌面验收和回滚的全流程。
- 新增 [install_check.py](scripts/install_check.py)：离线校验主备 GPT 头/表 CRC、分区零重叠、启动分区备份长度一致性以及 `fresh`/`update` 模式的空间与布局约束。
- 新增 [backup_android.py](scripts/backup_android.py)：支持在已授权 Root 的原厂 Android ADB 会话下只读导出 `live.dtb`、LUN 0/4 主备 GPT 与核心启动分区并逐分区 SHA-256 核验封存。
- 补齐离线安装门禁与只读备份的纯合成单元测试（[test_install_check.py](tests/test_install_check.py)、[test_backup_android.py](tests/test_backup_android.py)）。

## 公开源码版 · 2026-12-30

- [实机复盘](docs/07-desktop-bringup.md)：TB710FU 12+256 GB、x300、4 KiB XNU 进入可交互桌面。区分 19.2 MHz 物理计数器和 24 MHz XNU 目标时基。
- [离线 ADT 工具](scripts/adt_timebase.py)：按六核节点核对，支持生成修正副本，不覆盖原件。
- 提供 [AI 排障提示词](AI-PROMPT.md)、硬件与 SKU 参数、完整性检查、合成测试和上游归属。
- 仅保留主机验证 CI；不含专有二进制、镜像制作工作流、刷机或自动回滚程序。诊断摘要只输出允许的数值字段。

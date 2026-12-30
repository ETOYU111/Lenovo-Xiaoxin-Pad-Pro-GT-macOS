<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# 更新记录

## 公开源码版 · 2026-12-30

- [实机复盘](docs/07-desktop-bringup.md)：TB710FU 12+256 GB、x300、4 KiB XNU 进入可交互桌面。区分 19.2 MHz 物理计数器和 24 MHz XNU 目标时基。
- [离线 ADT 工具](scripts/adt_timebase.py)：按六核节点核对，支持生成修正副本，不覆盖原件。
- 提供 [AI 排障提示词](AI-PROMPT.md)、硬件与 SKU 参数、完整性检查、合成测试和上游归属。
- 仅保留主机验证 CI；不含专有二进制、镜像制作工作流、刷机或自动回滚程序。诊断摘要只输出允许的数值字段。

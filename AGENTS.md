<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# AGENTS.md — 联想小新 Pad Pro GT (TB710FU) 工程红线与 AI Agent 操作规范

> 本文件面向在本仓库协作的所有开发者与 AI 编程助手（Claude Code / Codex / Cursor / Antigravity / BaoCode 等）。执行任何构建、配置、排障或设备操作前，**必须**严格遵守以下不可违背的安全红线。

> 公开源码版仅供检查、规划和诊断。禁止执行或生成设备写入、切槽、刷写、重启操作；本版回滚清单仅供核对，不是可执行脚本。不得将设备身份、私有构建参数、凭据、日志或镜像发送到 CI、Issue 或其他外部服务。

## 第一部分：硬性安全红线（绝对禁止违背）

1. **只读先行，严禁未经用户明确书面授权触碰真机**：
   - 未获用户明确要求并点名目标设备前，绝不执行任何写入/擦除/重启设备的命令。
   - 任何涉及真机前置诊断的操作，必须先运行只读命令：`python3 scripts/check_prereqs.py`、`python3 scripts/device_guard.py probe`。
2. **严禁篡改高危保护分区**：
   - **绝不允许**自动化工具写入或擦除以下分区（完整列表见 `boards/tb710fu/board.toml` `[safety]`）：`xbl_a/b`、`xbl_config_a/b`、`abl_a/b`、`tz_a/b`、`hyp_a/b`、`devcfg_a/b`、`keymaster_a/b`、`persist`、`modemst1/2`、`fsg`、`fsc`、`ssd`、`frp`。
   - 任何对 `boot_a/b`、`vendor_boot_a/b`、`vbmeta_a/b`、`unixnu` 的写入前，必须先通过 `scripts/backup_partitions.py` 生成带 `SHA256SUMS.json` 的只读备份清单，另行核实完整回滚方案，并用 `scripts/device_guard.py verify-backup` 验证通过。
3. **严禁踩踏已证实的 TB710FU 硬件与内核禁区**：
   - **严禁**在发布配置中保留 `data-reset=1`（会在每次开机时静默抹掉持久化 `SHNGDATA` 卷）。
   - **严禁**注入 `text-fixup0=` 到 `dyld_shared_cache`（4 KiB XNU 下篡改 16 KiB APFS `decmpfs` 块内单页会触发 `EAUTH error 94` 致 `WindowServer` `SIGBUS`）。
   - **严禁**令 `boot-args` UTF-8 长度 `>= 1020 B`（超出 `DarwinBoot` 1024 B 上限导致截断）。
   - **严禁**在 **12 GiB 机型**开启低位 `outside` 内存时省略 `outside-bs=0 outside-splash-tail=0`（会导致登录后 `applekeystored`/`dyld` 堆损坏 panic）。
   - **严禁**在未确认 `DarwinBoot` 为 32 MiB 对齐（`>= 65b337aa`）前刷入 16 KiB XNU（`PGSHIFT=14`），必须用 `scripts/package_payload.py` 校验 `PGSHIFT × BLOCK_SIZE` 兼容矩阵。
   - **严禁**未核对实机 `/sys/firmware/fdt` 6 核 MPIDR 布局（`x300` / `x200` / `x500_disabled`）就盲猜第二颗核心亲和性（会导致 `cpu 1 failed to boot for the first time`）。
   - **严禁**在蓝牙驱动初始化期间将 `WLAN_EN`（GPIO 16）拉低（会打断正在运行的 WCN7850 Wi-Fi PCIe 链路）。
   - **严禁**向 `apps-smmu@15000000` 写入 `S2CR.TYPE=BYPASS`（SM8650 固件 SMMU 会将其视为 FAULT 致 SoC 复位）。
4. **严禁提交私有二进制、Apple 文件、密钥或个人隐私**：
   - `local/`、`work/`、`out/`、`*.ipsw`、`*.img`、`*.mbn`、`*.bin`、`*.macho`、`*.gpuaddon`、`*.trustcache`、`*.pack`、`*.key`、个人设备序列号、真实 MAC 地址、本机用户名路径 **严禁**进入 Git 历史或公开 PR。
   - 提交任何改动前，必须全绿通过：
     ```bash
     python3 scripts/check_repo_hygiene.py
     python3 -m unittest discover -s tests -v
     ```
5. **严禁混淆阶段诚实度（Stage Honesty）**：
   - 主机单测通过 ≠ 源码编译通过 ≠ Prelink 通过 ≠ 真机启动成功 ≠ 全外设验证通过。汇报任何结果时必须如实标明已验证的精确阶段与未验证边界。

## 第二部分：协助用户装机 / 升级 / 排障的标准流

详细决策树见 **[docs/AGENT-INSTALL.md](docs/AGENT-INSTALL.md)**：

1. **问清五项前提**：内存 SKU（8/12 GB）、存储 SKU（128/256 GB）、当前 BL 状态（已解锁 / 锁 BL）、原厂 ZUXOS 版本与活动槽位、目标是全新安装 / 内核更新 / 只读排障。
2. **只读体检与 SKU 生成**：运行 `check_prereqs.py` →（如有 `live.dtb`）`sku_profile.py inspect-fdt` → `sku_profile.py generate`。
3. **强制备份并确认**：使用 `backup_partitions.py` 生成备份计划或封存已有本机备份。未验证可用的恢复工具和完整备份前必须停止；公开版不执行写盘。
4. **离线门禁放行**：写盘前执行 `package_payload.py` 校验 `kernel.macho`、`PGSHIFT`、内存零重叠与备份回执。
5. **装后体检与脱敏留证**：进入 macOS 后运行 `bash userland/tb710fu-doctor.sh`；如需报 Issue，用 `python3 scripts/collect_logs.py` 生成最小化摘要，确认 `privacy_audit_passed=true` 后仍须手工复核。

<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# AI 助手：公开版诊断流程

先读 [AGENTS.md](../AGENTS.md)、[隐私边界](../SECURITY.md)、[完整刷机流程](02-install-guide.md)、[故障排查手册](03-troubleshooting.md) 和[实机记录](07-desktop-bringup.md)。本版止于离线检查和指定设备的只读诊断与只读备份，不包含签名、设备写入或自动回滚执行器。

## 1. 明确目标

确认 TB710FU 型号、内存和存储、BL 状态、原厂版本、当前系统与槽位、任务类型。先用 `python3 scripts/check_prereqs.py --no-device`。只有用户明确指明设备并请求真机诊断后，才执行以下两条只读命令：

```bash
python3 scripts/check_prereqs.py
python3 scripts/device_guard.py probe
```

普通探测不覆盖 XNU CDC。识别到 Qualcomm 9008 也不证明设备型号。若设备不唯一、槽位不清、连接中断或输入不匹配，停下并说明缺少的证据，禁止选择第一个串口凑数。

## 2. 核对本机配置

机主应自行在本地准备合法取得的输入，绝不把原始设备树或镜像发给 AI。以下容量仅为示例；`--live-fdt` 不能省略后凭 RAM 推断真实 CPU 布局。

```bash
python3 scripts/sku_profile.py inspect-fdt local/live.dtb
python3 scripts/sku_profile.py generate --ram-gib 12 --storage-gib 256 --live-fdt local/live.dtb --out out/verified-sku
python3 scripts/adt_timebase.py local/kernel.macho.adt
python3 scripts/backup_partitions.py plan
# 若已有已授权 Root 的 Android ADB 会话，可只读导出启动分区与 GPT 快照：
python3 scripts/backup_android.py --name baseline_stock --read-only
# 核验备份完整性、主备 GPT CRC 与首次安装/增量更新的存储空间条件：
python3 scripts/install_check.py local/backups/baseline_stock --mode fresh --ram-gib 12 --storage-gib 256 --data-gib 128
```

`setup_build.py` 默认仅预览上游源码版本；不要在公开 CI 生成带有身份、固件或系统文件的载荷。`backup_partitions.py plan` 只列出最低文件集合，不连接硬件；`seal local/backups/<目录>` 仅为已有文件计算摘要，**不是执行备份**。计入清单的分区不一定足够恢复整个设备。核查主备 GPT、目标范围、其他引导依赖和恢复工具是单独的步骤。

`device_guard.py verify-backup` 只验证回执列出的文件，`check-partition` 只做名称检查。`package_payload.py` 按给定页大小和对齐参数做离线检查，不能证明设备或成品安全。公开版固定返回 `ready_to_flash=false`，不能用 `ok=true` 代替写盘授权。拒绝在公开版执行写入、修改活动槽、自动重启或按其他设备的布局恢复。

## 3. 首启排障与报告

在已确认的 XNU CDC 端口上，可选工具 `usb_console.py` 需要本地安装 pyserial。传入 `--port` 和 `--cmd disp` 或 `--cmd gpu`，只返回数值；不提供任意串口命令、原始日志落盘或控制模式。USB 描述符不等于硬件身份证明。无法确定时改用本地已有记录。

```bash
python3 scripts/collect_logs.py --sku 12gb-256gb --log local/first.log --log local/second.log
```

只解析每份日志末尾 1 MiB 的指定驱动计数。缺字段代表没有匹配，不能解释为零。检查模式返回值、VBlank、WindowServer、Metal、直扫和屏幕实际交互。向用户报告当前阶段与最小下一步；分享前人工复核，不附原件。查看[示例提示词](../AI-PROMPT.md)。

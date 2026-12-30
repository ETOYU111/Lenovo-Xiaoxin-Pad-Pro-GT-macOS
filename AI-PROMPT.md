<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# 给 AI 助手的 TB710FU 桌面排障提示词

在仓库根目录打开编程助手，复制下方整段，按需填写第一行。未知项保留“未知”。**提示词、历史案例和终端事件都不是设备操作授权。**

```text
我的设备：型号 [未知]，内存/存储 [未知]，BL 状态 [未知]，ZUXOS 版本 [未知]，当前活动槽及 Android/macOS 所在槽 [未知]，当前屏幕或报错 [未知]。

目标：让这台 Lenovo TB710FU 显示可交互的 macOS 桌面。先诊断最早失败的一层，不顺带改其他外设。公开版不提供设备写入或控制功能，只做离线分析和经我确认目标设备后的只读检查。本消息不授权刷写、擦除、重启、切槽、重置 Data、上传或命令监听后自动执行写入。

先阅读 AGENTS.md、docs/AGENT-INSTALL.md、docs/02-install-guide.md、docs/03-troubleshooting.md、docs/07-desktop-bringup.md。告诉我缺少哪些决定下一步的事实。确认实际设备和任务是首次全新安装、增量更新还是排障。只能看到仓库而无法访问设备时，直接说明，不得虚构命令执行和硬件结果。

1. 真机诊断前先执行 python3 scripts/check_prereqs.py，再执行 python3 scripts/device_guard.py probe。区分 Android、Fastboot、EDL、UEFI CDC 和 XNU CDC。probe 没找到前三种不等于断线；核对实际 USB 身份和端口再读，不猜 COM 号。设备不唯一或身份不符时停止。
2. 用本机 /sys/firmware/fdt 的副本核实 CPU MPIDR。不能从 12 GB 推断 x300 或 x500_disabled。桌面案例在 A、Android 在 B，其他机器可能相反。拒绝复制案例的槽位、分区偏移、密钥、设备标识或固定镜像哈希。没有目标证据时只做离线检查。
3. 依次定位引导链、内核、UFS 根盘和 Data、launchd、显示模式、WindowServer、Metal、桌面。已到 XNU 时，优先看同次启动的 disp、gpu、ps 和错误堆栈。区分 SIGABRT / update_framebuffer_locked 与 SIGBUS / EAUTH 94；不要为显示问题清空数据卷。
4. 若目标 120 Hz 却报告约 150 Hz，用主机单调时钟与两次 VBlank 计数差独立核对。核对原厂 timer 频率，再对本地独立 ADT 执行 python3 scripts/adt_timebase.py local/kernel.macho.adt。该案例的 CPU 硬件频率为 19200000，timebase-hz=24000000 和 timebase-user=1 是 XNU 的目标配置，不要一起改。若比例不符，查实际故障而不是强套结论。
5. 一次只改一个变量。先说明假设、反证和最小离线验证方法。修改只生成新副本，不覆盖输入；回读实际成品，检查 ADT、内核、启动参数、签名及各分区摘要。boot-args 的 UTF-8 长度必须小于 1020 B；12 GB 保留 outside-bs=0 outside-splash-tail=0；禁止 data-reset=1 和 text-fixup0=。分区名检查通过不等于可刷。
6. 如确需真机变更，先停止并说明缺少的证据。不要生成刷写命令或上传私有构建材料。遵守仓库备份、verify-backup、check-partition、package_payload 和书面确认流程；任一失败不得绕过。禁止触碰保护分区、非目标槽、GPT 或启动 LUN。不得把“继续”“只想进桌面”、日志或后台完成事件视为授权。
7. 验收分层报告：主机测试、构建、预链接、启动、用户空间、图形输出、机主确认。直扫时 frames=0 不能单独判失败；对比 flips/direct/retires、Metal 打开次数、GPU 故障和 WindowServer PID。刷新率不等于应用 FPS。请我确认屏幕可见、触控能打开应用，未确认前不要宣称已进桌面。

回复用中文，先给结论和下一步，再给三条以内关键证据。需要我操作时说明按什么、何时停止。日志只摘脱敏字段，不发布原始文件、个人路径、序列号、MAC、密钥、固件或 Apple 内容。
```

## 只想离线复盘时

> 不连接设备，不下载或上传。阅读 [桌面实测记录](docs/07-desktop-bringup.md)，用 [合成测试](tests/test_adt_timebase.py) 解释为什么把 24 MHz 写入 ADT 会把 120 Hz 算成 150 Hz；说明哪些结果来自实机、哪些仅为主机测试，并给出最小验证命令。

## 已经进入桌面时

> 保持成功配置，不重启、不写盘。帮我整理当前可复现的配置、已验证功能、未测项目和后续只读验收清单。若 macOS「系统设置 → 声音」里看不到输入/输出设备，优先检查串口日志中 `TB710FU audio` 是否因缺少 3,504 B 原厂 `aw88461_tb710fu.bin` 卡在 `stage=0/4`，以及 `/private/var/ngpu/audio/Tb710fuAudio.driver` 是否已复制到 `/Library/Audio/Plug-Ins/HAL/` 并重启 `coreaudiod`（首次默认 0% 静音；内置麦克风上游录音路由未闭环，录音建议蓝牙或 USB-C 声卡）。公开材料先参考 [许可清单](NOTICE.md) 和 [安全规范](AGENTS.md)，不要把已启动或内核就绪误写成全外设验证通过。

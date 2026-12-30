<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# 联想小新 Pad Pro GT（TB710FU）安装 macOS 27.3 完整刷机流程

[返回首页](../README.md) · [硬件规格](01-hardware.md) · [故障排查手册](03-troubleshooting.md) · [实机桌面复盘](07-desktop-bringup.md) · [AI 专用提示词](../AI-PROMPT.md) · [安全与隐私](../SECURITY.md)

本文面向准备在 **Lenovo Xiaoxin Pad Pro GT（TB710FU / SM8650Q-AB / Adreno 750）** 上安装原生 **macOS 27.3（26C5035r）** 的机主，按顺序串起从原厂 Android 准备、备份、核实硬件、准备镜像、离线门禁、分路径刷写、首启验收到双系统回滚的完整流程。

> **重要边界**：本仓库只提供开源配置、离线校验与只读采集脚本，**不包含** Apple 系统文件、Qualcomm/Lenovo 专有固件、签名私钥、现成刷机包或自动写盘程序。所有写盘操作均需机主在核实本机设备与备份后自行执行。

```mermaid
flowchart LR
    S0["0. 明确前提与路线"] --> S1["1. 主机环境与源码锁"]
    S1 --> S2["2. 只读体检与强制备份"]
    S2 --> S3["3. FDT 拓扑与 SKU 配置"]
    S3 --> S4["4. 准备上游构建与固件"]
    S4 --> S5["5. 19.2 MHz ADT 与离线门禁"]
    S5 --> S6["6. 分路径刷写与回读校验"]
    S6 --> S7["7. 串口首启与桌面验收"]
    S7 --> S8["8. 双系统切换与回滚"]
```

---

## 阶段 0：开始前先分清路线与五项前提

动手前先确认以下五项事实，未知项不要猜测：

| 前提 | 为什么必须先核实 | 常见误区 |
| --- | --- | --- |
| 内存与存储 SKU | 决定 UEFI 内存图、12 GB 内存保护参数和 `unixnu` 最小容量 | 12 GB 机型忘记保留 `outside-bs=0 outside-splash-tail=0` 导致登录后堆损坏 |
| 实机 6 核 MPIDR | 零售批次存在 `x300`、`x200`、`x500_disabled` 三种屏蔽布局 | 以为 12 GB 一定是 `x500_disabled`（实测已有 12 GB 机型为 `x300`） |
| Bootloader 状态 | 决定走 Fastboot/TWRP 路线还是 AVB 重签 + 9008 路线 | 锁 BL 机型漏签 `pvmfw` 或属性描述符，导致槽位被标不可启动 |
| 原厂 ZUXOS 版本与当前活动槽 | 确认 Android 所在槽位，macOS 必须装到**另一槽** | 照搬他人文档的 A/B 槽位方向，误覆写原厂 Android |
| 本次任务类型 | **首次全新安装**（无 `unixnu`）与**增量更新**（已有 `unixnu`）操作范围完全不同 | 把首次分区流程当更新执行，或用 `data-reset=1` 误抹已有数据卷 |

### 两种安装路线对照

| 项目 | 路线 A：首次全新安装（原厂 Android 起步） | 路线 B：增量更新（已装好 macOS） |
| --- | --- | --- |
| LUN 0 `unixnu` 分区 | 需要缩小 `userdata` 并新建不重叠的 `unixnu` | 保持不动 |
| SHNGROOT v2 / SHNGDATA v1 | 需要写入根镜像并首次初始化数据区 | 保持不动（严禁 `data-reset=1`） |
| 目标槽 `boot`（UEFI） | 写入对应内存容量的 `SILICIUM_UEFI.fd` 封装镜像 | 除非升级 UEFI，否则保持不动 |
| 目标槽 `vendor_boot`（载荷） | 写入完整 FAT32 载荷镜像 | **仅更新此分区** |
| 目标槽 `vbmeta` | 锁 BL 机型需写入匹配本机 `abl` 的完整签名元数据 | 锁 BL 机型同步更新（只变 `vendor_boot` 摘要） |
| 原厂 Android 所在槽 | 保持不动 | 保持不动 |

### 解锁 BL 与锁定 BL 路径对照

| Bootloader 状态 | 刷写通道 | AVB 签名要求 |
| --- | --- | --- |
| **已解锁（`flash.locked=0`）** | `fastboot` / TWRP（无需重签私有 AVB 链，可按上游说明停用目标槽校验） | 无需自签 5 分区 AVB 链 |
| **已锁定（`flash.locked=1`）** | 需本机可用且合法的 9008 通道与对应设备的 AVB 签名密钥 | 必须匹配本机 `abl` 校验列表（实机已验证需 `boot`、`vendor_boot`、`dtbo`、`init_boot`、`pvmfw` 五组 Hash 与配套 `com.android.build.*` Prop 描述符，详见[实机记录](07-desktop-bringup.md)） |

---

## 阶段 1：主机环境准备与无设备预检

需要 Python 3.11 或更高版本、Git、Android Platform Tools（`adb`、`fastboot`）；若需通过 USB 串口观测开机状态，另装 `pyserial`。Windows 下可将 `python3` 替换为 `python`。

在仓库根目录执行无设备自检，确保工具链与仓库完整性正常：

```bash
python3 scripts/check_repo_hygiene.py
python3 -m unittest discover -s tests -v
python3 scripts/check_prereqs.py --no-device
```

如需拉取锁定的上游源码（`UniXNU`、`UniXNU-tb710fu`、`Adreno740`、`unixnu-tb710uefi`），先用默认 dry-run 预览精确提交号，确认无误后再加 `--execute` 拉取到不入库的 `work/` 目录：

```bash
python3 scripts/setup_build.py --ram-gib 12 --storage-gib 256 --uefi-mode ab-slot
# 确认输出与 pins/upstream.lock.toml 一致后再执行拉取：
python3 scripts/setup_build.py --ram-gib 12 --storage-gib 256 --uefi-mode ab-slot --execute
```

---

## 阶段 2：真机只读体检与强制备份（不可跳过）

**任何写盘前必须先备份，并单独备份平板上的个人照片、聊天记录与文档。** 本仓库备份脚本仅保存启动分区和 GPT 结构，不包含用户个人数据。

确认电脑只连接了一台目标 TB710FU 后，运行只读检测：

```bash
python3 scripts/check_prereqs.py
python3 scripts/device_guard.py probe
```

在 Android 终端或 `adb shell` 中记录当前活动槽位与锁状态：

```bash
adb shell getprop ro.product.model
adb shell getprop ro.boot.slot_suffix
adb shell getprop ro.boot.flash.locked
```

若 `ro.boot.slot_suffix` 为 `_b`，说明原厂 Android 在 B 槽，macOS 目标槽应为 **A 槽**；若为 `_a`，则目标槽应为 **B 槽**。

### 备份方式 1：已 Root 的 Android（推荐，全自动只读）

若平板已在原厂 Android 下完成授权并具备 `su` 权限，可用内置只读采集工具一键导出 `live.dtb`、LUN 0/4 主备 GPT、双槽 8 个核心启动分区，并逐分区回读校验与生成 `SHA256SUMS.json`：

```bash
python3 scripts/backup_android.py --name baseline_stock --read-only
```

脚本会把文件写入受 `.gitignore` 保护的 `local/backups/baseline_stock/`，不会写入设备，也不会把文件上传到任何地方。

### 备份方式 2：未 Root 或通过 TWRP / 9008 通道手动只读导出

先查看最低必需的 16 个备份文件清单（双槽 `boot`、`vendor_boot`、`vbmeta`、`dtbo` 以及 LUN 0/4 主备 GPT 头与表）：

```bash
python3 scripts/backup_partitions.py plan
```

若为锁定 BL 机型，除上述 16 个文件外，还建议在本地额外只读保留目标槽的 `init_boot`、`pvmfw` 与 `vbmeta_system` 以便核对 AVB 描述符。

将只读导出的文件放入 `local/backups/<自定义目录名>/` 后，生成校验回执：

```bash
python3 scripts/backup_partitions.py seal local/backups/<自定义目录名>
```

### 验证备份与当前分区布局

无论采用哪种方式，备份后必须连续通过两道校验：

```bash
python3 scripts/device_guard.py verify-backup local/backups/<自定义目录名>/SHA256SUMS.json
python3 scripts/install_check.py local/backups/<自定义目录名> \
  --mode fresh \
  --ram-gib 12 \
  --storage-gib 256 \
  --data-gib 128
```

- 首次安装使用 `--mode fresh`（要求 LUN 0 存在 `userdata` 且尚未创建 `unixnu`）。
- 增量更新使用 `--mode update`（要求 LUN 0 已存在足够容量的 `unixnu`）。
- `install_check.py` 会校核主备 GPT 头/表 CRC、分区零重叠、备份文件字节长度与 GPT 一致性以及 Android 最小保留空间；任一项失败都会输出 `STOP:` 并以非零退出。

---

## 阶段 3：核实实机硬件拓扑并生成本机 SKU 配置

从实机导出的 `/sys/firmware/fdt`（例如 `local/backups/baseline_stock/live.dtb`）核实真实 6 核 MPIDR 布局和内存容量：

```bash
python3 scripts/sku_profile.py inspect-fdt local/backups/baseline_stock/live.dtb
```

再使用同一个 `live.dtb` 生成本机配置包（以 12 GB + 256 GB 为例，请按实机容量调整）：

```bash
python3 scripts/sku_profile.py generate \
  --ram-gib 12 \
  --storage-gib 256 \
  --live-fdt local/backups/baseline_stock/live.dtb \
  --out out/my-sku
```

确认输出目录 `out/my-sku/` 中的关键结果：

- `boot-args.txt`：UTF-8 长度严格小于 `1020` 字节；含 `timebase-hz=24000000` 和 `timebase-user=1`；12 GB 机型含 `outside-bs=0 outside-splash-tail=0`；不含 `data-reset=1` 或 `text-fixup0=`。
- `adt-overrides.json`：`timebase_frequency_hz` 为 `19200000`（物理硬件计数器频率），`cpu_layout` 与实机 `live.dtb` 一致。
- `partition-plan.json`：核对拟分配的 `unixnu` 容量与 Android 保留空间不冲突。

---

## 阶段 4：在本地或私有环境准备构建产物与专有固件

公开仓库不包含任何专有二进制或云构建工作流。机主需依据 `pins/upstream.lock.toml` 所锁定的上游工程，在本地或完全私有的受控环境中准备以下六类产物（全部放在不入库的 `local/` 或 `out/`）：

| 产物 | 来源与用途 | 关键核对点 |
| --- | --- | --- |
| 本机专有固件 | 从自己平板的原厂分区提取 | 运行 `extract_vendor_fw.py from-adb` 或 `from-dir`，再跑 `extract_vendor_fw.py verify` 对照 `pins/firmware.lock.toml`；若需内置四扬声器音频，还需保留 3,504 B 原厂功放校准文件 `aw88461_tb710fu.bin`（原厂路径通常为 `/vendor/firmware/aw882xx_acf.bin`，魔数 `0x0A15F908`） |
| `SILICIUM_UEFI.fd` | `unixnu-tb710uefi`（按 8 GB 或 12 GB 选择） | 16 KiB XNU 必须配合 32 MiB 对齐的 DarwinBoot；4 KiB XNU 可兼容 2 MiB 或 32 MiB |
| 预链接 `kernel.macho` + `.adt` + `.trustcache` + `.vroot` | `UniXNU` + `UniXNU-tb710fu` 配合机主合法取得的 macOS 27.3（26C5035r）输入 | 必须是预链接 `MH_FILESET`；设备身份种子只在本地私有生成，不入公开日志 |
| `kernel.macho.gpuaddon` | `NativeMetal` + `Adreno740` + 本机固件 | 确认对应当前目标版本，不混用旧驱动 |
| `SHNGROOT v2` 根镜像 + `scratch-data.img` | 上游 `userdata` 构建工具链 | 必须确认含 `OS.vroot`、`SystemOS.vroot`、`App.vroot` 校验表并与 `kernel.macho.vroot` 匹配 |
| 目标槽 `boot.img` / `vendor_boot.img`（及锁 BL 时的 `vbmeta.img`） | 封装 UEFI 与 FAT32 载荷（`unixnu.toml` + `Payloads/*`） | 严禁把他人机器的 ADT、种子、密钥或现成镜像直接刷入本机 |

### 提取本机原厂固件示例

```bash
# 方式 A：从已授权 Root 的本机只读提取
python3 scripts/extract_vendor_fw.py from-adb --out local/firmware
# 方式 B：从本地已解包的原厂 ROM 目录导入
python3 scripts/extract_vendor_fw.py from-dir local/stock-rom-unpacked --out local/firmware
# 校验固件头魔数与尺寸范围
python3 scripts/extract_vendor_fw.py verify --dir local/firmware
```

---

## 阶段 5：19.2 MHz ADT 校验与写盘前离线门禁

在正式触碰设备之前，必须完成以下三道离线门禁检查。

### 门禁 1：核对独立 `kernel.macho.adt` 六核物理时基（极易踩坑）

SM8650 硬件通用计时器为 **19.2 MHz（`19200000`）**，而 macOS 虚拟时间基准由启动参数 `timebase-hz=24000000 timebase-user=1` 经 XNU 按 `5 / 4` 自动缩放得到。若打包器误把 `24000000` 写进 ADT 六核节点，XNU 会跳过缩放，导致 120 Hz 屏幕被误测为 150 Hz，`WindowServer` 循环 `SIGABRT` 无法进入桌面。

对提取出来的**独立、未压缩** `kernel.macho.adt` 运行检查：

```bash
python3 scripts/adt_timebase.py local/kernel.macho.adt --cpu-layout x300
```

若输出显示六个节点均为 `24000000`（且已由本机原厂 DTB 确认硬件计时器确为 `19200000`），可生成修正副本并复核，再重新装回 `vendor_boot.img` 的 FAT32 与重签：

```bash
python3 scripts/adt_timebase.py local/kernel.macho.adt --cpu-layout x300 --output local/kernel.macho.corrected.adt
python3 scripts/adt_timebase.py local/kernel.macho.corrected.adt --cpu-layout x300
```

### 门禁 2：内核页大小、内存证明与备份回执联合检查

以 12 GB + 256 GB、`x300`、4 KiB 内核 + 32 MiB 对齐 DarwinBoot 为例（16 KiB 内核请将 `--page-size` 改为 `16`）：

```bash
python3 scripts/package_payload.py \
  --ram-gib 12 \
  --storage-gib 256 \
  --cpu-layout x300 \
  --page-size 4 \
  --darwinboot-align 32 \
  --kernel local/kernel.macho \
  --backup-receipt local/backups/baseline_stock/SHA256SUMS.json
```

检查输出中 `[PASS]` 且 `errors` 为空。注意工具固定返回 `ready_to_flash=false`——离线检查通过**不等于**已获写盘授权。

### 门禁 3：分区名称与高危禁区核验

对每一个拟写入的分区运行白名单校验：

```bash
# 例：B 槽增量更新
python3 scripts/device_guard.py check-partition vendor_boot_b --mode b_slot_update
# 例：A 槽增量更新（仅允许 vendor_boot_a / vbmeta_a）
python3 scripts/device_guard.py check-partition vendor_boot_a --mode a_slot_update
python3 scripts/device_guard.py check-partition vbmeta_a --mode a_slot_update
```

同时从最终打包并签名完成的 `vendor_boot.img` 内部 FAT32 回读一次 `kernel.macho.adt` 和 `unixnu.toml`，确认最终成品本身已包含 19.2 MHz 六核 ADT、长度小于 `1020` 字节的合法 `boot-args`，且绝无 `data-reset=1` 或 `text-fixup0=`。

**绝对禁写的高危分区（任何情况都不允许写入或擦除）**：`xbl_a/b`、`xbl_config_a/b`、`abl_a/b`、`tz_a/b`、`hyp_a/b`、`devcfg_a/b`、`keymaster_a/b`、`persist`、`modemst1/2`、`fsg`、`fsc`、`ssd`、`frp`。

---

## 阶段 6：执行刷写（严控范围 + 全量回读校验）

公开版不提供自动刷写脚本或一键切槽命令。请机主依据设备状态在本地使用对应工具按以下严格顺序操作，**每写入一个关键分区，都必须全量回读核对 SHA-256**。

### 路线 A：首次全新安装顺序

1. **调整 LUN 0 分区表并新建 `unixnu`**：在 TWRP（解锁 BL）或已核验的本地分区流程中，将原厂 `userdata` 缩容至不低于 SKU 最低保留值（256 GB 机型至少留足 Android 可用空间），在尾部新建不重叠、4 KiB 对齐的 `unixnu` 分区（128 GiB Data 方案至少约 149 GiB 物理空间），并确认 LUN 0 主备 GPT 头与表 CRC 均合法。
2. **写入 `SHNGROOT v2` 与初始化 `SHNGDATA v1`**：将带三份 `.vroot` 校验表的 `SHNGROOT v2` 写入 `unixnu` 起始位置；按上游 `SOURCE_STORAGE_ABI` 布局在对应 LBA 写入与当前 `scratch-data.img` 种子匹配的干净 `SHNGDATA v1` 头与清零位图（避免旧 F2FS 残留字节触发 `no Data of this seed`）。
3. **写入目标槽启动镜像（绝不覆写 Android 所在槽）**：
   - 写入 UEFI `boot_<目标槽>`。
   - 写入载荷 `vendor_boot_<目标槽>`。
   - 锁定 BL 机型同时写入经本地 `avbtool verify_image` 5/5 验签通过的 `vbmeta_<目标槽>`；已解锁机型按上游文档停用目标槽 AVB 校验。
4. **全量回读核对**：将刚写入的目标槽 `boot`、`vendor_boot`（及 `vbmeta`）读回校验 SHA-256，确认与本地待刷镜像逐字节一致，且 LUN 4 与 LUN 0 主备 GPT 完整无损。
5. **切换活动槽并重启**：将活动槽切换为目标槽（解锁 BL 可通过 `fastboot set_active`），随后重启进入 UEFI 菜单。

### 路线 B：已装 macOS 后的增量更新顺序（日常推荐）

1. **再次备份当前目标槽**：在写盘前只读备份当前目标槽的 `vendor_boot` 和 `vbmeta` 并核对主备 GPT。
2. **仅写入两个目标分区**：只更新目标槽的 `vendor_boot`（锁 BL 同步更新 `vbmeta`），**绝不修改** `boot`、`unixnu`、SHNGDATA、GPT 分区表、启动 LUN 或 Android 槽位。
3. **全量回读 + GPT 不变复核**：回读新写入的 `vendor_boot` 和 `vbmeta` 比对 SHA-256，并确认主备 GPT 与写入前逐字节一致后，再重启测试。

### 冷启动进入 9008 通道的实操要点（仅限需要 9008 时）

实测中，从运行态系统直接热重启进 9008 容易在握手阶段断连；**冷启动进入 9008 稳定得多**：

1. 长按 **「电源键 + 音量减」约 10 秒** 强制重启回到引导菜单或 Fastboot，选择彻底关机（Power off）。
2. 黑屏后拔掉 USB 线，等待 2 秒。
3. **仅按住「音量上 (+)」不放**，将 USB 线插回电脑原接口。
4. 插线后保持约 **1～2 秒立即松手**（不要一直按住，避免操作完成后自动重启又被拉回 9008）。

---

## 阶段 7：首次开机观测、桌面验收与装后安全收尾

### 1. 观测开机链路

正常开机顺序依次为：

1. **UEFI 菜单**：USB 枚举出 UEFI CDC 串口，屏幕显示启动菜单并自动选择默认 macOS 条目。
2. **XNU 内核启动**：UEFI 交棒给 `DarwinBoot` 与 XNU；随后 USB 切换为 XNU CDC 串口（若启动参数包含 `tb710fu-cdc=1`）。
3. **存储与用户空间**：依次挂载 `SHNGROOT v2`、`SHNGDATA v1`、`launchd`、`loginwindow`。
4. **图形与桌面**：`Adreno 750` 达到 `stage=9/9`，`IOMobileFramebuffer` 完成模式设置，`WindowServer` 打开 Metal 并启动直接扫描输出，屏幕进入 macOS 设置助理或桌面。

### 2. 使用只读串口工具采集关键数值

核实本机 XNU CDC 对应的确切串口号后（不要盲猜 COM 口），运行只读查询：

```bash
python3 scripts/usb_console.py --port <实际串口> --cmd disp
python3 scripts/usb_console.py --port <实际串口> --cmd gpu
```

对照分层验收表逐级确认，不把“内核启动”混同为“桌面可用”：

| 验收层级 | 合格判据 | 说明 |
| --- | --- | --- |
| 时基与刷新率 | `vblank hz` ≈ 120 或 144（主机计时一致） | 若 120 Hz 被报 150 Hz，回查阶段 5 的 ADT 19.2 MHz 门禁 |
| 显示输出 | `flips`、`direct`、`retires` 持续增长 | 直扫模式下 `frames=0` 不代表失败 |
| GPU 与 Metal | `stage=9/9`、`metal opens > 0`、故障计数为 0 | 确认 WindowServer 已接入原生 Metal 渲染 |
| **最终桌面验收** | **屏幕肉眼可见桌面，触控或键鼠可正常打开应用** | 串口指标不能替代人眼与实机交互确认 |

### 3. 进入桌面后的必做收尾与音频激活

1. **立即修改默认账户密码**：若初始化种子使用了默认临时密码，进入系统后第一时间更改为独立强密码，并检查自动登录与远程登录设置。
2. **启用四扬声器音频与 CoreAudio HAL 插件**（若「系统设置 → 声音」里未显示输出设备）：
   - **第一步：确认功放校准固件在位**。内核驱动 `Tb710fuAudio` 需要本机原厂 3,504 B 的 AW88461 校准文件（从原厂 Android 的 `/vendor/firmware/aw882xx_acf.bin` 或 `super/vendor` 提取，魔数 `0x0A15F908`）。既可以在打包阶段放进 `kernel.macho.gpuaddon`（路径 `EFI/UniXNU/firmware/Adsp/aw88461_tb710fu.bin`），也可以**无需重刷**，直接在 macOS 持久化 Data 卷复制到 `/private/var/firmware/awinic/aw88461_tb710fu.bin`（权限 `644`）后重启一次。内核就绪时串口会出现 `TB710FU audio: stage=4/4 amps=4/4 err=0`。
   - **第二步：安装 CoreAudio HAL 插件**。即使内核已达 `stage=4/4` 且 `Tb710fuAudio.driver` 已随 boot addon 释放到 `/private/var/ngpu/audio/`（CDHash 已在 TrustCache 中），若当前内核未自动将其挂载到 `/Library/Audio/Plug-Ins/HAL/`，声音设置仍会为空。可在平板 macOS 终端执行以下命令（**无需重启，写入 Data 卷后持久生效**）：
     ```bash
     sudo cp -R /private/var/ngpu/audio/Tb710fuAudio.driver /Library/Audio/Plug-Ins/HAL/ && sudo chown -R root:wheel /Library/Audio/Plug-Ins/HAL/Tb710fuAudio.driver && sudo killall coreaudiod
     ```
   - **首次防爆音与麦克风说明**：按上游防爆音策略，扬声器首次拉起默认音量为 **0% 且静音**，请在「系统设置 → 声音」中手动取消静音并调高音量再测试。内置麦克风方面，实测 WCD9395 硬件初始化可完成（`mic hw init rc=0 stage=7`），但默认 `audio-capture=0` 且上游原生 macOS 模拟麦克风路由尚未完全闭环；如需稳定录音，建议使用蓝牙耳机或 USB-C 外接声卡/麦克风。
3. **本机只读体检**：在平板 macOS 终端中运行：
   ```bash
   bash userland/tb710fu-doctor.sh
   ```
   该脚本仅用于本机排障查看，**不要直接把原始输出公开粘贴到网上**。
4. **如需公开求助或提 Issue**：使用白名单摘要工具提取允许的数值字段，并在发送前逐行人工复核：
   ```bash
   python3 scripts/collect_logs.py --sku 12gb-256gb --log local/boot.log
   ```

---

## 阶段 8：双系统切换与紧急回滚

### 日常切换回原厂 Android

- 重启或长按 **「电源键 + 音量减」约 10 秒** 回到 UEFI 启动菜单，选择切换至原厂 Android 所在槽位即可启动原厂 ZUXOS。
- 若已解锁 Bootloader，也可在 Fastboot 中直接把活动槽切回原厂 Android 槽位。

### 增量更新失败时的最小回滚

若新 `vendor_boot` 无法启动或图形异常：

1. 先核对当前备份回执完好：`python3 scripts/device_guard.py verify-backup local/backups/<目录>/SHA256SUMS.json`。
2. 仅将备份中上一次已知可正常启动的 `vendor_boot`（锁 BL 同步写回配套 `vbmeta`）写回目标槽并全量回读校验 SHA-256。
3. 不必重置 `SHNGDATA`，也不会丢失 macOS 中已保存的数据。

### 首次安装失败时的恢复原则

1. 优先切回**从未修改过的原厂 Android 槽位**，确认原厂系统可正常进入。
2. 切勿在未核对当前主备 GPT 差异前盲目刷回旧 GPT（尤其注意切换 A/B 槽后 LUN 4 分区类型标识可能已按槽位交换，详见[实机记录第 4 节](07-desktop-bringup.md)）。
3. 若确需还原 LUN 0 空间，先核对当前磁盘主备 GPT 与备份差异，仅在明确确认后再按备份恢复目标分区，始终保持高危保护分区零写入。

---

遇到具体报错时，请对照 [故障排查手册](03-troubleshooting.md) 与 [实机桌面复盘](07-desktop-bringup.md) 逐层定位。

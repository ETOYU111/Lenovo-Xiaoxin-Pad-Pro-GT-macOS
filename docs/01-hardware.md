<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# 01 · 硬件规格、6 核 MPIDR 与内存映射真值

> 所有硬件参数均交叉核对自 `SpendyYT/tb710fu-linux@4d044107` 主线设备树、`limingerf/UniXNU-tb710fu@bf0838d` 实机验收文档与 `TB710FU` 实机 `/sys/firmware/fdt`，单一配置出处为 [boards/tb710fu/board.toml](../boards/tb710fu/board.toml)。

> 以下硬件与驱动信息来自上游，非本次全功能验收。实测边界见[桌面记录](07-desktop-bringup.md)。

## 1. 整机核心规格

| 子系统 | 芯片 / 型号 | 关键硬件地址 / 总线 / GPIO | macOS 27.3 驱动 |
| --- | --- | --- | --- |
| **整机型号** | 联想小新 Pad Pro GT / Yoga Tab（`TB710FU` / `topaz`） | 8+128 / 8+256 / 12+256 GB | `Mac17,11` (`chip-id=0x6050`) |
| **SoC / CPU** | 高通骁龙 8 Gen 3 定制 6 核（`SM8650Q-AB` / `pineapple`） | 1× X4 (3.30 GHz) + 3× A720 + 2× A520；GICD `0x17100000`，GICR `0x17180000`，ITS `0x17140000`，19.2 MHz 硬件计数器（XNU 目标 24 MHz） | `ArmCpu` + `Tb710fuCpuFreq` |
| **GPU** | Adreno 750v2（`0x43051401`，Gen7.9.1） | `kgsl-3d0` `0x03D00000`，GMU `0x03D68000`，SMMU `0x03DA0000`，3 MiB GMEM | `Tb710fuA750` + `NativeMetal V2` |
| **屏幕面板** | 11.1" `3200×2000` (16:10) 60/120/144 Hz LCD | `lenovo,nt36532-wqhd`，双 DSI + DSC，`splash` `0xD5100000` (43 MiB)，Reset GPIO 133 | `GopDisplay*` (4-pipe 零拷贝 DPU) |
| **背光与供电** | 双 SY7758（主/从）+ AW37504 AVDD | 主背光 `i2c6` (`0xa98000`) `0x2e`、从背光 `i2c2` `0x2e`（12-bit 0–4080）；AW37504 `i2c6` `0x3e` | `Tb710fuBacklight` (`tb710fu-backlight=2`) |
| **触控屏** | Novatek NT36532 | `spi4@a90000`（GIC SPI 357，9.6 MHz），Pins 48–51，IRQ GPIO 162 | `Tb710fuInput` (`tb710fu-touch=3`) |
| **磁吸键盘盖** | 联想 3-pin Pogo 键盘与触控板 | `QUP1_SE7` (`0xa9c000`) 921600 半双工 `owb_ppp`；插拔 GPIO 81 / TX-EN GPIO 100 / 唤醒 GPIO 137；供电 `ldob1`/`ldob8`；霍尔合盖 GPIO 66 | `Tb710fuInput` |
| **实体按键** | PMK8550 PON + PM8550 GPIO6 | SPMI `0x0c400000`；电源键 PON bit 7、音量下 RESIN bit 6、音量上 SID1 GPIO6 | `Tb710fuInput` (`tb710fu-keys=1`) |
| **Wi-Fi 7** | 高通 WCN7850 (`17cb:1107`) | PCIe0 PARF `0x01c00000` / PHY `0x01c06000` / DBI `0x60000000` / SID `0x1400..1401`；PERST GPIO 94、CLKREQ 95、WAKE 96、WLAN_EN 16 | `Tb710fuWifi` + `unixnu-wpa_supplicant` |
| **蓝牙** | WCN7850 Hamilton | `uart14@898000` (QUP2 SE6，GIC SPI 461)，3 Mbaud，CTS/RTS/TX/RX GPIO 24/25/26/27，BT_EN GPIO 17，SW_CTRL GPIO 18 | `Tb710fuBluetooth` (`bt=4`) |
| **音频** | 4× AW88461 功放 + WCD9395 编解码器 | `i2c_hub_4@990000` `0x34`–`0x37`（Reset GPIO 9/8/2/60），TDM1 Pins 121–124（4 槽 32-bit 48 kHz）；WCD9395 Reset GPIO 107 | `Tb710fuAudio` + CoreAudio HAL |
| **视频硬编解** | SM8650 Iris33 VPU | `vpu33_4v.mbn`（H.264/HEVC Main & Main10/HEIC 解码 + H.264/HEVC 编码） | `Tb710fuIris` (`AppleAVD` + `VtParavirt`) |
| **摄像头** | 前摄 GC13A2 + 后摄 OV13B10 + 微距 GC02M1 | 前 `0x39` (ID `0x13a2`)；后 `0x36` (ID `0x560d42`) + GT9772B 对焦 `0x0c` | `Tb710fuCamera` (Virtual UVC 1.1) |
| **传感器** | ADSP SSC + STK6B9X | 安装矩阵 `[[0,1,0],[-1,0,0],[0,0,1]]`；环境光 + 重力/陀螺仪 | `Tb710fuSensors` (`tb710fu-als=1`) |
| **存储 (UFS)** | UFS 4.0（128 GB / 256 GB） | Host `0x01d84000`，PHY `0x01d80000`，SID `0x60`，GIC SPI 265，Reset GPIO 210，4096 B 扇区 | `Tb710fuSourceStorage` (`ShengUfs`) |
| **USB-C** | DWC3 + QMP USB 3.0 5 Gbps PHY | DWC3 `0x0a600000`，SID `0x40`，UCSI 自动主从切换；Device 模式提供 CDC-ACM（端口由主机分配） | `Tb710fuOtg` + `Tb710fuUsbCdc` |
| **电池 / ADSP** | 8860 mAh 硅基负极 + 68W 快充 | SMEM `0x81d00000`，IPCC `0x406000`，`adspslpi` `0x9df00000`，GLINK `PMIC_RTR_ADSP_APPS` | `Tb710fuAdsp` + `Tb710fuPower` |

---

## 2. 三种真实 6 核 MPIDR 布局（务必逐机核对！）

`SM8650Q-AB` 是从 8 核芯片屏蔽 2 核而来，**不同零售个体屏蔽的物理核心并不相同**。如果 ADT 中的 `/cpus/cpu1/reg` 与真机不一致，启动 XNU 时会直接报 `cpu 1 failed to boot for the first time`！

| 布局代号 | 屏蔽的物理 MPIDR | 启用的 6 核 MPIDR | 常见机型批次 |
| --- | --- | --- | --- |
| **`x300`** | `0x100`, `0x200` | `0x000, 0x300, 0x400, 0x500, 0x600, 0x700` | 8 GB 参考批次；[12+256 GB 桌面实测](07-desktop-bringup.md)也是此布局，不能按 RAM 推断 |
| **`x200`** | `0x100`, `0x300` | `0x000, 0x200, 0x400, 0x500, 0x600, 0x700` | 8 GB 另一零售批次 |
| **`x500_disabled`** | `0x100`, `0x500` | `0x000, 0x200, 0x300, 0x400, 0x600, 0x700` | 实测 12 GB 批次 |

**核对方法**：在平板的 Linux / TWRP / Root Android 中拷贝 `/sys/firmware/fdt` 到电脑 `local/live.dtb`，运行本仓纯标准库二进制 FDT 解析器：

```bash
python3 scripts/sku_profile.py inspect-fdt local/live.dtb
```

---

## 3. 8 GB 与 12 GB 物理内存映射

高通 SM8650 的 `0x100000000..0x87FFFFFFF`（4–34 GiB）为 SoC MMIO/PCIe 空间，**并非物理内存**。物理 LPDDR5X 分为 Bank 0（低位 2 GiB）和 Bank 1（高位 6 GiB 或 10 GiB）：

| SKU | Bank 0 (`outside`) | Bank 1 主窗口 | 35 项固定保留区 | 实测可用内存 (`hw.memsize`) | 特殊必需参数 |
| --- | --- | --- | --- | --- | --- |
| **8 GB** | `0x080000000..0x0FFFFFFFF`（2 GiB） | `0x880000000..0x9FFFFFFFF`（6 GiB） | 全部位于 `< 0x100000000` | **7.142 GiB**（配补丁 `0044` + 48 行 UEFI） | `owned_memory_outside_reserved` 必须包含 `DBI_Dump` (`0xa6100000:0xf00000`)、DSP (`0xd0000000:0x10000`)、Bank1 残留 (`0x880000000:0x200000`) |
| **12 GB** | `0x080000000..0x0FFFFFFFF`（2 GiB，可采纳 76,736 个 16K 页） | `0x880000000..0xAEF600000`（`0x26F600000`） | 全部位于 `< 0x100000000`（另有顶部保留 `0xAEF62C000+`） | **10.76 GiB**（`11,556,339,712 B`） | **强制追加 `outside-bs=0 outside-splash-tail=0`** + `TB710FU_RAM_GIB=12` UEFI |

> 运行 `python3 scripts/sku_profile.py generate --ram-gib <8|12> --storage-gib <128|256>` 会自动针对上述全部 35 项 `/reserved-memory` 区域执行零重叠数学证明，详见 [scripts/tb710fu_lib/memory_map.py](../scripts/tb710fu_lib/memory_map.py)。

## 4. UFS 4.0 LUN0 分区几何参考

- 逻辑与物理扇区均为 **4096 字节**。
- 分区位置与容量必须依据本机备份核对，不从参考布局推断。
- macOS 独占的 `unixnu` 分区内部布局为：`前 20 GiB SHNGROOT (macOS 27.3 System/Preboot/Cryptex)` + `中段 SHNGDATA 持久化位图存储` + `尾部 1 GiB 安全护栏`。
  - **256 GB 双系统推荐**：`unixnu = 120 GiB`（Data 种子 `96 GiB`），Android `userdata` 保留约 `94 GiB`。
  - **128 GB 双系统推荐**：`unixnu = 64 GiB`（Data 种子 `42 GiB`），Android `userdata` 保留约 `31–36 GiB`。

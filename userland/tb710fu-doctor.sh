#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# 联想小新 Pad Pro GT (TB710FU / SM8650Q-AB) · macOS 27.3 平板端一键硬件体检脚本
# 融合 fujione/xiaoxin-pro14-2021-hackintosh check-status.sh 与 OPPO-Pad-Mini opd-hw-check 思路。
# 用法：bash userland/tb710fu-doctor.sh    （仅限本机查看，禁止直接粘贴完整输出）

set -u
PASS_CNT=0
WARN_CNT=0
FAIL_CNT=0

sep()  { printf '\n===== %s =====\n' "$1"; }
ok()   { printf '  [PASS] %s\n' "$1"; PASS_CNT=$((PASS_CNT + 1)); }
warn() { printf '  [WARN] %s\n' "$1"; WARN_CNT=$((WARN_CNT + 1)); }
fail() { printf '  [FAIL] %s\n' "$1"; FAIL_CNT=$((FAIL_CNT + 1)); }
mask() { sed -E 's/([0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5})/xx:xx:xx:xx:xx:xx/g; s/([0-9A-Fa-f]{2}(-[0-9A-Fa-f]{2}){5})/xx-xx-xx-xx-xx-xx/g'; }

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "ERROR: tb710fu-doctor.sh must be run inside macOS on the Lenovo TB710FU tablet." >&2
  exit 2
fi

sep "0. 时间与系统版本"
sw_vers
uname -srm

sep "1. CPU、页大小与内存 (SM8650Q-AB 6 核 / 8 GB 或 12 GB)"
NCPU=$(sysctl -n hw.ncpu 2>/dev/null || echo 0)
PAGESIZE=$(sysctl -n hw.pagesize 2>/dev/null || echo 0)
MEM_BYTES=$(sysctl -n hw.memsize 2>/dev/null || echo 0)
MEM_GIB=$(awk -v b="$MEM_BYTES" 'BEGIN { printf "%.3f", b / 1073741824 }')
echo "  hw.ncpu=${NCPU} | hw.pagesize=${PAGESIZE} B | hw.memsize=${MEM_GIB} GiB (${MEM_BYTES} B)"
if [[ "$NCPU" -eq 6 ]]; then
  ok "SM8650Q-AB 6 核全开 (1x X4 + 3x A720 + 2x A520)"
else
  warn "检测到 hw.ncpu=${NCPU}（TB710FU 标准 6 核，请核对 ADT CPU MPIDR 布局）"
fi
if [[ "$PAGESIZE" -eq 16384 ]]; then
  ok "16 KiB 页表模式活跃 (hw.pagesize=16384)"
elif [[ "$PAGESIZE" -eq 4096 ]]; then
  ok "4 KiB 页表模式活跃 (hw.pagesize=4096)"
else
  warn "非标准页大小: ${PAGESIZE}"
fi

sep "2. 启动参数与核心内核开关"
BOOTARGS=$(sysctl -n kern.bootargs 2>/dev/null || echo "")
echo "  boot-args 长度: ${#BOOTARGS} B (上限 1020 B)"
if [[ "$BOOTARGS" == *"data-reset=1"* ]]; then
  fail "检测到 data-reset=1 仍留在启动参数中！每次重启都会清空 Data 卷，请立刻重刷移除！"
else
  ok "未包含危险参数 data-reset=1"
fi
if [[ "$BOOTARGS" == *"text-fixup0="* ]]; then
  fail "检测到已禁用的 text-fixup0= 参数（易在 4K XNU 下触发 16K decmpfs EAUTH 崩溃）"
else
  ok "未包含禁用参数 text-fixup0="
fi
echo "  sched_preemption_disable_debug_mode=$(sysctl -n kern.sched_preemption_disable_debug_mode 2>/dev/null || echo n/a)"
echo "  tb710fu_power_mode=$(sysctl -n kern.tb710fu_power_mode 2>/dev/null || echo n/a)"
echo "  tb710fu_otg_usb3=$(sysctl -n kern.tb710fu_otg_usb3 2>/dev/null || echo n/a)"
echo "  tb710fu_als_status=$(sysctl -n kern.tb710fu_als_status 2>/dev/null || echo n/a)"

sep "3. 显卡 (Adreno 750 NativeMetal) 与 11.1 寸 3200x2000 高刷显示"
system_profiler SPDisplaysDataType 2>/dev/null | grep -E "Chipset Model|Metal|Resolution|UI Looks like|Refresh Rate|Online|Main Display" || true
if ioreg -r -c AGXAccelerator -d 1 2>/dev/null | grep -q "NativeAdrenoMetal"; then
  ok "Adreno 750 NativeAdrenoMetal 加速服务在线"
else
  warn "未在 IORegistry 匹配到 AGXAccelerator/NativeAdrenoMetal（请确认 gpu-metal=1 与 gpu-addon=1）"
fi

sep "4. 触控、Pogo 键盘、背光、电池与传感器"
check_ioreg() {
  if ioreg -r -c "$1" -d 1 2>/dev/null | grep -q "$1"; then
    ok "IOKit 服务在线: $2 ($1)"
  else
    warn "未检测到 IOKit 服务: $2 ($1)"
  fi
}
check_ioreg "Tb710fuBattery" "ADSP GLINK 电池与电源 (8860 mAh)"
check_ioreg "IOHIDDevice"    "触控屏 / Pogo 键盘 / 实体按键 HID"
pmset -g batt 2>/dev/null || true

sep "5. Wi-Fi 7 / 蓝牙 (WCN7850) 与四扬声器音频 (AW88461 + WCD9395)"
networksetup -listallhardwareports 2>/dev/null | grep -E "^Hardware Port: (Wi-Fi|Bluetooth|Ethernet)$" || true
if ifconfig en0 2>/dev/null | grep -q "status: active"; then
  ok "Wi-Fi 接口 en0 已连接 (status: active)"
else
  warn "Wi-Fi 接口 en0 当前未连接"
fi
system_profiler SPAudioDataType 2>/dev/null | grep -E "TB710FU|Default Output|Default Input|Sample Rate|Output Channels" | head -12 || true
check_ioreg "Tb710fuAudioDevice" "AW88461 四扬声器音频服务"
if [[ -d "/Library/Audio/Plug-Ins/HAL/Tb710fuAudio.driver" ]]; then
  ok "CoreAudio HAL 插件已安装: /Library/Audio/Plug-Ins/HAL/Tb710fuAudio.driver"
elif [[ -d "/private/var/ngpu/audio/Tb710fuAudio.driver" ]]; then
  warn "检测到 /private/var/ngpu/audio/Tb710fuAudio.driver 尚未复制到 /Library/Audio/Plug-Ins/HAL/（复制后执行 sudo killall coreaudiod 即可激活）"
else
  warn "未检测到 Tb710fuAudio.driver（请确认 gpuaddon 已打包音频 HAL 插件）"
fi
if [[ -f "/private/var/firmware/awinic/aw88461_tb710fu.bin" ]]; then
  ok "Data 卷已存在 AW88461 功放校准文件 (/private/var/firmware/awinic/aw88461_tb710fu.bin)"
else
  echo "  [INFO] Data 卷未放置独立 aw88461_tb710fu.bin（若已打包进 gpuaddon 且 Tb710fuAudioDevice 在线则无需重复放置）"
fi

sep "6. UFS 4.0 存储、内存压力与关键守护进程"
df -h / /System/Volumes/Data 2>/dev/null | awk 'NR > 1 {print "Disk usage: " $5}' || true
memory_pressure 2>/dev/null | tail -n 2 || true
for lbl in org.unixnu.boot-successful org.tb710fu.boot-successful org.unixnu.audiomxd-guard org.tb710fu.audiomxd-guard com.tb710fu.power-mode org.tb710fu.power-mode; do
  if launchctl list 2>/dev/null | grep -q "$lbl"; then
    ok "LaunchDaemon 已加载: $lbl"
  fi
done

sep "体检汇总"
printf '  PASS: %d  |  WARN: %d  |  FAIL: %d\n' "$PASS_CNT" "$WARN_CNT" "$FAIL_CNT"
if [[ "$FAIL_CNT" -gt 0 ]]; then
  exit 1
fi
exit 0

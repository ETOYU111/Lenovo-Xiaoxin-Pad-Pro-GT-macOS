<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# TB710FU · Desktop bring-up notes and diagnostic tools

[中文](README.md) · [Full install walkthrough (ZH)](docs/02-install-guide.md) · [Troubleshooting (ZH)](docs/03-troubleshooting.md) · [Case study](docs/07-desktop-bringup.md) · [AI prompt](AI-PROMPT.md) · [Security](SECURITY.md)

One Lenovo Xiaoxin Pad Pro GT (12 GB / 256 GB, x300, 4 KiB XNU) reached a native macOS 27.3 desktop. The owner confirmed basic interaction. The key fix was describing the **19.2 MHz physical counter** in all six CPU nodes while keeping the **24 MHz XNU target**. The driver had reported 150 Hz on a 120 Hz panel. After correction WindowServer opened Metal and direct scanout progressed, including at 144 Hz. This is a refresh rate, not application FPS. Other SKUs, all peripherals and long-term stability have not been qualified in this test.

This is a source-only research toolkit. No OS images, keys, vendor firmware, cloud image jobs, automatic flashing or slot switching. Do not share raw logs, device trees, system images, receipts, credentials, or user data. Our example has Android on B, not A; never infer slot ownership or CPU affinity from it.

With Python 3.11+ and Git, run these device-free checks from the repository root:

```bash
python3 scripts/check_repo_hygiene.py
python3 -m unittest discover -s tests -v
python3 scripts/check_prereqs.py --no-device
```

Use [adt_timebase.py](scripts/adt_timebase.py) on a standalone ADT, not an Android DTB or a boot image. Corrected copies still contain private identifiers. Use [backup_android.py](scripts/backup_android.py) (rooted ADB read-only) or [backup_partitions.py](scripts/backup_partitions.py) with [install_check.py](scripts/install_check.py) to validate GPT copies and storage headroom before any local install or update. For missing macOS audio devices, see [02-install-guide.md](docs/02-install-guide.md) and [07-desktop-bringup.md](docs/07-desktop-bringup.md) (stock 3,504-byte AW88461 ACF profile + CoreAudio HAL plugin setup in `/Library/Audio/Plug-Ins/HAL/`; note default 0% muted volume and incomplete built-in mic routing). The [report tool](scripts/collect_logs.py) only exports selected numeric counters. Review every field manually before sharing.

Thanks to the UniXNU team, limingerf and the projects credited in [NOTICE](NOTICE.md). Original contributions use the [BSD-2-Clause-Patent license](LICENSE). Third-party software is governed by its own license. No affiliation with Apple, Qualcomm or Lenovo.

<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# 参与贡献指南 (Contributing)

感谢关注并参与 **联想小新 Pad Pro GT（TB710FU / SM8650Q-AB）原生 macOS 27.3 移植工程**！

> 仅提交可公开的文本源文件和合成测试。禁止提交原始日志、用户身份、设备镜像、截图或私有构建回执。不要把私有仓库的分支、标签或历史推到公开仓库。

## 工程原则

1. **单一事实来源**：硬件寄存器、GPIO、总线地址与保留内存区均集中维护在 [boards/tb710fu/board.toml](boards/tb710fu/board.toml) 与 [scripts/tb710fu_lib/memory_map.py](scripts/tb710fu_lib/memory_map.py)，每项数值必须可追溯至 `SpendyYT/tb710fu-linux` 锁定提交、实机 FDT 或上游 `UniXNU-tb710fu` 实测证据。
2. **上游锁定不可漂移**：所有外部源码依赖必须在 [pins/upstream.lock.toml](pins/upstream.lock.toml) 中以 40 位完整 Git SHA-1 锁定，禁止引入浮动分支。
3. **零私有二进制入仓**：严禁向 PR 提交任何 Apple IPSW/KernelCache/TrustCache/Data 种子、高通/联想专有固件（`.mbn`/`.bin`/`.fw`/`.tlv`）或签名私钥。
4. **红绿回归单测**：任何针对 FDT 解析、内存映射证明、启动参数预算、设备守卫或隐私脱敏的修复，必须附带可独立复现的 `tests/` 单元测试。

## 提交前必跑门禁

```bash
python3 -m unittest discover -s tests -v
python3 scripts/check_repo_hygiene.py
python3 scripts/check_prereqs.py --no-device
```

## 验证级别标注

PR 描述请如实注明本次改动的最高验证级别：

- `L0-Static`：仅通过静态语法、锁文件与文档链接检查。
- `L1-HostTest`：通过全部 `tests/` 主机单元测试与内存映射数学证明。
- `L2-LocalBuild`：在本地独立完成原生编译 / Prelink / Mach-O 检查。公开 CI 仅做主机测试。
- `L3-Hardware`：在真实 `TB710FU`（请注明 8 GB 或 12 GB、MPIDR 布局、ZUXOS 版本与 A/B 槽位）上完成启动与功能验收。

所有 AI 辅助生成的 PR 均须遵守 [AGENTS.md](AGENTS.md) 并在提交信息或 PR 描述中如实披露。

<!-- SPDX-License-Identifier: BSD-2-Clause-Patent -->
# 安全与隐私 / Security and privacy

本仓只发布源代码、板级参数、许可说明、合成测试与整理后的实验数据。公开仓库的提交、Actions、Issue、附件和历史都可能被复制或缓存。**不要将使用过真实构建输入的私有工作区直接改成公开仓库。**

## 数据边界

- 设备标识、磁盘 UUID、密钥、密码、固件、Apple 文件、ADT、DTB、备份、摘要回执、崩溃报告与原始日志留在受保护的本机目录。`.gitignore` 不是访问控制，也不能撤销历史泄露。
- 不向公开构建提供身份或凭据。本版 CI 只运行无设备主机测试，仓库权限只读，不接收用户构建参数，不上传构建产物。不要在公开仓库恢复镜像构建、账户初始化或自动发布任务。
- 公开报告用 `python3 scripts/collect_logs.py`，只提交固定状态数值和必要错误类别。该命令不联网，不回显附加文件名或自由文本。`privacy_audit_passed` 仅表示字段格式通过，仍须人工复核。其他命令的输出、终端截图、体检和原始日志均不适合直接公开。
- 账号应使用独立强密码，关闭自动登录和无认证远程访问。此移植不具有 Apple 硬件同等的安全保证。不存放关键凭据或不可替代的数据。
- A/B 归属因设备而异。任何备份、时基、分区名称或页大小检查通过，都不代表可以刷写。不要复制参考机 GPT、启用自动切槽或拿另一台设备的备份恢复。

## 报告问题

普通兼容性问题请使用最少信息复现。涉及个人数据、凭据或可造成设备损坏的问题，请通过 GitHub 私密漏洞报告（如已启用）或与维护者约定的私密渠道联系。不要在公开 Issue/PR 中提交敏感样本。发现泄露时先停止共享并撤销或轮换受影响凭据，再独立核查历史、日志、附件、缓存和访问权限。

**English:** Never post logs, device trees, provisioning secrets or images. Use a private reporting channel for sensitive issues. Even a passing automated check requires manual review. Host tests are not permission to flash a device.

# 参与贡献

**先读 [`AGENTS.md`](AGENTS.md)** —— 那里写了文档约定、改动约定、AI 协作方式和提交/发布规则。本文件只是入口。

## 最能帮上忙的三件事

1. **Adreno 825 / A8XX 的经验**：本机的 GPU 已经能真实 draw（`diag16`），但 `newTextureWithDescriptor:` 仍返回 nil。如果你在高通 8 系上做过 16 KB 页 + IOVA 对齐相关的适配，直接开 issue 贴日志。
2. **SM8735 / onyx 的硬件真值**：`docs/analysis/` 里每张表都有「待填」的格子。从你自己的机器 `cat /proc/device-tree/...` 或 sysfs 采到的值，比任何推测都值钱。
3. **复现与验证**：按 [`docs/user-guide.md`](docs/user-guide.md) 在自己的机器上跑一遍，把卡住的地方记下来 —— 文档里说不清的地方就是 bug。

## 不要做的事

- 不要提交 IPSW、厂商固件、成品镜像、完整日志原文（只放结论和必要的关键行）；
- 不要提交任何账号凭据、token、key；
- 不要在补丁里改动 A 槽（`boot_a` / `system_a` / `userdata`）—— 这是本项目的硬约束。

## 提问模板

```
机型 / 代号：
Android 版本与槽位：
HackiOS 版本（tag 或 commit）：
镜像 sha256：
现象（一句话）：
日志关键行（≤20 行）：
已排除的可能：
```

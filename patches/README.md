# 补丁

## `kernel/`

由 `onyx-port` 相对 K90 基线分支 `k90-port` 导出的 23 个提交（`git format-patch`，可用 `git am` 逐个应用）。

| 范围 | 内容 |
|---|---|
| `0001` | 基线树差异（902 个文件，11 MB）。这是 onyx fork 早期把旧版 K90 改成 onyx 支持的全部改动，**不用于逐条 review**，只作为「当前树从哪来」的凭证 |
| `0002` | `diag12` 之前的构建快照 |
| `0003`–`0008` | 图形与显示：render pass 附件二维视图、深度/模板分离、内核性能悬浮窗、draw replay 采集、cull/winding/depth 转发、overlay 翻转窗口修正 |
| `0009`–`0010` | IOKit：软件密码与 keybag 事件、第 10 类钥匙串引用键 |
| `0011`–`0018` | 基带 / 蓝牙 / 传感器 / loader：SIM 身份与 NAS 端口、WCN7850 ROM 链路、SPU 六轴、长 boot-arg（4 KiB 字段）、PDS GNSS 代理、3 Mbaud 音频、GLD yInvert |
| `0019`–`0020` | `diag12` 基线 |
| `0021`–`0023` | K90 v0.3.9 移植：APFS shared-extent/readdir/rollback + per-client GPU IOVA slot、EL0 `CNTVCT` 策略、APFS synthetic 别名语义 |

应用方式（需要完整的内核树，含 `xnu-src`）：

```sh
git am patches/kernel/*.patch
```

注意：

- `0001` 依赖 `k90-port` 作为父提交，单独 `git am` 到其它树会失败；
- 用 `git checkout <tag> -- <file>` 覆盖带 `platform_is_onyx` 的文件会丢 onyx 支持，见[逆向分析 §1.1](../docs/analysis/2026-12-28-k90-v039-codebase-review.md)；
- 内核工作区里仍有未提交的 GPU/Annibale 改动（见[路线图 §4](../docs/plan/2026-12-28-roadmap.md#4-仓库形态演进)），它们不在这些补丁里。

## `legacy-uefi/`

2026-12-21 RAM-only 阶段的六个补丁，面向当时的 UEFI/内核树：

| 补丁 | 作用 |
|---|---|
| `phase1-8core-topology.patch` | 8 核拓扑 |
| `phase2-gpu-firmware-alias.patch` | GMU 固件名别名（`gen80600`） |
| `phase2-gpu-rsc-base.patch` | GPU RSC 基址 `0x16520000` → `0x17a20000` |
| `phase3-platform-gate.patch` | 平台门控 |
| `phase4-touch-nvt-wiring.patch` | Novatek 触摸接线 |
| `phase4b-firmware-allowlist.patch` | 固件白名单 |

这些补丁对应[RAM-only bring-up 记录](../docs/progress/2026-12-21-ram-only-bringup.md)，当前树里相关改动已经以别的形式存在，**不要直接重复应用**。

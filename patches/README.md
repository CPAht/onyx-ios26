# 补丁

## `kernel/`

本目录共 35 个补丁，由 `onyx-port` 相对 K90 基线分支 `k90-port` 导出（`0001`–`0023` 为 `git format-patch`，`0024` 为 `diag18`–`25` 诊断差异，`0026`–`0036` 为 2026-12-28/29 的 `git format-patch`，可用 `git am` 逐个应用）。编号 `0025` 属于 `patches/usbcdc/`，不重复占用。

| 范围 | 内容 |
|---|---|
| `0001` | 基线树差异（902 个文件，11 MB）。这是 onyx fork 早期把旧版 K90 改成 onyx 支持的全部改动，**不用于逐条 review**，只作为「当前树从哪来」的凭证 |
| `0002` | `diag12` 之前的构建快照 |
| `0003`–`0008` | 图形与显示：render pass 附件二维视图、深度/模板分离、内核性能悬浮窗、draw replay 采集、cull/winding/depth 转发、overlay 翻转窗口修正 |
| `0009`–`0010` | IOKit：软件密码与 keybag 事件、第 10 类钥匙串引用键 |
| `0011`–`0018` | 基带 / 蓝牙 / 传感器 / loader：SIM 身份与 NAS 端口、WCN7850 ROM 链路、SPU 六轴、长 boot-arg（4 KiB 字段）、PDS GNSS 代理、3 Mbaud 音频、GLD yInvert |
| `0019`–`0020` | `diag12` 基线 |
| `0021`–`0023` | K90 v0.3.9 移植：APFS shared-extent/readdir/rollback + per-client GPU IOVA slot、EL0 `CNTVCT` 策略、APFS synthetic 别名语义 |
| `0024` | `diag18`–`25` GPU 故障遥测、BootUI/触控判据、USBCDC SXNU1 控制泵与自动重启（`663a05b`） |
| `0026`–`0028` | B2 背光量程真值（`bl-min 0x0f / bl-max 0x3fff / init 0x4cc`）、B3 AW8697 驱动与 48 kHz `/dev/annibale-haptic` 流契约 |
| `0029`–`0032` | B4 传感器岛驱动（`annibale_sensors_onyx.c`，4 芯片/SE 探测）、B5 短焦指纹 stage1 与上游官方 ABI 对齐、B6 BT UART GPIO40–43 真值 |
| `0033`–`0035` | B2 手电 300 mA/5 mA 真值、B7 基带 PAS 内存区、AW8697 probe 移至 USB CDC 之后、I²C 分步诊断/开漏 IO bit/GPIO38 复位极性/5 µs 时序 |
| `0036` | **GPU 零地址解映射致命链修复**：`reap()` 跳过 `address=0`、`adreno8_bo_unmap(0)` no-op、`NO_RANGE` `why=range|conflict` 细因可见化（diag35 / diag36g 真机 PASS） |

应用方式（需要完整的内核树，含 `xnu-src`）：

```sh
git am patches/kernel/*.patch
```

注意：

- `0001` 依赖 `k90-port` 作为父提交，单独 `git am` 到其它树会失败；
- `0024` 与 `0026`–`0036` 对应 `onyx-port` 上 `663a05b..HEAD` 的连续提交，需按编号顺序应用；`0025` 在 `usbcdc/` 下，是另一起构建变更；
- 用 `git checkout <tag> -- <file>` 覆盖带 `platform_is_onyx` 的文件会丢 onyx 支持，见[逆向分析 §1.1](../docs/analysis/2026-12-28-k90-v039-codebase-review.md)；
- 合并驱动开关（`sensors_onyx=1` / `mesa_onyx=1` / `modem=1`）在 diag36 系列实测 0 字节、未验收，见[合并驱动测试](../docs/progress/2026-12-29-gpu-fix-api-github-merged-test.md)。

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

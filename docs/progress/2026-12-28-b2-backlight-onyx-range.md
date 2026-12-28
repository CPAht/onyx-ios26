# 2026-12-28 B2 亮度：背光量程按 onyx 面板真值改写（diag28）

## 背景

K90 路线的 `MiniFramebufferDCS.inc` / `MiniAppleARMBacklight.cpp` 里背光量程是 **K90 面板**的常量，
onyx（面板 `xiaomi o10u 42 02 0a video mode dsc dsi panel`）沿用了它们，导致写入面板的 DCS 0x51 值被
卡在 K90 上限。

## onyx 面板真值（证据）

来源：`/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/dtb/live-merged.dts`（o10u 面板节点，约 L29560–29700）
与 `evidence/Turbo4Pro/sysfs/backlight.txt`（`max_brightness = 16383`）。

| 属性 | 值 | 说明 |
|---|---|---|
| `qcom,mdss-dsi-bl-min-level` | `0x0f`（15） | K90 用 5 |
| `qcom,mdss-dsi-bl-max-level` | `0x3fff`（16383） | K90 用 `0x1a5e` |
| `qcom,mdss-brightness-max-level` / `mi,max-brightness-clone` | `0x3fff` | 与 sysfs `max_brightness` 一致 |
| `mi,mdss-fac-brightness-max-level` / `mi,mdss-dsi-fac-bl-max-level` | `0x2aae`（10926） | 高亮（HBM）阈值，非常规滑条上限 |
| `qcom,mdss-brightness-init-level` | `0x4cc`（1228） | K90 用 `0x35a` |
| `qcom,mdss-dsi-bl-inverted-dbv` | 存在 | 与 K90 相同（DCS 51 hi lo） |
| `qcom,mdss-dsi-panel-peak-brightness` | `0x1e84800`（3200 nits ×10000） | 参考 |

diag26-a 实测证据：日志里面板亮度写入为 `51 1a 49`、`51 11 57`、`51 0b 7a`、`51 07 a2`、`51 02 1d`
（K90 上限 0x1a5e = 6750），最高只到 onyx 面板 0x3fff 的约 41%。

## 改动（最小、只换真值）

`xnu/files/iokit/Kernel/MiniFramebufferDCS.inc`

- `DCS_PANEL_MIN`：5 → `0x0fu`
- `DCS_PANEL_MAX`：`0x1a5eu` → `0x3fffu`
- `DCS_TEST_LEVEL`：`0x35au` → `0x4ccu`
- 启动恢复值校验 `saved_v < 5` → `saved_v < DCS_PANEL_MIN`
- 注释同步为 onyx 真值

`xnu/files/iokit/Kernel/MiniAppleARMBacklight.cpp`

- `kBLValueMin`：5 → `0x0fu`
- `kBLValueMax`：`0x1a5eu` → `0x3fffu`

未改：nits 范围（5–400 nits 线性映射）、`bl_force_on`、`bl_arb`/`bl_dedup`、DCS 编码（51 hi lo，inverted）。

## 产物

- `out/mach.development.onyx-diag28` sha256 `5a0f86acbbaa31a00d962522ee66b1200fe250b96dba8ff6597f4f55b99b9383`
- `out/boot-ios26-onyx-diag28.r54.img` sha256 `4e07354b05a59b549db6fdc2cac40547ff981c3b47d1c62abe5a63b2ea0f8741`
  （base = diag26，cmdline 沿用 `qcom-usb-control=1 annibale_auto_reboot=300`，不带 `adreno8_tlbiva=0`）

## 上机验收判据（待验证）

1. 启动日志 `MiniIOMobileFramebuffer: dcs: the panel's brightness at the start 0x...` 存在且无 `dcs: ... FAILED`。
2. 亮度滑条拉到最高：出现 `dcs: write #... 51 3f ff done`（不再被 0x1a5e 截断）。
3. 亮度拉到最低：出现 `51 00 0f`；配合 `bl_force_on=1` 不熄屏。
4. 亮度线性变化、无闪屏；`annibale-bl-restored` 属性正常。

# B6 蓝牙固件补采纠错：独立 `/vendor/bt_firmware` 分区（2026-12-28）

> **纠错结论**：此前 `docs/analysis/2026-12-28-b6-wcn7750-truth-gaps.md` 与
> `docs/analysis/2026-12-28-live-android-capture-truth.md` §1.2 称「全 firmware 目录未见 WCN7750 BT
> rampatch/NVM、固件命名维持待定案」，原因是**漏扫了独立挂载的 `/vendor/bt_firmware` vfat 分区（sde9）**。
> 真机补采证实固件存在，且命名与 K90 `annibale_bt_hci.c` 完全同构。Wi-Fi 结构性不兼容结论不变。

## 1. 真机只读补采（ADB root，`8b882c23` / `onyx` / `CP2A.260605.016`）

挂载真值（`mount`）：`/dev/block/sde9 on /vendor/bt_firmware type vfat (ro)`，属性
`[dev.mnt.blk.vendor.bt_firmware]: [sde9]`；`/dev/ttyHS0` 为 `488,0`（蓝牙 UID）。

`/vendor/bt_firmware/image/` 共 68 个文件，归档于
`/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/live-20261228/b6-wifi-bt/`：
- `bt-firmware-list-sha256.txt`：全量清单 + sha256
- `bt-firmware-image/`：关键固件二进制（`hmtbtfw20.tlv` 276440 B、`hmtbtfw20.ver` 53 B、
  `hmtnv20.bin` 9592 B、`hmtnv20.b0202`、`hmtnv20.b14`、`ornbtfw10.{tlv,mbn,ver}`、`ornnv10.bin`）

版本文件内容：
- `hmtbtfw20.ver` = `BTFW.HAMILTON.2.0.1-00450-PATCHZ-1.131051.3.141522.9`（主 BT，ROM ver `0x20`）
- `ornbtfw10.ver` = `BTFW.ORNE.1.0.0-00178-PATCHZ-1.119460.5_DEF`（另一路 ORNE 固件，ROM ver `0x10`）

## 2. 与 K90 `annibale_bt_hci.c` 的逐项对照

| K90 驱动文件名模板 | onyx 实测 | 结论 |
|---|---|---|
| `hmtbtfw%02x.tlv` | `hmtbtfw20.tlv`（rom_ver=0x20） | ✅ 同构，无需改命名模板 |
| `hmtbtfw%02x.ver` | `hmtbtfw20.ver` | ✅ 同构 |
| `hmtnv%02x.b%02x` / `.b%04x` | `hmtnv20.b14` … `hmtnv20.b0202` | ✅ 同构（驱动 408–418 行已兼容 4 位形式） |
| `hmtnv%02x.bin` | `hmtnv20.bin` | ✅ 同构，board id 无匹配时的兜底 |
| `fw/` RAM disk 目录 | 需把 `/vendor/bt_firmware/image/` 固件放入 iOS 启动盘 `fw/` | 打包层待接，非内核代码问题 |

因此 `annibale_bt_hci.c` 的固件命名**无需修改**，此前「WCN7850 专属命名」判断撤销。

## 3. GCC `QUP2_S6` 时钟偏移：仍未实证

- `annibale_bt_uart.c` 现用 K90/gcc-sm8750 偏移：`GCC_QUP2_S6_CBCR 0x1e76c`、
  `GCC_QUP2_S6_RCG 0x1e77c`、`GCC_QUP2_{M,S}_AHB_CBCR 0x23298/0x2329c`、
  `GCC_QUP2_CORE_CBCR 0x232a0`、`GCC_QUP_VOTE 0x52010`；GCC 基址 `0x00100000`
  与 onyx DTS `gcc: clock-controller@100000`（行 8145）一致，SE14 `0x898000` 一致。
- 真机 `clk_summary` 实测 `gcc_qupv3_wrap2_s6_clk_src` = 128000000 Hz（与 K90 DFS 预设同量级）。
- Android 17 无 `/dev/mem`，`devmem` 报 `No such file or directory`，故 K90 偏移不能在 Android 侧
  读寄存器证实（`gcc-qup2-s6-readonly.txt` 已记录失败事实）。**不猜改偏移**，留待 iOS 侧
  `annibale_bt_uart` 时钟探测日志实证。

## 4. 范围与边界

- Wi-Fi：`icnss2` + `qca_cld3_wcn7750` 结构性不兼容结论**不变**，不改 ath12k PCI ID。
- BT UART：GPIO40–43 引脚与 PLL/波特率代码已离线适配；固件命名现已证实同构；
  剩余上机项为 `GCC_QUP2_S6_*` 寄存器偏移与 `fw/` 固件打包。
